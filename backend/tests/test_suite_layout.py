"""The offline suite must stay offline.

Found by counting: three new integration tests ran in the default suite, which meant
`uv run pytest` needed a live Postgres. It passed on my machine and in CI, because both have
one — the guarantee that broke was the one nobody asserts. Deselecting is only a promise if
the deselector can see the tests, so this test enforces the marker rather than trusting it.
"""

from __future__ import annotations

import pathlib

INTEGRATION = pathlib.Path(__file__).parent / "integration"


def test_every_integration_module_declares_its_marker():
    missing = [
        path.name
        for path in sorted(INTEGRATION.glob("test_*.py"))
        if "pytestmark = pytest.mark.integration" not in path.read_text(encoding="utf-8")
    ]
    assert not missing, (
        "these modules would run in the offline suite and require a database: "
        + ", ".join(missing)
    )


def test_the_integration_directory_is_not_empty():
    """A rename that leaves this glob matching nothing turns the test above into a no-op."""
    assert len(list(INTEGRATION.glob("test_*.py"))) >= 8
