import React from "react";
import type { RepositoryRecord } from "../services/repositoryApi";
import type { NavSectionId } from "./AppShell";

interface RepositoryOverviewProps {
  repository: RepositoryRecord | null;
  sessionArtifacts?: Record<string, unknown>;
  onNavigate: (section: NavSectionId) => void;
}

function asStringArray(val: unknown): string[] {
  if (!Array.isArray(val)) return [];
  return val
    .map((item) => {
      if (typeof item === "string") return item;
      if (typeof item === "object" && item !== null) {
        const rec = item as Record<string, unknown>;
        if (typeof rec.name === "string") return rec.name;
        if (typeof rec.language === "string") return rec.language;
        if (typeof rec.framework === "string") return rec.framework;
      }
      return "";
    })
    .filter((s) => s.length > 0);
}

function asEndpointArray(val: unknown): string[] {
  if (!Array.isArray(val)) return [];
  return val
    .map((item) => {
      if (typeof item === "string") return item;
      if (typeof item === "object" && item !== null) {
        const rec = item as Record<string, unknown>;
        const method = typeof rec.method === "string" ? `${rec.method.toUpperCase()} ` : "";
        const path = typeof rec.path === "string" ? rec.path : typeof rec.endpoint === "string" ? rec.endpoint : "";
        const line = typeof rec.line === "number" ? ` (L${rec.line})` : "";
        return `${method}${path}${line}`.trim();
      }
      return "";
    })
    .filter((s) => s.length > 0);
}

export const RepositoryOverview: React.FC<RepositoryOverviewProps> = ({
  repository,
  sessionArtifacts,
  onNavigate,
}) => {
  if (!repository) {
    return (
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Repository Overview</h1>
            <p className="cm-subtitle">Inspect languages, frameworks, file layout, and discovered endpoints.</p>
          </div>
        </div>
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">No repository selected</p>
          <p className="cm-empty-state__desc">
            Upload a ZIP file or connect a GitHub repository first to view real inspection results.
          </p>
          <div className="cm-actions">
            <button type="button" className="cm-btn cm-btn--primary" onClick={() => onNavigate("repositories")}>
              Go to Repositories
            </button>
          </div>
        </div>
      </section>
    );
  }

  const raw = repository.raw || {};
  const structure =
    (typeof raw.structure === "object" && raw.structure !== null
      ? (raw.structure as Record<string, unknown>)
      : typeof sessionArtifacts?.structure === "object" && sessionArtifacts?.structure !== null
      ? (sessionArtifacts.structure as Record<string, unknown>)
      : raw) as Record<string, unknown>;

  const languages = asStringArray(raw.languages ?? structure.languages);
  const frameworks = asStringArray(raw.frameworks ?? structure.frameworks);
  const filesList = asStringArray(raw.files ?? structure.files);
  const fileCount =
    typeof raw.file_count === "number"
      ? raw.file_count
      : typeof structure.file_count === "number"
      ? structure.file_count
      : filesList.length > 0
      ? filesList.length
      : null;

  const backendRoutes = asEndpointArray(raw.backend_routes ?? structure.backend_routes ?? sessionArtifacts?.backend_routes);
  const frontendCalls = asEndpointArray(raw.frontend_calls ?? structure.frontend_calls ?? sessionArtifacts?.frontend_calls);

  const frontendDirs = asStringArray(structure.frontend_dirs ?? raw.frontend_dirs);
  const backendDirs = asStringArray(structure.backend_dirs ?? raw.backend_dirs);

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Repository Overview — {repository.name}</h1>
            <p className="cm-subtitle">
              Source: <span className="cm-tag">{repository.sourceType.toUpperCase()}</span>{" "}
              Status: <span className="cm-tag cm-tag--accent">{repository.status}</span>
            </p>
          </div>
          <div className="cm-actions">
            <button type="button" className="cm-btn cm-btn--primary" onClick={() => onNavigate("agent")}>
              Run Agent Inspection
            </button>
            <button type="button" className="cm-btn" onClick={() => onNavigate("intelligence")}>
              View API Intelligence
            </button>
          </div>
        </div>

        <div className="cm-kpi-grid">
          <div className="cm-kpi">
            <div className="cm-kpi__label">Languages</div>
            <div className="cm-kpi__val">{languages.length > 0 ? languages.join(", ") : "Pending scan"}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Frameworks</div>
            <div className="cm-kpi__val">{frameworks.length > 0 ? frameworks.join(", ") : "Pending scan"}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Relevant Files</div>
            <div className="cm-kpi__val cm-mono">{fileCount !== null ? String(fileCount) : "Pending scan"}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Backend Routes</div>
            <div className="cm-kpi__val cm-mono">{String(backendRoutes.length)}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Frontend API Calls</div>
            <div className="cm-kpi__val cm-mono">{String(frontendCalls.length)}</div>
          </div>
        </div>
      </section>

      <div className="cm-grid-2">
        <section className="cm-card">
          <h2 className="cm-title">Frontend / Backend Structure</h2>
          <p className="cm-subtitle">Observed repository directories and file paths.</p>
          <div className="cm-detail-block">
            <div className="cm-detail-row">
              <span className="cm-meta-label">Repository ID</span>
              <span className="cm-mono">{repository.id}</span>
            </div>
            {repository.repoPath && (
              <div className="cm-detail-row">
                <span className="cm-meta-label">Local Path</span>
                <span className="cm-mono">{repository.repoPath}</span>
              </div>
            )}
            <div className="cm-detail-row">
              <span className="cm-meta-label">Frontend Dirs</span>
              <span className="cm-mono">{frontendDirs.length > 0 ? frontendDirs.join(", ") : "Not reported"}</span>
            </div>
            <div className="cm-detail-row">
              <span className="cm-meta-label">Backend Dirs</span>
              <span className="cm-mono">{backendDirs.length > 0 ? backendDirs.join(", ") : "Not reported"}</span>
            </div>
          </div>

          {filesList.length > 0 && (
            <div className="cm-file-preview">
              <div className="cm-meta-label">Sample Files ({Math.min(filesList.length, 12)} of {filesList.length})</div>
              <ul className="cm-code-list cm-mono">
                {filesList.slice(0, 12).map((f) => (
                  <li key={f}>{f}</li>
                ))}
              </ul>
            </div>
          )}
        </section>

        <section className="cm-card">
          <h2 className="cm-title">Discovered Routes & API Calls</h2>
          <p className="cm-subtitle">Actual endpoints reported by backend extraction or session artifacts.</p>

          <div className="cm-detail-block">
            <div className="cm-meta-label">Backend Routes ({backendRoutes.length})</div>
            {backendRoutes.length === 0 ? (
              <div className="cm-hint">No backend routes extracted yet. Run an agent session to extract contracts.</div>
            ) : (
              <ul className="cm-code-list cm-mono">
                {backendRoutes.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
          </div>

          <div className="cm-detail-block">
            <div className="cm-meta-label">Frontend API Calls ({frontendCalls.length})</div>
            {frontendCalls.length === 0 ? (
              <div className="cm-hint">No frontend API calls extracted yet.</div>
            ) : (
              <ul className="cm-code-list cm-mono">
                {frontendCalls.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
    </div>
  );
};