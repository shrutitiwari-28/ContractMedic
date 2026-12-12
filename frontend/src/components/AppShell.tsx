import React, { useState } from "react";
import { SeamBand } from "./SeamBand";

export type NavSectionId =
  | "overview"
  | "repositories"
  | "intelligence"
  | "agent"
  | "repairs"
  | "verification"
  | "settings";

export interface NavItemConfig {
  id: NavSectionId;
  label: string;
  badge?: string | number;
}

export interface BannerNotice {
  id: string;
  kind: "info" | "success" | "warning" | "error";
  message: string;
}

interface AppShellProps {
  activeSection: NavSectionId;
  onSelectSection: (section: NavSectionId) => void;
  navBadges?: Partial<Record<NavSectionId, string | number>>;
  activeRepositoryName?: string | null;
  activeRepositorySource?: string | null;
  activeSessionId?: string | null;
  activeSessionState?: string | null;
  backendHealthy?: boolean | null;
  notices?: BannerNotice[];
  onDismissNotice?: (id: string) => void;
  children: React.ReactNode;
}

const NAV_ITEMS: NavItemConfig[] = [
  { id: "overview", label: "Overview" },
  { id: "repositories", label: "Repositories" },
  { id: "intelligence", label: "API Intelligence" },
  { id: "agent", label: "Agent Workspace" },
  { id: "repairs", label: "Repair Center" },
  { id: "verification", label: "Verification" },
  { id: "settings", label: "Settings" },
];

export const AppShell: React.FC<AppShellProps> = ({
  activeSection,
  onSelectSection,
  navBadges = {},
  activeRepositoryName,
  activeRepositorySource,
  activeSessionId,
  activeSessionState,
  backendHealthy,
  notices = [],
  onDismissNotice,
  children,
}) => {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="cm-app">
      <aside className={`cm-sidebar ${mobileNavOpen ? "cm-sidebar--open" : ""}`} aria-label="Primary Navigation">
        <div className="cm-brand">
          <div className="cm-brand__mark" aria-hidden="true">CM</div>
          <div>
            <div className="cm-brand__name">ContractMedic</div>
            <div className="cm-brand__sub">API Integration Agent</div>
          </div>
        </div>

        <nav className="cm-nav">
          {NAV_ITEMS.map((item) => {
            const isActive = activeSection === item.id;
            const badge = navBadges[item.id];
            return (
              <button
                key={item.id}
                type="button"
                aria-current={isActive ? "page" : undefined}
                className={`cm-nav__item ${isActive ? "cm-nav__item--active" : ""}`}
                onClick={() => {
                  onSelectSection(item.id);
                  setMobileNavOpen(false);
                }}
              >
                <span>{item.label}</span>
                {badge !== undefined && badge !== "" && (
                  <span className="cm-nav__badge">{badge}</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="cm-sidebar__footer">
          <div className="cm-meta-row">
            <span className="cm-meta-label">Repo</span>
            <span className="cm-meta-val" title={activeRepositoryName || "None selected"}>
              {activeRepositoryName || "No repo selected"}
            </span>
          </div>
          <div className="cm-meta-row">
            <span className="cm-meta-label">Session</span>
            <span className="cm-meta-val cm-mono">
              {activeSessionId ? activeSessionId.slice(0, 14) : "Idle"}
            </span>
          </div>
        </div>
      </aside>

      <div className="cm-main-column">
        <header className="cm-topbar">
          <div className="cm-topbar__left">
            <button
              type="button"
              className="cm-menu-btn"
              aria-label="Toggle navigation"
              onClick={() => setMobileNavOpen((prev) => !prev)}
            >
              Menu
            </button>
            <div className="cm-repo-pill">
              <span className="cm-repo-pill__label">Active Repo:</span>
              <strong>{activeRepositoryName || "None"}</strong>
              {activeRepositorySource && (
                <span className="cm-tag">{activeRepositorySource}</span>
              )}
            </div>
            {activeSessionId && (
              <div className="cm-session-pill">
                <span className="cm-mono">{activeSessionId}</span>
                {activeSessionState && <span className="cm-tag cm-tag--accent">{activeSessionState}</span>}
              </div>
            )}
          </div>

          <div className="cm-topbar__right">
            <span
              className={`cm-health-pill ${
                backendHealthy === true
                  ? "cm-health-pill--ok"
                  : backendHealthy === false
                  ? "cm-health-pill--err"
                  : "cm-health-pill--unk"
              }`}
            >
              {backendHealthy === true
                ? "API Online"
                : backendHealthy === false
                ? "API Offline"
                : "API Checking"}
            </span>
          </div>
        </header>

        <SeamBand state={activeSessionState} repo={activeRepositoryName} />

        {notices.length > 0 && (
          <div className="cm-notices" role="region" aria-label="Notifications">
            {notices.map((n) => (
              <div key={n.id} className={`cm-notice cm-notice--${n.kind}`}>
                <span>{n.message}</span>
                {onDismissNotice && (
                  <button
                    type="button"
                    className="cm-notice__close"
                    aria-label="Dismiss notice"
                    onClick={() => onDismissNotice(n.id)}
                  >
                    x
                  </button>
                )}
              </div>
            ))}
          </div>
        )}

        <main className="cm-workspace">{children}</main>
      </div>
    </div>
  );
};