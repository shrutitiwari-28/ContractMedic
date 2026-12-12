import React, { useMemo, useState } from "react";
import { extractFindingsFromArtifacts } from "../services/contractApi";
import type { MismatchFinding, MismatchSeverity } from "../services/contractApi";
import type { RepositoryRecord } from "../services/repositoryApi";
import type { NavSectionId } from "./AppShell";

interface ContractIntelligenceViewProps {
  repository: RepositoryRecord | null;
  sessionArtifacts?: Record<string, unknown>;
  onNavigate: (section: NavSectionId) => void;
  onSelectFindingForRepair?: (finding: MismatchFinding) => void;
}

const SEVERITY_ORDER: MismatchSeverity[] = ["critical", "high", "medium", "low"];

export const ContractIntelligenceView: React.FC<ContractIntelligenceViewProps> = ({
  repository,
  sessionArtifacts,
  onNavigate,
  onSelectFindingForRepair,
}) => {
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedSeverity, setSelectedSeverity] = useState<"all" | MismatchSeverity>("all");
  const [selectedFindingId, setSelectedFindingId] = useState<string | null>(null);

  const findings = useMemo(
    () => extractFindingsFromArtifacts(sessionArtifacts),
    [sessionArtifacts],
  );

  const counts = useMemo(() => {
    const acc: Record<MismatchSeverity, number> = {
      critical: 0,
      high: 0,
      medium: 0,
      low: 0,
    };
    for (const f of findings) {
      acc[f.severity] += 1;
    }
    return acc;
  }, [findings]);

  const filteredFindings = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return findings.filter((f) => {
      if (selectedSeverity !== "all" && f.severity !== selectedSeverity) {
        return false;
      }
      if (!q) return true;
      const hay = [
        f.title,
        f.description,
        f.endpoint || "",
        f.category,
        f.filePath || "",
        f.frontendEvidence || "",
        f.backendEvidence || "",
      ]
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });
  }, [findings, searchQuery, selectedSeverity]);

  const activeFinding =
    filteredFindings.find((f) => f.id === selectedFindingId) ||
    filteredFindings[0] ||
    null;

  if (!repository) {
    return (
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">API Intelligence</h1>
            <p className="cm-subtitle">Inspect frontend/backend API contract mismatches and endpoint evidence.</p>
          </div>
        </div>
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">No repository selected</p>
          <p className="cm-empty-state__desc">
            Connect a repository and run an inspection or agent session to populate contract findings.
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

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">API Intelligence — {repository.name}</h1>
            <p className="cm-subtitle">
              Deterministic mismatch findings from backend contract analysis.
            </p>
          </div>
          <div className="cm-actions">
            <button type="button" className="cm-btn cm-btn--primary" onClick={() => onNavigate("agent")}>
              Run Mismatch Scan in Agent
            </button>
          </div>
        </div>

        <div className="cm-kpi-grid">
          <div className="cm-kpi">
            <div className="cm-kpi__label">Total Findings</div>
            <div className="cm-kpi__val cm-mono">{String(findings.length)}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Critical</div>
            <div className="cm-kpi__val cm-mono cm-sev-text--critical">{String(counts.critical)}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">High</div>
            <div className="cm-kpi__val cm-mono cm-sev-text--high">{String(counts.high)}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Medium</div>
            <div className="cm-kpi__val cm-mono cm-sev-text--medium">{String(counts.medium)}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Low</div>
            <div className="cm-kpi__val cm-mono cm-sev-text--low">{String(counts.low)}</div>
          </div>
        </div>

        <div className="cm-filter-bar">
          <input
            type="text"
            className="cm-search-input"
            placeholder="Filter by endpoint, field, category, or file path..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <div className="cm-filter-pills">
            <button
              type="button"
              className={`cm-chip ${selectedSeverity === "all" ? "cm-chip--active" : ""}`}
              onClick={() => setSelectedSeverity("all")}
            >
              All ({findings.length})
            </button>
            {SEVERITY_ORDER.map((sev) => (
              <button
                key={sev}
                type="button"
                className={`cm-chip ${selectedSeverity === sev ? "cm-chip--active" : ""}`}
                onClick={() => setSelectedSeverity(sev)}
              >
                {sev.toUpperCase()} ({counts[sev]})
              </button>
            ))}
          </div>
        </div>
      </section>

      {filteredFindings.length === 0 ? (
        <section className="cm-card">
          <div className="cm-empty-state">
            <p className="cm-empty-state__title">No contract mismatches match the current view</p>
            <p className="cm-empty-state__desc">
              {findings.length === 0
                ? "Run an agent analysis session on this repository to extract contracts and detect mismatches."
                : "Adjust your search text or severity filter to see findings."}
            </p>
            {findings.length === 0 && (
              <div className="cm-actions">
                <button type="button" className="cm-btn cm-btn--primary" onClick={() => onNavigate("agent")}>
                  Open Agent Workspace
                </button>
              </div>
            )}
          </div>
        </section>
      ) : (
        <div className="cm-grid-2">
          <section className="cm-card">
            <h2 className="cm-title">Findings ({filteredFindings.length})</h2>
            <div className="cm-finding-list">
              {filteredFindings.map((f) => {
                const isSelected = activeFinding?.id === f.id;
                return (
                  <button
                    key={f.id}
                    type="button"
                    className={`cm-finding-card ${isSelected ? "cm-finding-card--active" : ""}`}
                    onClick={() => setSelectedFindingId(f.id)}
                  >
                    <div className="cm-finding-card__top">
                      <span className={`cm-sev-badge cm-sev-badge--${f.severity}`}>
                        {f.severity.toUpperCase()}
                      </span>
                      <span className="cm-tag cm-mono">{f.category}</span>
                      {f.endpoint && <span className="cm-mono cm-endpoint-tag">{f.endpoint}</span>}
                    </div>
                    <div className="cm-finding-card__title">{f.title}</div>
                    <div className="cm-finding-card__desc">{f.description}</div>
                    {f.filePath && (
                      <div className="cm-finding-card__loc cm-mono">
                        {f.filePath}
                        {typeof f.line === "number" ? `:${f.line}` : ""}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>
          </section>

          {activeFinding && (
            <section className="cm-card">
              <div className="cm-card__header">
                <div>
                  <span className={`cm-sev-badge cm-sev-badge--${activeFinding.severity}`}>
                    {activeFinding.severity.toUpperCase()}
                  </span>
                  <h2 className="cm-title cm-mt-8">{activeFinding.title}</h2>
                  {activeFinding.endpoint && (
                    <div className="cm-mono cm-endpoint-tag cm-mt-4">{activeFinding.endpoint}</div>
                  )}
                </div>
                {onSelectFindingForRepair && (
                  <button
                    type="button"
                    className="cm-btn cm-btn--primary"
                    onClick={() => {
                      onSelectFindingForRepair(activeFinding);
                      onNavigate("repairs");
                    }}
                  >
                    Review Repair
                  </button>
                )}
              </div>

              <p className="cm-subtitle">{activeFinding.description}</p>

              <div className="cm-evidence-box">
                <div className="cm-meta-label">Frontend Evidence</div>
                <pre className="cm-pre cm-mono">
                  {activeFinding.frontendEvidence || "Not provided in mismatch artifact."}
                </pre>
              </div>

              <div className="cm-evidence-box">
                <div className="cm-meta-label">Backend Evidence</div>
                <pre className="cm-pre cm-mono">
                  {activeFinding.backendEvidence || "Not provided in mismatch artifact."}
                </pre>
              </div>

              <div className="cm-detail-block">
                <div className="cm-detail-row">
                  <span className="cm-meta-label">File Location</span>
                  <span className="cm-mono">
                    {activeFinding.filePath
                      ? `${activeFinding.filePath}${typeof activeFinding.line === "number" ? `:${activeFinding.line}` : ""}`
                      : "Not specified"}
                  </span>
                </div>
                <div className="cm-detail-row">
                  <span className="cm-meta-label">Category</span>
                  <span className="cm-mono">{activeFinding.category}</span>
                </div>
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
};