import { AppShell } from './components/AppShell'
import { AuthProvider, useAuth } from './features/auth/AuthContext'
import { LoginPage } from './features/auth/LoginPage'
import { DashboardPage } from './pages/DashboardPage'

function Routes() {
  const { status } = useAuth()

  // The dashboard is the only page so far, so routing is a two-way switch. A router
  // arrives with the workflow monitor and history pages, not before: adding it now
  // would be configuration with nothing to configure.
  if (status === 'loading') {
    return (
      <main className="flex min-h-full items-center justify-center">
        <p className="text-sm text-slate-500">Loading…</p>
      </main>
    )
  }

  if (status === 'anonymous') {
    return <LoginPage />
  }

  return (
    <AppShell>
      <DashboardPage />
    </AppShell>
  )
}

export function App() {
  return (
    <AuthProvider>
      <Routes />
    </AuthProvider>
  )
}

export default App
