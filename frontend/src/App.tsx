import { useCallback, useEffect, useState } from 'react'

import { AuronMark } from './components/AuronMark'
import { AppShell } from './components/AppShell'
import type { View } from './components/AppShell'
import { AuthProvider } from './features/auth/AuthContext'
import { useAuth } from './features/auth/auth-context'
import { LoginPage } from './features/auth/LoginPage'
import { api } from './lib/api'
import type { ResearchProject, Workflow } from './lib/api'
import { HOME, navigate, replaceRoute, useRoute } from './lib/router'
import { AdminPage } from './pages/AdminPage'
import { DashboardPage } from './pages/DashboardPage'
import { DefensePracticePage } from './pages/DefensePracticePage'
import { DiscoveryPage } from './pages/DiscoveryPage'
import { EvalsPage } from './pages/EvalsPage'
import { LibraryPage } from './pages/LibraryPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { ProviderSettingsPage } from './pages/ProviderSettingsPage'
import { SkillsPage } from './pages/SkillsPage'
import { StatisticsLabPage } from './pages/StatisticsLabPage'
import { WorkflowPage } from './pages/WorkflowPage'
import { WritingStudioPage } from './pages/WritingStudioPage'

function Workspace() {
  //: The address bar is the navigation state: a conversation, a record, and a settings
  //: page are all linkable, and back/forward need nothing from this component.
  const route = useRoute()
  const [conversations, setConversations] = useState<Workflow[] | null>(null)
  const [projects, setProjects] = useState<ResearchProject[]>([])
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(true)

  const conversationId = route.view === 'dashboard' ? route.conversationId : null
  const openWorkflowId = route.view === 'workflow' ? route.workflowId : null

  const refreshProjects = useCallback(async () => {
    const loader = api.listProjects
    if (typeof loader !== 'function') return
    try {
      setProjects(await loader(false))
    } catch {
      // Keep existing list on transient errors.
    }
  }, [])

  const refreshConversations = useCallback(async () => {
    try {
      const page = await api.listWorkflows(50, activeProjectId)
      setConversations(page.items)
    } catch {
      setConversations((current) => current ?? [])
    }
  }, [activeProjectId])

  useEffect(() => {
    void refreshProjects()
  }, [refreshProjects])

  useEffect(() => {
    void refreshConversations()
  }, [refreshConversations])

  const startConversation = (workflow: Workflow) => {
    setConversations((current) => [
      workflow,
      ...(current ?? []).filter((item) => item.id !== workflow.id),
    ])
    navigate({ view: 'dashboard', conversationId: workflow.id })
  }

  const openRecord = (id: string) => {
    navigate({ view: 'workflow', workflowId: id })
  }

  const deleteConversation = async (id: string) => {
    await api.deleteWorkflow(id)
    setConversations((current) => current?.filter((item) => item.id !== id) ?? null)
    // Leaving the address bar on a deleted conversation would make the next reload a 404.
    if (conversationId === id || openWorkflowId === id) {
      replaceRoute(HOME)
    }
  }

  const navigateTo = (view: View) => {
    if (view === 'providers') navigate({ view: 'providers' })
    else if (view === 'projects') navigate({ view: 'projects' })
    else if (view === 'discovery') navigate({ view: 'discovery' })
    else if (view === 'library') navigate({ view: 'library' })
    else if (view === 'writing') navigate({ view: 'writing' })
    else if (view === 'statistics') navigate({ view: 'statistics' })
    else if (view === 'defense') navigate({ view: 'defense' })
    else if (view === 'skills') navigate({ view: 'skills' })
    else if (view === 'evals') navigate({ view: 'evals' })
    else if (view === 'admin') navigate({ view: 'admin' })
    else navigate(HOME)
  }

  // A tab title is part of knowing where you are, and a page you can link to can be
  // bookmarked under the wrong name instead.
  useEffect(() => {
    const openId = openWorkflowId ?? conversationId
    const title = (conversations ?? []).find((item) => item.id === openId)?.title ?? null
    if (route.view === 'providers') document.title = 'Model providers · Auron'
    else if (route.view === 'projects') document.title = 'My Research · Auron'
    else if (route.view === 'discovery') document.title = 'Research Discovery · Auron'
    else if (route.view === 'library') document.title = 'Literature Library · Auron'
    else if (route.view === 'writing') document.title = 'Writing Studio · Auron'
    else if (route.view === 'statistics') document.title = 'Statistics Lab · Auron'
    else if (route.view === 'defense') document.title = 'Defense Practice · Auron'
    else if (route.view === 'skills') document.title = 'Skills · Auron'
    else if (route.view === 'evals') document.title = 'Evaluations · Auron'
    else if (route.view === 'admin') document.title = 'Admin console · Auron'
    else if (title !== null && route.view === 'workflow')
      document.title = `${title} · Full record · Auron`
    else if (title !== null) document.title = `${title} · Auron`
    else if (route.view === 'workflow') document.title = 'Full record · Auron'
    else document.title = 'Auron'
  }, [route, conversationId, openWorkflowId, conversations])

  return (
    <AppShell
      current={route.view}
      onNavigate={navigateTo}
      conversations={conversations}
      activeConversationId={conversationId ?? openWorkflowId}
      onOpenConversation={(id) => navigate({ view: 'dashboard', conversationId: id })}
      onDeleteConversation={deleteConversation}
      onNewChat={() => navigate(HOME)}
      projects={projects}
      activeProjectId={activeProjectId}
      onSelectProject={(projectId) => {
        setActiveProjectId(projectId)
        navigate(HOME)
      }}
      sidebarOpen={sidebarOpen}
      onSidebarOpenChange={setSidebarOpen}
    >
      {route.view === 'dashboard' && (
        <DashboardPage
          conversationId={conversationId}
          conversations={conversations}
          activeProjectId={activeProjectId}
          onStartConversation={startConversation}
          onOpenRecord={openRecord}
          onManageProviders={() => navigate({ view: 'providers' })}
          onConversationsChanged={refreshConversations}
          sidebarOpen={sidebarOpen}
          onShowSidebar={() => setSidebarOpen(true)}
        />
      )}
      {route.view === 'projects' && (
        <ProjectsPage
          activeProjectId={activeProjectId}
          onSelectProject={(projectId) => {
            setActiveProjectId(projectId)
            navigate(HOME)
          }}
          onProjectsChanged={refreshProjects}
        />
      )}
      {route.view === 'discovery' && (
        <DiscoveryPage projects={projects} activeProjectId={activeProjectId} />
      )}
      {route.view === 'library' && (
        <LibraryPage projects={projects} activeProjectId={activeProjectId} />
      )}
      {route.view === 'writing' && (
        <WritingStudioPage projects={projects} activeProjectId={activeProjectId} />
      )}
      {route.view === 'statistics' && (
        <StatisticsLabPage projects={projects} activeProjectId={activeProjectId} />
      )}
      {route.view === 'defense' && (
        <DefensePracticePage projects={projects} activeProjectId={activeProjectId} />
      )}
      {route.view === 'providers' && <ProviderSettingsPage />}
      {route.view === 'skills' && <SkillsPage />}
      {route.view === 'evals' && <EvalsPage />}
      {route.view === 'admin' && <AdminPage />}
      {route.view === 'workflow' && openWorkflowId !== null && (
        <WorkflowPage
          key={openWorkflowId}
          workflowId={openWorkflowId}
          onBack={() => navigate({ view: 'dashboard', conversationId: openWorkflowId })}
        />
      )}
    </AppShell>
  )
}

function Routes() {
  const { status } = useAuth()

  useEffect(() => {
    if (status === 'anonymous') document.title = 'Sign in · Auron'
  }, [status])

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
