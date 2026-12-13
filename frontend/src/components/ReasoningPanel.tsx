import React, { useMemo } from "react";
import { extractFindingsFromArtifacts } from "../services/contractApi";
import type { MismatchFinding } from "../services/contractApi";
import type { RepositoryRecord } from "../services/repositoryApi";
import type { NavSectionId } from "./AppShell";

interface ReasoningPanelProps {
  repository: RepositoryRecord | null;
  sessionArtifacts?: Record<string, unknown>;
  selectedFinding?: MismatchFinding | null;
  onNavigate: (section: NavSectionId) => void;
}

interface ReasoningItem {
  id: string;
  mismatchTitle: string;
  rootCause?: string;
  reasoningText?: string;
  recommendedFix?: string;
  affectedFiles: string[];
  expectedOutcome?: string;
  confidence?: string;
  aiAvailable: boolean;
}

function asStringList(val: unknown): string[] {
  if (!Array.isArray(val)) return [];
  return val
    .map((x) => (typeof x === "string" ? x : typeof x === "object" && x !== null && "file_path" in x ? String((x as Record<string, unknown>).file_path) : ""))
    .filter((s) => s.length > 0);
}

export const ReasoningPanel: React.FC<ReasoningPanelProps> = ({
  repository,
  sessionArtifacts,
  selectedFinding,
  onNavigate,
}) => {
  const findings = useMemo(
    () => extractFindingsFromArtifacts(sessionArtifacts),
    [sessionArtifacts],
  );

  const { aiItems, aiUnavailableReason } = useMemo(() => {
    const art = sessionArtifacts || {};
    const rawReason =
      typeof art.ai_unavailable_reason === "string"
        ? art.ai_unavailable_reason
        : typeof art.ai_note === "string"
        ? art.ai_note
        : typeof art.ai_error === "string"
        ? art.ai_error
        : "";
    const isRateLimitedOrFallback =
      art.ai_disabled === true ||
      art.deterministic_only === true ||
      art.ai_available === false ||
      /429|rate.?limit|quota|unavailable|missing.*key|api.?key|fallback|deterministic/i.test(rawReason);
    const explicitNotice = isRateLimitedOrFallback
      ? (rawReason
          ? `AI unavailable, deterministic findings only — ${rawReason} (patch proposals remain available).`
          : "AI unavailable, deterministic findings only (patch proposals remain available).")
      : (rawReason || null);

    const rawAnalyses = Array.isArray(art.ai_analyses)
      ? art.ai_analyses
      : Array.isArray(art.root_causes)
      ? art.root_causes
      : [];

    const rawProposals = Array.isArray(art.repair_proposals)
      ? art.repair_proposals
      : Array.isArray(art.proposed_repairs)
      ? art.proposed_repairs
      : [];

    const items: ReasoningItem[] = [];

    if (rawAnalyses.length > 0 || rawProposals.length > 0) {
      const count = Math.max(rawAnalyses.length, rawProposals.length);
      for (let i = 0; i < count; i += 1) {
        const a = (rawAnalyses[i] || {}) as Record<string, unknown>;
        const p = (rawProposals[i] || {}) as Record<string, unknown>;
        const confNum =
          typeof a.confidence === "number"
            ? `${Math.round(a.confidence * 100)}%`
            : typeof a.confidence === "string" && a.confidence.trim().length > 0
            ? a.confidence
            : undefined;

        const rootCauseStr =
          typeof a.root_cause === "string"
            ? a.root_cause
            : typeof a.explanation === "string"
            ? a.explanation
            : undefined;
        const reasoningStr =
          typeof a.reasoning === "string"
            ? a.reasoning
            : typeof a.analysis === "string"
            ? a.analysis
            : undefined;
        const fixStr =
          typeof p.summary === "string"
            ? p.summary
            : typeof p.recommended_fix === "string"
            ? p.recommended_fix
            : typeof a.recommended_fix === "string"
            ? a.recommended_fix
            : undefined;
        const outcomeStr =
          typeof p.expected_outcome === "string"
            ? p.expected_outcome
            : typeof a.expected_outcome === "string"
            ? a.expected_outcome
            : undefined;

        const files = [
          ...asStringList(p.affected_files),
          ...asStringList(a.affected_files),
          ...(typeof p.target_file === "string" ? [p.target_file] : []),
        ].filter((v, idx, arr) => arr.indexOf(v) === idx);

        const hasAiPayload = Boolean(rootCauseStr || reasoningStr);

        items.push({
          id: String(a.id || p.id || p.patch_id || `rec_${i + 1}`),
          mismatchTitle: String(
            a.mismatch_title || a.title || p.mismatch_title || p.title || `Recommendation #${i + 1}`,
          ),
          rootCause: rootCauseStr,
          reasoningText: reasoningStr,
          recommendedFix: fixStr,
          affectedFiles: files,
          expectedOutcome: outcomeStr,
          confidence: confNum,
          aiAvailable: hasAiPayload && !isRateLimitedOrFallback,
        });
      }
    }

    return {
      aiItems: items,
      aiUnavailableReason:
        explicitNotice ||
        (items.length === 0
          ? "No AI reasoning or repair proposal artifacts were returned by the backend for this session."
          : null),
    };
  }, [sessionArtifacts]);

  const activeFinding = selectedFinding || findings[0] || null;

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">AI Reasoning & Repair Recommendations</h1>
            <p className="cm-subtitle">
              {repository
                ? `Traceable findings, AI root-cause explanations, and repair suggestions for ${repository.name}.`
                : "Select a repository and run an analysis session to view deterministic and AI reasoning."}
            </p>
          </div>
          <div className="cm-actions">
            <button type="button" className="cm-btn cm-btn--primary" onClick={() => onNavigate("repairs")}>
              Open Repair Center
            </button>
          </div>
        </div>

        {aiUnavailableReason && (
          <div className="cm-notice cm-notice--warning" role="status">
            <span>{aiUnavailableReason}</span>
          </div>
        )}
      </section>

      <div className="cm-grid-2">
        <section className="cm-card">
          <h2 className="cm-title">1. Deterministic Findings ({findings.length})</h2>
          <p className="cm-subtitle">Direct contract analysis results before AI interpretation.</p>

          {activeFinding ? (
            <div className="cm-detail-block">
              <div className="cm-finding-card cm-finding-card--active">
                <div className="cm-finding-card__top">
                  <span className={`cm-sev-badge cm-sev-badge--${activeFinding.severity}`}>
                    {activeFinding.severity.toUpperCase()}
                  </span>
                  <span className="cm-tag cm-mono">{activeFinding.category}</span>
                  {activeFinding.endpoint && <span className="cm-mono cm-endpoint-tag">{activeFinding.endpoint}</span>}
                </div>
                <div className="cm-finding-card__title">{activeFinding.title}</div>
                <div className="cm-finding-card__desc">{activeFinding.description}</div>
                {activeFinding.filePath && (
                  <div className="cm-finding-card__loc cm-mono">
                    {activeFinding.filePath}
                    {typeof activeFinding.line === "number" ? `:${activeFinding.line}` : ""}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="cm-empty-state cm-mt-8">
              <p className="cm-empty-state__title">No deterministic mismatch recorded yet</p>
              <p className="cm-empty-state__desc">Run mismatch detection in Agent Workspace or inspect API Intelligence.</p>
            </div>
          )}
        </section>

        <section className="cm-card">
          <h2 className="cm-title">2 & 3. AI Reasoning & Proposed Repairs ({aiItems.length})</h2>
          <p className="cm-subtitle">Root causes and proposed fixes traceable to backend artifacts.</p>

          {aiItems.length === 0 ? (
            <div className="cm-empty-state cm-mt-8">
              <p className="cm-empty-state__title">AI reasoning unavailable for current state</p>
              <p className="cm-empty-state__desc">
                Deterministic findings remain valid above. Trigger AI reasoning or repair proposal in Agent Workspace or Repair Center.
              </p>
            </div>
          ) : (
            <div className="cm-finding-list">
              {aiItems.map((item) => (
                <div key={item.id} className="cm-step-card">
                  <div className="cm-step-card__top">
                    <strong>{item.mismatchTitle}</strong>
                    <div className="cm-actions">
                      <span className={`cm-tag ${item.aiAvailable ? "cm-tag--ok" : ""}`}>
                        {item.aiAvailable ? "AI Reasoning" : "Deterministic Only"}
                      </span>
                      {item.confidence && <span className="cm-tag cm-tag--accent">Confidence: {item.confidence}</span>}
                    </div>
                  </div>

                  {item.rootCause && (
                    <div className="cm-detail-block">
                      <div className="cm-meta-label">Root Cause</div>
                      <div className="cm-finding-card__desc">{item.rootCause}</div>
                    </div>
                  )}

                  {item.reasoningText && (
                    <div className="cm-detail-block">
                      <div className="cm-meta-label">AI Reasoning</div>
                      <div className="cm-finding-card__desc">{item.reasoningText}</div>
                    </div>
                  )}

                  {item.recommendedFix && (
                    <div className="cm-detail-block">
                      <div className="cm-meta-label">Proposed Repair</div>
                      <div className="cm-finding-card__desc">{item.recommendedFix}</div>
                    </div>
                  )}

                  {item.expectedOutcome && (
                    <div className="cm-detail-block">
                      <div className="cm-meta-label">Expected Outcome</div>
                      <div className="cm-finding-card__desc">{item.expectedOutcome}</div>
                    </div>
                  )}

                  {item.affectedFiles.length > 0 && (
                    <div className="cm-detail-block">
                      <div className="cm-meta-label">Affected Files</div>
                      <div className="cm-mono cm-hint">{item.affectedFiles.join(", ")}</div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
};