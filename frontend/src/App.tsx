import { useCallback, useEffect, useState } from 'react'

import { AuronMark } from './components/AuronMark'
import { AppShell } from './components/AppShell'
import type { View } from './components/AppShell'
import { AuthProvider } from './features/auth/AuthContext'
import { useAuth } from './features/auth/auth-context'
import { LoginPage } from './features/auth/LoginPage'
import { api } from './lib/api'
import type { Workflow } from './lib/api'
import { DashboardPage } from './pages/DashboardPage'
import { EvalsPage } from './pages/EvalsPage'
import { ProviderSettingsPage } from './pages/ProviderSettingsPage'
import { WorkflowPage } from './pages/WorkflowPage'

function Workspace() {
  const [view, setView] = useState<View>('dashboard')
  const [conversations, setConversations] = useState<Workflow[] | null>(null)
  //: The chat and the full record are two views of one conversation. Holding the id in
  //: the shell is what lets the sidebar keep its place while the record is open.
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [openWorkflowId, setOpenWorkflowId] = useState<string | null>(null)

  const refreshConversations = useCallback(async () => {
    try {
      const page = await api.listWorkflows()
      setConversations(page.items)
    } catch {
      // The list is navigation, not the record: keep what is already known and show an
      // honest empty list only on the first load, rather than blanking a conversation
      // the reader is still looking at because of one failed request.
      setConversations((current) => current ?? [])
    }
  }, [])

  useEffect(() => {
    void refreshConversations()
  }, [refreshConversations])

  const startConversation = (workflow: Workflow) => {
    setConversations((current) => [
      workflow,
      ...(current ?? []).filter((item) => item.id !== workflow.id),
    ])
    setConversationId(workflow.id)
    setView('dashboard')
  }

  const openRecord = (id: string) => {
    setOpenWorkflowId(id)
    setView('workflow')
  }

  const deleteConversation = async (id: string) => {
    await api.deleteWorkflow(id)
    setConversations((current) => current?.filter((item) => item.id !== id) ?? null)
    if (conversationId === id) setConversationId(null)
    if (openWorkflowId === id) {
      setOpenWorkflowId(null)
      setView('dashboard')
    }
  }

  return (
    <AppShell
      current={view}
      onNavigate={setView}
      conversations={conversations}
      activeConversationId={conversationId}
      onOpenConversation={(id) => {
        setConversationId(id)
        setView('dashboard')
      }}
      onDeleteConversation={deleteConversation}
      onNewChat={() => {
        setConversationId(null)
        setView('dashboard')
      }}
    >
      {view === 'dashboard' && (
        <DashboardPage
          conversationId={conversationId}
          conversations={conversations}
          onStartConversation={startConversation}
          onOpenRecord={openRecord}
          onManageProviders={() => setView('providers')}
          onConversationsChanged={refreshConversations}
        />
      )}
      {view === 'providers' && <ProviderSettingsPage />}
      {view === 'evals' && <EvalsPage />}
      {view === 'workflow' && openWorkflowId !== null && (
        <WorkflowPage
          key={openWorkflowId}
          workflowId={openWorkflowId}
          onBack={() => setView('dashboard')}
        />
      )}
    </AppShell>
  )
}

function Routes() {
  const { status } = useAuth()

  if (status === 'loading') {
    return (
      <main className="flex min-h-full items-center justify-center bg-canvas">
        <div className="flex items-center gap-3">
          <span className="marker-live">
            <AuronMark size="md" />
          </span>
          <p className="text-[12px] text-ink-500">Loading workspace…</p>
        </div>
      </main>
    )
  }

  if (status === 'anonymous') {
    return <LoginPage />
  }

  return <Workspace />
}

export function App() {
  return (
    <AuthProvider>
      <Routes />
    </AuthProvider>
  )
}

export default App
