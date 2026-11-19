import { useState } from 'react'

import { AppShell } from './components/AppShell'
import type { View } from './components/AppShell'
import { AuthProvider, useAuth } from './features/auth/AuthContext'
import { LoginPage } from './features/auth/LoginPage'
import { DashboardPage } from './pages/DashboardPage'
import { EvalsPage } from './pages/EvalsPage'
import { ProviderSettingsPage } from './pages/ProviderSettingsPage'
import { WorkflowPage } from './pages/WorkflowPage'

function Routes() {
  const { status } = useAuth()
  const [view, setView] = useState<View>('dashboard')
  const [openWorkflowId, setOpenWorkflowId] = useState<string | null>(null)

  // Three views, so navigation is still state rather than a router. The workflow detail
  // page holds its own id, which is the point at which a router starts earning its keep
  // — that arrives with the run monitor in Phase 4.
  if (status === 'loading') {
    return (
      <main className="flex min-h-full items-center justify-center">
        <p className="text-sm text-ink-500">Loading…</p>
      </main>
    )
  }

  if (status === 'anonymous') {
    return <LoginPage />
  }

  if (view === 'workflow' && openWorkflowId !== null) {
    return (
      <AppShell current={view} onNavigate={setView}>
        <WorkflowPage key={openWorkflowId} workflowId={openWorkflowId} />
      </AppShell>
    )
  }

  return (
    <AppShell current={view} onNavigate={setView}>
      {view === 'dashboard' && (
        <DashboardPage
          onManageProviders={() => setView('providers')}
          onOpenWorkflow={(id) => {
            setOpenWorkflowId(id)
            setView('workflow')
          }}
        />
      )}
      {view === 'providers' && <ProviderSettingsPage />}
      {view === 'evals' && <EvalsPage />}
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
