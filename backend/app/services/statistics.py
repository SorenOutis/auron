"""Deterministic statistics engine (Phase 7).

All calculations run in Python math/statistics — never delegated to an LLM.
Always returns transparent sample sizes, dropped missing counts, and caveats
(including distinguishing association from causation).
"""

from __future__ import annotations

import csv
import io
import math
import statistics
import uuid
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationError
from app.core.settings import Settings
from app.db.models import ResearchDocument, StatisticsAnalysis
from app.schemas.academic_tools import ColumnProfileOut, DatasetPreviewOut, StatisticsAnalyzeRequest
from app.services.documents import get_document, read_private_blob
from app.services.projects import get_project

MAX_ROWS = 5000
MAX_COLS = 50


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        num = float(s)
        return num if math.isfinite(num) else None
    except ValueError:
        return None


def parse_csv_bytes(raw_bytes: bytes) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    warnings: list[str] = []
    text = raw_bytes.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = [str(h).strip() for h in (reader.fieldnames or []) if str(h).strip()]
    if not headers:
        raise ValidationError("CSV file has no header row.")
    if len(headers) > MAX_COLS:
        headers = headers[:MAX_COLS]
        warnings.append(f"Column count capped at {MAX_COLS}.")
    rows: list[dict[str, Any]] = []
    for idx, row in enumerate(reader):
        if idx >= MAX_ROWS:
            warnings.append(f"Dataset truncated to first {MAX_ROWS} rows for analysis safety.")
            break
        rows.append({h: row.get(h, "") for h in headers})
    return headers, rows, warnings


def parse_xlsx_bytes(raw_bytes: bytes) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    from openpyxl import load_workbook

    warnings: list[str] = []
    wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    try:
        ws = wb.active
        if ws is None:
            raise ValidationError("Workbook has no active sheet.")
        raw_rows = list(ws.iter_rows(values_only=True, max_row=MAX_ROWS + 2, max_col=MAX_COLS))
    finally:
        wb.close()
    if not raw_rows:
        raise ValidationError("Spreadsheet sheet is empty.")
    header_row = list(raw_rows[0])
    while header_row and (header_row[-1] is None or str(header_row[-1]).strip() == ""):
        header_row.pop()
    headers = [
        str(h).strip() if h is not None and str(h).strip() != "" else f"col_{i + 1}"
        for i, h in enumerate(header_row)
    ]
    data_rows = raw_rows[1:]
    if len(data_rows) > MAX_ROWS:
        data_rows = data_rows[:MAX_ROWS]
        warnings.append(f"Dataset truncated to first {MAX_ROWS} rows for analysis safety.")
    rows = [
        {headers[i]: (r[i] if i < len(r) else None) for i in range(len(headers))}
        for r in data_rows
        if any(cell is not None and str(cell).strip() != "" for cell in r)
    ]
    return headers, rows, warnings


def load_dataset_rows(
    doc: ResearchDocument, settings: Settings
) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    if doc.kind not in ("dataset_csv", "dataset_xlsx") or not doc.storage_key:
        raise ValidationError("Document is not a supported CSV or XLSX dataset.")
    raw = read_private_blob(settings, doc.storage_key)
    if doc.kind == "dataset_csv":
        return parse_csv_bytes(raw)
    return parse_xlsx_bytes(raw)


def profile_columns(headers: list[str], rows: list[dict[str, Any]]) -> list[ColumnProfileOut]:
    profiles: list[ColumnProfileOut] = []
    for col in headers:
        non_missing = [
            r.get(col) for r in rows if r.get(col) is not None and str(r.get(col)).strip() != ""
        ]
        missing = len(rows) - len(non_missing)
        numeric_count = sum(1 for v in non_missing if _to_float(v) is not None)
        threshold = max(1, int(len(non_missing) * 0.8))
        inferred = "numeric" if non_missing and numeric_count >= threshold else "categorical"
        unique_count = len({str(v).strip() for v in non_missing})
        profiles.append(
            ColumnProfileOut(
                name=col,
                inferred_type=inferred,
                missing_count=missing,
                non_missing_count=len(non_missing),
                unique_count=unique_count,
            )
        )
    return profiles


