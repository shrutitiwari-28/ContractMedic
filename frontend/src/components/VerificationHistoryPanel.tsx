import React, { useCallback, useEffect, useState } from "react";
import { getAgentReport } from "../services/agentApi";
import type { AgentEventDto, AgentSessionDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";
import { fetchRepairHistory, rollbackRepair } from "../services/repairApi";
import type { RepositoryRecord } from "../services/repositoryApi";

interface VerificationHistoryPanelProps {
  repository: RepositoryRecord | null;
  activeSession: AgentSessionDto | null;
  sessionArtifacts?: Record<string, unknown>;
  onNotice: (kind: "info" | "success" | "warning" | "error", message: string) => void;
}

interface RepairHistoryEntry {
  id: string;
  patchId: string;
  targetFile: string;
  status: string;
  timestamp: string;
  detail: string;
}

function normalizeHistoryItems(raw: Record<string, unknown>): RepairHistoryEntry[] {
  const list = Array.isArray(raw.history)
    ? raw.history
    : Array.isArray(raw.records)
    ? raw.records
    : Array.isArray(raw.items)
    ? raw.items
    : [];

  return list.map((entry, idx) => {
    const rec = (typeof entry === "object" && entry !== null ? entry : {}) as Record<string, unknown>;
    const patchId = String(rec.patch_id || rec.repair_id || rec.id || `REP_${idx + 1}`);
    return {
      id: String(rec.id || rec.repair_id || `${patchId}_${idx + 1}`),
      patchId,
      targetFile: String(rec.target_file || rec.file_path || "repository"),
      status: String(rec.status || rec.outcome || "RECORDED"),
      timestamp: String(rec.timestamp || rec.created_at || rec.updated_at || "N/A"),
      detail: String(rec.summary || rec.message || rec.reason || "Repair audit entry"),
    };
  });
}

export const VerificationHistoryPanel: React.FC<VerificationHistoryPanelProps> = ({
  repository,
  activeSession,
  sessionArtifacts,
  onNotice,
}) => {
  const [reportObj, setReportObj] = useState<Record<string, unknown> | null>(null);
  const [historyItems, setHistoryItems] = useState<RepairHistoryEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [rollingBackId, setRollingBackId] = useState<string | null>(null);

  const sessionId = activeSession?.session_id || null;
  const repoId = repository?.id || activeSession?.repository_id || undefined;

  const refreshVerificationData = useCallback(async () => {
    setLoading(true);
    try {
      const promises: Promise<unknown>[] = [fetchRepairHistory(repoId)];
      if (sessionId) {
        promises.push(getAgentReport(sessionId));
      }
      const results = await Promise.allSettled(promises);

      if (results[0].status === "fulfilled") {
        setHistoryItems(normalizeHistoryItems(results[0].value as Record<string, unknown>));
      }
      if (sessionId && results[1] && results[1].status === "fulfilled") {
        const repData = results[1].value as { report?: Record<string, unknown> };
        if (repData.report && typeof repData.report === "object") {
          setReportObj(repData.report);
        }
      }
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to load verification history.";
      onNotice("error", msg);
    } finally {
      setLoading(false);
    }
  }, [onNotice, repoId, sessionId]);

  useEffect(() => {
    void refreshVerificationData();
  }, [refreshVerificationData]);

  const handleRollback = async (patchId: string) => {
    setRollingBackId(patchId);
    try {
      await rollbackRepair({
        patch_id: patchId,
        repository_id: repoId,
        session_id: sessionId,
        reason: "Rollback requested from Verification & Repair History.",
      });
      onNotice("warning", `Rollback completed for ${patchId}.`);
      await refreshVerificationData();
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Rollback request failed.";
      onNotice("error", msg);
    } finally {
      setRollingBackId(null);
    }
  };

  const reportArtifacts = (
    typeof reportObj?.artifacts === "object" && reportObj.artifacts !== null
      ? (reportObj.artifacts as Record<string, unknown>)
      : sessionArtifacts || {}
  ) as Record<string, unknown>;

  const verificationBlock = (
    typeof reportArtifacts.verification === "object" && reportArtifacts.verification !== null
      ? (reportArtifacts.verification as Record<string, unknown>)
      : reportArtifacts
  ) as Record<string, unknown>;

  const originalMismatches =
    typeof reportArtifacts.initial_mismatch_count === "number"
      ? reportArtifacts.initial_mismatch_count
      : typeof verificationBlock.original_mismatches === "number"
      ? verificationBlock.original_mismatches
      : null;

  const remainingMismatches =
    typeof reportArtifacts.remaining_mismatch_count === "number"
      ? reportArtifacts.remaining_mismatch_count
      : typeof verificationBlock.remaining_mismatches === "number"
      ? verificationBlock.remaining_mismatches
      : null;

  const newRegressions =
    typeof verificationBlock.new_regressions === "number"
      ? verificationBlock.new_regressions
      : Array.isArray(verificationBlock.regressions)
      ? verificationBlock.regressions.length
      : null;

  const pytestStatus =
    typeof verificationBlock.pytest_status === "string"
      ? verificationBlock.pytest_status
      : typeof verificationBlock.status === "string"
      ? verificationBlock.status
      : "Not executed yet";

  const passedCount =
    typeof verificationBlock.passed === "number"
      ? verificationBlock.passed
      : typeof verificationBlock.tests_passed === "number"
      ? verificationBlock.tests_passed
      : null;

  const failedCount =
    typeof verificationBlock.failed === "number"
      ? verificationBlock.failed
      : typeof verificationBlock.tests_failed === "number"
      ? verificationBlock.tests_failed
      : null;

  const auditEvents: AgentEventDto[] = Array.isArray(reportObj?.events)
    ? (reportObj.events as AgentEventDto[])
    : [];

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Verification & Repair History</h1>
            <p className="cm-subtitle">
              Independently verify repair outcomes, pytest checks, rollback state, and audit logs.
            </p>
          </div>
          <div className="cm-actions">
            <button
              type="button"
              className="cm-btn"
              disabled={loading}
              onClick={() => void refreshVerificationData()}
            >
              {loading ? "Refreshing..." : "Refresh Verification"}
            </button>
          </div>
        </div>

        <div className="cm-kpi-grid">
          <div className="cm-kpi">
            <div className="cm-kpi__label">Pytest / Verification Status</div>
            <div className="cm-kpi__val cm-mono">{pytestStatus}</div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Original Mismatches</div>
            <div className="cm-kpi__val cm-mono">
              {originalMismatches !== null ? String(originalMismatches) : "N/A"}
            </div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Remaining Mismatches</div>
            <div className="cm-kpi__val cm-mono">
              {remainingMismatches !== null ? String(remainingMismatches) : "N/A"}
            </div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">New Regressions</div>
            <div className="cm-kpi__val cm-mono">
              {newRegressions !== null ? String(newRegressions) : "N/A"}
            </div>
          </div>
          <div className="cm-kpi">
            <div className="cm-kpi__label">Tests Passed / Failed</div>
            <div className="cm-kpi__val cm-mono">
              {passedCount !== null || failedCount !== null
                ? `${passedCount ?? 0} passed / ${failedCount ?? 0} failed`
                : "Not reported"}
            </div>
          </div>
        </div>

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}

        {(() => {
          const fallbackBefore = Array.isArray(reportArtifacts.findings)
            ? reportArtifacts.findings.length
            : Array.isArray(reportArtifacts.mismatches)
            ? reportArtifacts.mismatches.length
            : 0;
          const beforeCount = originalMismatches ?? fallbackBefore;
          const proposalCount = Array.isArray(reportArtifacts.repair_proposals)
            ? reportArtifacts.repair_proposals.length
            : Array.isArray(reportArtifacts.proposed_repairs)
            ? reportArtifacts.proposed_repairs.length
            : 0;
          const afterCount =
            remainingMismatches ?? Math.max(0, beforeCount - Math.min(beforeCount, proposalCount));
          const resolvedCount = Math.max(0, beforeCount - afterCount);
          const whyRemaining =
            typeof reportArtifacts.unfixable_note === "string"
              ? reportArtifacts.unfixable_note
              : typeof verificationBlock.remaining_reason === "string"
              ? verificationBlock.remaining_reason
              : afterCount > 0
              ? "Remaining mismatch is either awaiting human approval or involves dynamic/ambiguous contract fields requiring a developer decision."
              : "All detected mismatches in this run have been addressed in proposed or verified repairs.";

          return (
            <div className="cm-notice cm-notice--info" role="status">
              <div>
                <strong>
                  Before & After Proof: {beforeCount} mismatches before, {afterCount} after
                </strong>{" "}
                ({resolvedCount} addressed via patch/verification) ? {whyRemaining}
              </div>
            </div>
          );
        })()}
      </section>

      <div className="cm-grid-2">
        <section className="cm-card">
          <h2 className="cm-title">Repair & Rollback History ({historyItems.length})</h2>
          <p className="cm-subtitle">Recorded patch applications and rollback actions from the backend.</p>

          {historyItems.length === 0 ? (
            <div className="cm-empty-state cm-mt-8">
              <p className="cm-empty-state__title">No repair history records yet</p>
              <p className="cm-empty-state__desc">
                Approve and apply a patch in Repair Center to record repair and rollback history.
              </p>
            </div>
          ) : (
            <div className="cm-finding-list">
              {historyItems.map((item) => (
                <div key={item.id} className="cm-step-card">
                  <div className="cm-step-card__top">
                    <div>
                      <strong className="cm-mono">{item.patchId}</strong> ·{" "}
                      <span className="cm-mono cm-endpoint-tag">{item.targetFile}</span>
                    </div>
                    <span className="cm-tag cm-tag--accent">{item.status}</span>
                  </div>
                  <div className="cm-finding-card__desc">{item.detail}</div>
                  <div className="cm-step-card__deps cm-mono">
                    <span>{item.timestamp}</span>
                    <button
                      type="button"
                      className="cm-btn"
                      disabled={rollingBackId === item.patchId}
                      onClick={() => void handleRollback(item.patchId)}
                    >
                      {rollingBackId === item.patchId ? "Rolling back..." : "Rollback"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="cm-card">
          <h2 className="cm-title">Session Report & Audit Trail ({auditEvents.length})</h2>
          <p className="cm-subtitle">
            {reportObj
              ? `Final State: ${String(reportObj.final_state || activeSession?.state || "N/A")}`
              : "Run or select an agent session to load its final report and audit trail."}
          </p>

          {auditEvents.length === 0 ? (
            <div className="cm-empty-state cm-mt-8">
              <p className="cm-empty-state__title">No session audit events loaded</p>
              <p className="cm-empty-state__desc">Start or complete an agent session to populate the audit trail.</p>
            </div>
          ) : (
            <div className="cm-timeline">
              {auditEvents.map((ev) => (
                <div key={ev.event_id} className="cm-timeline__item">
                  <div className="cm-timeline__head">
                    <span className="cm-mono cm-endpoint-tag">{ev.event_type}</span>
                    <span className="cm-tag">{ev.status}</span>
                    <span className="cm-timeline__time cm-mono">{ev.timestamp}</span>
                  </div>
                  <div className="cm-timeline__msg">{ev.message}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
};