import { useCallback, useEffect, useState } from 'react'

import { describeError } from '../features/auth/auth-context'
import { api } from '../lib/api'
import type { AdminOverview, AdminUser, AuditEvent } from '../lib/api'

export function AdminPage() {
  const [overview, setOverview] = useState<AdminOverview | null>(null)
  const [users, setUsers] = useState<AdminUser[]>([])
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async (query?: string) => {
    setError(null)
    try {
      const [ov, usr, aud] = await Promise.all([
        api.getAdminOverview(),
        api.listAdminUsers(query),
        api.listAdminAuditEvents(),
      ])
      setOverview(ov)
      setUsers(usr)
      setEvents(aud)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    void load(search)
  }

  const toggleStatus = async (target: AdminUser) => {
    const nextStatus = target.status === 'suspended' ? 'active' : 'suspended'
    setBusyId(target.id)
    setError(null)
    try {
      await api.updateAdminUserStatus(
        target.id,
        nextStatus,
        nextStatus === 'suspended' ? 'Suspended from admin console' : 'Reactivated from admin console',
      )
      await load(search)
    } catch (caught) {
      setError(describeError(caught))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-[28px] font-semibold tracking-[-0.03em] text-bone">Admin console</h1>
        <p className="mt-1.5 text-[13.5px] leading-relaxed text-ink-400">
          Platform operations, student account status, and security audit trail. Private student
          research content is not exposed here.
        </p>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-xl border border-rust/20 bg-rust/[0.07] px-4 py-3 text-[12.5px] text-rust"
        >
          {error}
        </p>
      )}

      {loading && overview === null ? (
        <div className="rounded-xl border border-hairline bg-surface p-6 text-[13px] text-ink-500">
          Loading platform overview…
        </div>
      ) : (
        <>
          {overview && (
            <section
              aria-label="Platform summary"
              className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-hairline bg-hairline sm:grid-cols-4"
            >
              {[
                { label: 'Total users', value: overview.total_users },
                { label: 'Active', value: overview.active_users },
                { label: 'Pending verify', value: overview.pending_verification_users },
                { label: 'Suspended', value: overview.suspended_users },
                { label: 'Workflows', value: overview.total_workflows },
                { label: 'Runs', value: overview.total_runs },
                { label: 'Providers', value: overview.total_providers },
                { label: 'Tokens used', value: overview.total_tokens_used.toLocaleString() },
              ].map((stat) => (
                <div key={stat.label} className="bg-surface px-4 py-3.5">
                  <p className="text-[11px] font-medium text-ink-500">{stat.label}</p>
                  <p className="mt-1 font-mono text-[20px] font-semibold tabular-nums text-bone">
                    {stat.value}
                  </p>
                </div>
              ))}
            </section>
          )}

          <section className="rounded-xl border border-hairline bg-surface">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-3.5">
              <div>
                <h2 className="text-[14px] font-semibold text-bone">Accounts</h2>
                <p className="text-[11.5px] text-ink-500">
                  Manage student account status. Suspending immediately revokes active sessions.
                </p>
              </div>
              <form onSubmit={handleSearch} className="flex items-center gap-2">
                <input
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search email or name…"
                  className="field h-8 w-52 text-[12px]"
                />
                <button type="submit" className="btn btn-secondary h-8 px-3 text-[12px]">
                  Search
                </button>
              </form>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[600px] border-collapse text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-hairline text-[11px] text-ink-500">
                    <th className="px-5 py-2.5 font-medium">User</th>
                    <th className="px-3 py-2.5 font-medium">Role</th>
                    <th className="px-3 py-2.5 font-medium">Status</th>
                    <th className="px-3 py-2.5 font-medium">Verified</th>
                    <th className="px-5 py-2.5 text-right font-medium">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline">
                  {users.map((u) => (
                    <tr key={u.id} className="hover:bg-surface-hover/50">
                      <td className="px-5 py-3">
                        <p className="font-medium text-bone">{u.name}</p>
                        <p className="text-[11.5px] text-ink-500">{u.email}</p>
                      </td>
                      <td className="px-3 py-3">
                        <span className="rounded-md bg-badge px-2 py-0.5 font-mono text-[10.5px] text-ink-300">
                          {u.role}
                        </span>
                      </td>
                      <td className="px-3 py-3">
                        <span
                          className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${
                            u.status === 'active'
                              ? 'bg-sage/10 text-sage'
                              : u.status === 'suspended'
                                ? 'bg-rust/10 text-rust'
                                : 'bg-amber/10 text-amber'
                          }`}
                        >
                          {u.status.replace('_', ' ')}
                        </span>
                      </td>
                      <td className="px-3 py-3 text-[11.5px] text-ink-400">
                        {u.email_verified ? 'Yes' : 'No'}
                      </td>
                      <td className="px-5 py-3 text-right">
                        {u.role !== 'admin' ? (
                          <button
                            type="button"
                            disabled={busyId === u.id}
                            onClick={() => void toggleStatus(u)}
                            className="btn btn-secondary h-7 px-2.5 text-[11.5px]"
                          >
                            {u.status === 'suspended' ? 'Reactivate' : 'Suspend'}
                          </button>
                        ) : (
                          <span className="text-[11px] text-ink-600">Protected</span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {users.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-5 py-6 text-center text-ink-500">
                        No accounts match your search.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rounded-xl border border-hairline bg-surface">
            <div className="border-b border-hairline px-5 py-3.5">
              <h2 className="text-[14px] font-semibold text-bone">Recent audit events</h2>
            </div>
            <ul className="divide-y divide-hairline">
              {events.map((ev) => (
                <li key={ev.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-[12px]">
                  <div className="flex items-center gap-2.5">
                    <span className="rounded-md bg-badge px-2 py-0.5 font-mono text-[10.5px] text-ink-300">
                      {ev.action}
                    </span>
                    <span className="text-ink-400">
                      {ev.resource_type}
                      {ev.resource_id ? ` · ${ev.resource_id.slice(0, 8)}` : ''}
                    </span>
                  </div>
                  <time className="font-mono text-[10.5px] text-ink-600">
                    {new Date(ev.created_at).toLocaleString()}
                  </time>
                </li>
              ))}
              {events.length === 0 && (
                <li className="px-5 py-6 text-center text-[12px] text-ink-500">
                  No audit events recorded yet.
                </li>
              )}
            </ul>
          </section>
        </>
      )}
    </div>
  )
}