def run_analysis(
    method: str,
    headers: list[str],
    rows: list[dict[str, Any]],
    columns: list[str],
    options: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Run an allowlisted deterministic statistical analysis on ``rows``."""
    warnings: list[str] = []
    for col in columns:
        if col not in headers:
            raise ValidationError(f"Unknown column: {col}")

    if method == "descriptive":
        summary: dict[str, dict[str, Any]] = {}
        for col in columns:
            vals = [_to_float(r.get(col)) for r in rows]
            clean = [v for v in vals if v is not None]
            dropped = len(vals) - len(clean)
            if dropped:
                warnings.append(f"{col}: dropped {dropped} missing/non-numeric value(s).")
            if not clean:
                raise ValidationError(f"Column '{col}' has no numeric values.")
            if len(clean) < 10:
                warnings.append(f"{col}: small sample size (n={len(clean)}).")
            try:
                mode_val = statistics.mode(clean)
            except statistics.StatisticsError:
                mode_val = None
            summary[col] = {
                "n": len(clean),
                "missing": dropped,
                "mean": round(statistics.mean(clean), 4),
                "median": round(statistics.median(clean), 4),
                "mode": round(mode_val, 4) if mode_val is not None else None,
                "min": round(min(clean), 4),
                "max": round(max(clean), 4),
                "range": round(max(clean) - min(clean), 4),
                "variance": round(statistics.variance(clean), 4) if len(clean) >= 2 else None,
                "std_dev": round(statistics.stdev(clean), 4) if len(clean) >= 2 else None,
            }
        return {"columns": summary}, warnings

    if method == "frequency":
        col = columns[0]
        raw_vals = [
            str(r.get(col)).strip()
            for r in rows
            if r.get(col) is not None and str(r.get(col)).strip() != ""
        ]
        if not raw_vals:
            raise ValidationError(f"Column '{col}' has no non-empty values.")
        counts = Counter(raw_vals)
        total = len(raw_vals)
        table = [
            {
                "value": val,
                "count": cnt,
                "percent": round((cnt / total) * 100, 2),
            }
            for val, cnt in counts.most_common(50)
        ]
        return {
            "column": col,
            "total": total,
            "missing": len(rows) - total,
            "table": table,
        }, warnings

    if method == "crosstab":
        if len(columns) < 2:
            raise ValidationError("Cross-tabulation requires 2 columns.")
        c1, c2 = columns[0], columns[1]
        matrix: dict[str, dict[str, int]] = {}
        total = 0
        for r in rows:
            v1 = str(r.get(c1) or "").strip()
            v2 = str(r.get(c2) or "").strip()
            if not v1 or not v2:
                continue
            matrix.setdefault(v1, {})
            matrix[v1][v2] = matrix[v1].get(v2, 0) + 1
            total += 1
        return {"row_column": c1, "col_column": c2, "total": total, "table": matrix}, warnings

    if method == "correlation":
        if len(columns) < 2:
            raise ValidationError("Pearson correlation requires 2 numeric columns.")
        c1, c2 = columns[0], columns[1]
        pairs: list[tuple[float, float]] = []
        for r in rows:
            x, y = _to_float(r.get(c1)), _to_float(r.get(c2))
            if x is not None and y is not None:
                pairs.append((x, y))
        dropped = len(rows) - len(pairs)
        if dropped:
            warnings.append(f"Dropped {dropped} row(s) with missing or non-numeric values.")
        if len(pairs) < 3:
            raise ValidationError("Pearson correlation requires at least 3 complete numeric pairs.")
        xs = [p[0] for p in pairs]
        ys = [p[1] for p in pairs]
        mx, my = statistics.mean(xs), statistics.mean(ys)
        num = sum((x - mx) * (y - my) for x, y in pairs)
        den_x = sum((x - mx) ** 2 for x in xs)
        den_y = sum((y - my) ** 2 for y in ys)
        if den_x == 0 or den_y == 0:
            raise ValidationError("Correlation is undefined when one variable has zero variance.")
        r_val = num / math.sqrt(den_x * den_y)
        r_val = max(-1.0, min(1.0, r_val))
        df = len(pairs) - 2
        t_stat = (
            r_val * math.sqrt(df / (1 - r_val**2)) if abs(r_val) < 1.0 else None
        )
        warnings.append("Statistical correlation measures linear association, not causation.")
        if len(pairs) < 30:
            warnings.append(f"Small sample size (n={len(pairs)}); interpret cautiously.")
        return {
            "x_column": c1,
            "y_column": c2,
            "n": len(pairs),
            "df": df,
            "pearson_r": round(r_val, 4),
            "r_squared": round(r_val**2, 4),
            "t_statistic": round(t_stat, 4) if t_stat is not None else None,
        }, warnings

    if method == "ttest_ind":
        if len(columns) < 2:
            raise ValidationError("Welch's t-test requires [group_column, value_column].")
        group_col, val_col = columns[0], columns[1]
        groups: dict[str, list[float]] = {}
        for r in rows:
            g = str(r.get(group_col) or "").strip()
            v = _to_float(r.get(val_col))
            if g and v is not None:
                groups.setdefault(g, []).append(v)
        if len(groups) != 2:
            raise ValidationError(
                f"Welch's t-test requires exactly 2 groups in '{group_col}', found {len(groups)}."
            )
        (g1, v1), (g2, v2) = sorted(groups.items())
        if len(v1) < 2 or len(v2) < 2:
            raise ValidationError("Each group must have at least 2 numeric observations.")
        m1, m2 = statistics.mean(v1), statistics.mean(v2)
        s1, s2 = statistics.variance(v1), statistics.variance(v2)
        se_sq = (s1 / len(v1)) + (s2 / len(v2))
        if se_sq == 0:
            raise ValidationError("Zero combined variance; t-statistic is undefined.")
        t_stat = (m1 - m2) / math.sqrt(se_sq)
        df_num = se_sq**2
        df_den = ((s1 / len(v1)) ** 2) / (len(v1) - 1) + ((s2 / len(v2)) ** 2) / (len(v2) - 1)
        df = df_num / df_den if df_den > 0 else float(len(v1) + len(v2) - 2)
        warnings.append(
            "Welch's t-test assumes independent observations and approximate normality."
        )
        warnings.append("Verify critical value/p-value from a t-distribution table using t and df.")
        return {
            "group_column": group_col,
            "value_column": val_col,
            "groups": {
                g1: {"n": len(v1), "mean": round(m1, 4), "std_dev": round(math.sqrt(s1), 4)},
                g2: {"n": len(v2), "mean": round(m2, 4), "std_dev": round(math.sqrt(s2), 4)},
            },
            "mean_difference": round(m1 - m2, 4),
            "t_statistic": round(t_stat, 4),
            "welch_df": round(df, 2),
        }, warnings

    raise ValidationError(f"Unsupported analysis method: {method}")


async def get_dataset_preview(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    settings: Settings,
) -> DatasetPreviewOut:
    doc = await get_document(session, user_id, document_id)
    headers, rows, warnings = load_dataset_rows(doc, settings)
    columns = profile_columns(headers, rows)
    return DatasetPreviewOut(
        document_id=doc.id,
        title=doc.title,
        row_count=len(rows),
        column_count=len(headers),
        columns=columns,
        preview_rows=rows[:10],
        warnings=warnings,
    )


async def create_statistics_analysis(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    payload: StatisticsAnalyzeRequest,
    settings: Settings,
) -> StatisticsAnalysis:
    doc = await get_document(session, user_id, document_id)
    headers, rows, load_warnings = load_dataset_rows(doc, settings)
    result, analysis_warnings = run_analysis(
        payload.method, headers, rows, payload.columns, payload.options
    )
    record = StatisticsAnalysis(
        project_id=doc.project_id,
        user_id=user_id,
        document_id=doc.id,
        method=payload.method,
        columns_json=payload.columns,
        options_json=payload.options,
        result_json=result,
        warnings_json=[*load_warnings, *analysis_warnings],
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return record


async def list_project_analyses(
    session: AsyncSession, user_id: uuid.UUID, project_id: uuid.UUID
) -> list[StatisticsAnalysis]:
    await get_project(session, user_id, project_id)
    rows = await session.execute(
        select(StatisticsAnalysis)
        .where(
            StatisticsAnalysis.project_id == project_id,
            StatisticsAnalysis.user_id == user_id,
        )
        .order_by(StatisticsAnalysis.created_at.desc())
    )
    return list(rows.scalars().all())


async def get_statistics_analysis(
    session: AsyncSession, user_id: uuid.UUID, analysis_id: uuid.UUID
) -> StatisticsAnalysis:
    record = await session.get(StatisticsAnalysis, analysis_id)
    if record is None or record.user_id != user_id:
        raise NotFoundError("Statistics analysis not found")
    return record
