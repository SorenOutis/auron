import { useState } from 'react'

import { AppShell } from './components/AppShell'
import type { View } from './components/AppShell'
import { AuthProvider, useAuth } from './features/auth/AuthContext'
import { LoginPage } from './features/auth/LoginPage'
import { DashboardPage } from './pages/DashboardPage'
import { ProviderSettingsPage } from './pages/ProviderSettingsPage'

function Routes() {
  const { status } = useAuth()
  const [view, setView] = useState<View>('dashboard')

  // Two views, so navigation is state rather than a router. A router arrives with the
  // workflow monitor and history pages, when there are URLs worth having.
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
    <AppShell current={view} onNavigate={setView}>
      {view === 'dashboard' ? (
        <DashboardPage onManageProviders={() => setView('providers')} />
      ) : (
        <ProviderSettingsPage />
      )}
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
