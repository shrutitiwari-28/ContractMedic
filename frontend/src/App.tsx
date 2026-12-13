import { useCallback, useEffect, useState } from "react";
import { AppShell } from "./components/AppShell";
import type { BannerNotice, NavSectionId } from "./components/AppShell";
import { RepositoryWorkspace } from "./components/RepositoryWorkspace";
import { RepositoryOverview } from "./components/RepositoryOverview";
import { ContractIntelligenceView } from "./components/ContractIntelligenceView";
import { AgentLaunchPanel } from "./components/AgentLaunchPanel";
import { AgentTimelinePanel } from "./components/AgentTimelinePanel";
import { AgentPlanViewer } from "./components/AgentPlanViewer";
import { ReasoningPanel } from "./components/ReasoningPanel";
import { RepairCenterPanel } from "./components/RepairCenterPanel";
import { VerificationHistoryPanel } from "./components/VerificationHistoryPanel";
import { SettingsPanel } from "./components/SettingsPanel";
import type { AgentPlanDto, AgentSessionDto } from "./services/agentApi";
import { extractFindingsFromArtifacts } from "./services/contractApi";
import type { MismatchFinding } from "./services/contractApi";
import { fetchHealth } from "./services/repositoryApi";
import type { RepositoryRecord } from "./services/repositoryApi";
import "./App.css";
import "./workspace.css";
import { Suspense, lazy } from "react";
const Landing = lazy(() => import("./landing/Landing"));

