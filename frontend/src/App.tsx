import { useEffect, useState } from "react";
import { AppShell } from "./components/AppShell";
import type { BannerNotice, NavSectionId } from "./components/AppShell";
import { fetchHealth } from "./services/repositoryApi";
import "./App.css";

export function App() {
  const [activeSection, setActiveSection] = useState<NavSectionId>("overview");
  const [backendHealthy, setBackendHealthy] = useState<boolean | null>(null);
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

  const dismissNotice = (id: string) => {
    setNotices((prev) => prev.filter((item) => item.id !== id));
  };

  return (
    <AppShell
      activeSection={activeSection}
      onSelectSection={setActiveSection}
      backendHealthy={backendHealthy}
      notices={notices}
      onDismissNotice={dismissNotice}
    >
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">ContractMedic Workspace</h1>
            <p className="cm-subtitle">
              Autonomous API contract inspection, mismatch reasoning, approval-gated patching, and verification.
            </p>
          </div>
        </div>
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">Section: {activeSection}</p>
          <p className="cm-empty-state__desc">
            Connect or upload a repository under Repositories, inspect findings in API Intelligence, or run an agent session in Agent Workspace.
          </p>
          <div className="cm-actions">
            <button type="button" className="cm-btn cm-btn--primary" onClick={() => setActiveSection("repositories")}>
              Go to Repositories
            </button>
            <button type="button" className="cm-btn" onClick={() => setActiveSection("agent")}>
              Open Agent Workspace
            </button>
          </div>
        </div>
      </section>
    </AppShell>
  );
}

export default App;