function Workspace() {
  const [activeSection, setActiveSection] = useState<NavSectionId>("repositories");
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
  const [repositories, setRepositories] = useState<RepositoryRecord[]>([]);
  const [activeRepository, setActiveRepository] = useState<RepositoryRecord | null>(null);
  const [activeSession, setActiveSession] = useState<AgentSessionDto | null>(null);
  const [sessionArtifacts, setSessionArtifacts] = useState<Record<string, unknown>>({});
  const [selectedFinding, setSelectedFinding] = useState<MismatchFinding | null>(null);
  const [notices, setNotices] = useState<BannerNotice[]>([]);

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (active) {
          setBackendHealthy(res.status === "healthy" || Boolean(res.status));
        }
      })
      .catch(() => {
        if (active) setBackendHealthy(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const addNotice = useCallback((kind: BannerNotice["kind"], message: string) => {
    const id = `notice_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setNotices((prev) => [...prev.slice(-3), { id, kind, message }]);
  }, []);

  const dismissNotice = useCallback((id: string) => {
    setNotices((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const handleRepositoryRegistered = useCallback(
    (repo: RepositoryRecord, noticeMessage: string) => {
      setRepositories((prev) => {
        const filtered = prev.filter((r) => !(r.sourceType === repo.sourceType && r.name === repo.name));
        return [repo, ...filtered];
      });
      setActiveRepository(repo);
      setSessionArtifacts({});
      setSelectedFinding(null);
      addNotice("success", noticeMessage);
    },
    [addNotice],
  );

  const handleSessionStarted = useCallback(
    ({
      session,
      plan,
      artifacts,
      stoppedReason,
    }: {
      session: AgentSessionDto;
      plan: AgentPlanDto | null;
      artifacts: Record<string, unknown>;
      stoppedReason?: string | null;
    }) => {
      const mergedSession: AgentSessionDto = plan ? { ...session, plan } : session;
      setActiveSession(mergedSession);
      setSessionArtifacts(artifacts);
      addNotice(
        "info",
        stoppedReason
          ? `Session ${mergedSession.session_id} (${mergedSession.state}): ${stoppedReason}`
          : `Session ${mergedSession.session_id} started (${mergedSession.state}).`,
      );
    },
    [addNotice],
  );

  const handleSessionSynced = useCallback((updated: AgentSessionDto) => {
    setActiveSession((prev) => (prev ? { ...prev, ...updated } : updated));
  }, []);

  const findingsCount = extractFindingsFromArtifacts(sessionArtifacts).length;

  return (
    <AppShell
      activeSection={activeSection}
      onSelectSection={setActiveSection}
      navBadges={{
        repositories: repositories.length || undefined,
        intelligence: findingsCount || undefined,
      }}
      activeRepositoryName={activeRepository?.name || null}
      activeRepositorySource={activeRepository?.sourceType || null}
      activeSessionId={activeSession?.session_id || null}
      activeSessionState={activeSession?.state || null}
      backendHealthy={backendHealthy}
      notices={notices}
      onDismissNotice={dismissNotice}
    >
      {activeSection === "repositories" && (
        <RepositoryWorkspace
          repositories={repositories}
          activeRepository={activeRepository}
          onSelectRepository={(repo) => {
            setActiveRepository(repo);
            addNotice("info", `Active repository switched to '${repo.name}'.`);
          }}
          onRepositoryRegistered={handleRepositoryRegistered}
          onDemoCompleted={(payload) => {
            handleSessionStarted(payload);
            setActiveSection("repairs");
            addNotice("info", "Guided demo paused at Repair Center ? review diff and approve to apply.");
          }}
          onErrorNotice={(msg) => addNotice("error", msg)}
        />
      )}

      {activeSection === "overview" && (
        <RepositoryOverview
          repository={activeRepository}
          sessionArtifacts={sessionArtifacts}
          onNavigate={setActiveSection}
        />
      )}

      {activeSection === "intelligence" && (
        <div className="cm-stack">
          <ContractIntelligenceView
            repository={activeRepository}
            sessionArtifacts={sessionArtifacts}
            onNavigate={setActiveSection}
            onSelectFindingForRepair={(f) => setSelectedFinding(f)}
          />
          <ReasoningPanel
            repository={activeRepository}
            sessionArtifacts={sessionArtifacts}
            selectedFinding={selectedFinding}
            onNavigate={setActiveSection}
          />
        </div>
      )}

      {activeSection === "agent" && (
        <div className="cm-stack">
          <AgentLaunchPanel
            repositories={repositories}
            activeRepository={activeRepository}
            onSelectRepository={(repo) => setActiveRepository(repo)}
            activeSession={activeSession}
            onSessionStarted={handleSessionStarted}
            onErrorNotice={(msg) => addNotice("error", msg)}
          />
          <AgentPlanViewer
            session={activeSession}
            sessionArtifacts={sessionArtifacts}
            onSessionSynced={handleSessionSynced}
            onNotice={addNotice}
          />
          <AgentTimelinePanel
            sessionId={activeSession?.session_id || null}
            onSessionUpdated={handleSessionSynced}
            onErrorNotice={(msg) => {
              if (msg) addNotice("error", msg);
            }}
          />
        </div>
      )}

      {activeSection === "repairs" && (
        <RepairCenterPanel
          repository={activeRepository}
          activeSession={activeSession}
          sessionArtifacts={sessionArtifacts}
          selectedFinding={selectedFinding}
          onSessionSynced={handleSessionSynced}
          onNotice={addNotice}
        />
      )}

      {activeSection === "verification" && (
        <VerificationHistoryPanel
          repository={activeRepository}
          activeSession={activeSession}
          sessionArtifacts={sessionArtifacts}
          onNotice={addNotice}
        />
      )}

      {activeSection === "settings" && (
        <SettingsPanel
          backendHealthy={backendHealthy}
          onRefreshHealth={(ok) => setBackendHealthy(ok)}
          onNotice={addNotice}
        />
      )}
    </AppShell>
  );
}

export default App;
export function App() {
  const [entered, setEntered] = useState(() => window.location.hash === "#workspace");
  const enter = useCallback(() => {
    window.location.hash = "workspace";
    window.scrollTo(0, 0);
    setEntered(true);
  }, []);
  if (entered) return <Workspace />;
  return (
    <Suspense fallback={null}>
      <Landing onEnter={enter} />
    </Suspense>
  );
}
