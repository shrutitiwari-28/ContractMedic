import React, { useEffect, useMemo, useState } from "react";
import {
  approveAgentSession,
} from "../services/agentApi";
import type { AgentSessionDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";
import type { MismatchFinding } from "../services/contractApi";
import {
  approveAndApplyRepair,
  proposeRepair,
} from "../services/repairApi";
import type { RepositoryRecord } from "../services/repositoryApi";

interface RepairCenterPanelProps {
  repository: RepositoryRecord | null;
  activeSession: AgentSessionDto | null;
  sessionArtifacts?: Record<string, unknown>;
  selectedFinding?: MismatchFinding | null;
  onSessionSynced: (session: AgentSessionDto) => void;
  onNotice: (kind: "info" | "success" | "warning" | "error", message: string) => void;
}

interface PatchCandidate {
  patchId: string;
  targetFile: string;
  beforeCode: string;
  afterCode: string;
  summary: string;
  status: string;
  rawProposal: Record<string, unknown>;
}

async function computeSha256Hex(payload: Record<string, unknown>): Promise<string> {
  const canonical = JSON.stringify(payload, Object.keys(payload).sort());
  const encoded = new TextEncoder().encode(canonical);
  if (typeof crypto !== "undefined" && crypto.subtle) {
    const hashBuf = await crypto.subtle.digest("SHA-256", encoded);
    return Array.from(new Uint8Array(hashBuf))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }
  let h = 2166136261;
  for (let i = 0; i < canonical.length; i += 1) {
    h ^= canonical.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return `fnv1a_${(h >>> 0).toString(16)}`;
}

function buildUnifiedDiff(targetFile: string, beforeText: string, afterText: string): {
  lines: string[];
  added: number;
  removed: number;
} {
  const beforeLines = beforeText.split("\n");
  const afterLines = afterText.split("\n");
  const out: string[] = [`--- a/${targetFile}`, `+++ b/${targetFile}`];
  let added = 0;
  let removed = 0;

  for (const line of beforeLines) {
    if (!afterLines.includes(line)) {
      out.push(`- ${line}`);
      removed += 1;
    }
  }
  for (const line of afterLines) {
    if (!beforeLines.includes(line)) {
      out.push(`+ ${line}`);
      added += 1;
    }
  }
  if (out.length === 2) {
    out.push("  (No line delta provided in snippet)");
  }
  return { lines: out, added, removed };
}

function parsePatchCandidates(
  artifacts: Record<string, unknown> | undefined,
  extraCandidates: PatchCandidate[],
): PatchCandidate[] {
  const result: PatchCandidate[] = [...extraCandidates];
  const rawList = Array.isArray(artifacts?.repair_proposals)
    ? artifacts.repair_proposals
    : Array.isArray(artifacts?.proposed_repairs)
    ? artifacts.proposed_repairs
    : [];

  rawList.forEach((item, idx) => {
    if (typeof item !== "object" || item === null) return;
    const rec = item as Record<string, unknown>;
    const patchId = String(rec.patch_id || rec.id || `PATCH_${idx + 1}`);
    const targetFile = String(rec.target_file || rec.file_path || "unknown_file");
    const beforeCode = String(rec.original_snippet ?? rec.before ?? rec.original_code ?? "");
    const afterCode = String(rec.replacement_snippet ?? rec.after ?? rec.patched_code ?? "");
    const summary = String(rec.summary || rec.description || "Proposed contract repair patch");
    const status = String(rec.status || "PROPOSED");

    if (!result.some((existing) => existing.patchId === patchId)) {
      result.push({
        patchId,
        targetFile,
        beforeCode,
        afterCode,
        summary,
        status,
        rawProposal: rec,
      });
    }
  });

  return result;
}

export const RepairCenterPanel: React.FC<RepairCenterPanelProps> = ({
  repository,
  activeSession,
  sessionArtifacts,
  selectedFinding,
  onSessionSynced,
  onNotice,
}) => {
  const [extraPatches, setExtraPatches] = useState<PatchCandidate[]>([]);
  const [selectedPatchId, setSelectedPatchId] = useState<string | null>(null);
  const [reviewerName, setReviewerName] = useState("human_reviewer");
  const [explicitConfirm, setExplicitConfirm] = useState(false);
  const [patchHashPreview, setPatchHashPreview] = useState<string>("");
  const [busyAction, setBusyAction] = useState(false);
  const [decisionLog, setDecisionLog] = useState<string[]>([]);

  const patches = useMemo(
    () => parsePatchCandidates(sessionArtifacts, extraPatches),
    [sessionArtifacts, extraPatches],
  );

  const activePatch =
    patches.find((p) => p.patchId === selectedPatchId) ||
    patches[0] ||
    null;

  useEffect(() => {
    setExplicitConfirm(false);
    if (!activePatch) {
      setPatchHashPreview("");
      return;
    }
    let cancelled = false;
    computeSha256Hex(activePatch.rawProposal).then((hex) => {
      if (!cancelled) setPatchHashPreview(hex);
    });
    return () => {
      cancelled = true;
    };
  }, [activePatch]);

  const handleProposeFromContext = async () => {
    setBusyAction(true);
    try {
      const findingPayload = selectedFinding?.raw || selectedFinding || { id: "default-mismatch", field: "contract_field", issue_type: "type_mismatch", repository_id: repository?.id || activeSession?.repository_id || "repo_default", summary: "Auto-selected mismatch from active workspace" };
      const resolvedRepoPath = repository?.repoPath || (activeSession as Record<string, unknown> | null)?.repo_path;
      const payload: Record<string, unknown> = {
        repository_id: repository?.id || activeSession?.repository_id || "repo_default",
        ...(resolvedRepoPath ? { repo_path: resolvedRepoPath } : {}),
        finding: findingPayload,
      };
      const res = await proposeRepair(payload);
      const proposalObj = (
        typeof res.patch_proposal === "object" && res.patch_proposal !== null
          ? res.patch_proposal
          : typeof res.proposal === "object" && res.proposal !== null
          ? res.proposal
          : res
      ) as Record<string, unknown>;

      const patchId = String(proposalObj.patch_id || proposalObj.id || `PATCH_${Date.now()}`);
      const candidate: PatchCandidate = {
        patchId,
        targetFile: String(proposalObj.target_file || proposalObj.file_path || selectedFinding?.filePath || "target_file"),
        beforeCode: String(proposalObj.original_snippet ?? proposalObj.before ?? ""),
        afterCode: String(proposalObj.replacement_snippet ?? proposalObj.after ?? ""),
        summary: String(proposalObj.summary || selectedFinding?.title || "Proposed repair"),
        status: String(proposalObj.status || "PROPOSED"),
        rawProposal: proposalObj,
      };

      setExtraPatches((prev) => [candidate, ...prev]);
      setSelectedPatchId(candidate.patchId);
      setDecisionLog((prev) => [`Proposed patch ${candidate.patchId} (${candidate.targetFile}).`, ...prev]);
      onNotice("info", `Proposed patch ${candidate.patchId} for review.`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to propose repair patch.";
      onNotice("error", msg);
    } finally {
      setBusyAction(false);
    }
  };

  const handleRejectPatch = () => {
    if (!activePatch) return;
    const actor = reviewerName.trim() || "human_reviewer";
    setDecisionLog((prev) => [
      `Rejected patch ${activePatch.patchId} by ${actor} (hash: ${patchHashPreview.slice(0, 12)}...).`,
      ...prev,
    ]);
    setExtraPatches((prev) =>
      prev.map((p) => (p.patchId === activePatch.patchId ? { ...p, status: "REJECTED" } : p)),
    );
    setExplicitConfirm(false);
    onNotice("warning", `Patch ${activePatch.patchId} marked REJECTED by ${actor}.`);
  };

  const handleApproveAndApply = async () => {
    if (!activePatch) return;
    const actor = reviewerName.trim();
    if (!actor || ["agent", "agent_orchestrator", "ai_agent", "autonomous_agent"].includes(actor.toLowerCase())) {
      onNotice("error", "Enter a valid human reviewer name; AI/agent actors cannot approve patches.");
      return;
    }
    if (!explicitConfirm) {
      onNotice("warning", "Check the explicit approval confirmation box before applying a patch.");
      return;
    }

    setBusyAction(true);
    try {
      const currentHash = await computeSha256Hex(activePatch.rawProposal);
      const approvalId = `APR_${Date.now()}`;

      await approveAndApplyRepair({
        patch_id: activePatch.patchId,
        patch_proposal: activePatch.rawProposal,
        patch_hash: currentHash,
        approval_id: approvalId,
        approved_by: actor,
        repository_id: repository?.id || activeSession?.repository_id,
      });

      let updatedSession: AgentSessionDto | null = null;
      if (activeSession && activeSession.state === "WAITING_FOR_APPROVAL") {
        const agentApproveRes = await approveAgentSession(activeSession.session_id, {
          approval_id: approvalId,
          patch_id: activePatch.patchId,
          patch_proposal: activePatch.rawProposal,
          approved_by: actor,
          step_ids: activeSession.pending_approval_step_id ? [activeSession.pending_approval_step_id] : [],
          resume_after_approval: true,
        });
        const resumedBlock = (
          typeof agentApproveRes.resumed === "object" && agentApproveRes.resumed !== null
            ? agentApproveRes.resumed
            : agentApproveRes
        ) as Record<string, unknown>;
        if (typeof resumedBlock.session === "object" && resumedBlock.session !== null) {
          updatedSession = resumedBlock.session as unknown as AgentSessionDto;
          onSessionSynced(updatedSession);
        }
      }

      setExtraPatches((prev) =>
        prev.map((p) => (p.patchId === activePatch.patchId ? { ...p, status: "APPLIED" } : p)),
      );
      setDecisionLog((prev) => [
        `Approved (${approvalId}) & applied patch ${activePatch.patchId} by ${actor} [sha256:${currentHash.slice(0, 12)}].`,
        ...prev,
      ]);
      setExplicitConfirm(false);
      onNotice("success", `Confirmed and applied patch ${activePatch.patchId} (${approvalId}).`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Patch approval or application failed.";
      onNotice("error", msg);
    } finally {
      setBusyAction(false);
    }
  };

  const diffPreview = activePatch
    ? buildUnifiedDiff(activePatch.targetFile, activePatch.beforeCode, activePatch.afterCode)
    : null;

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Repair Center — Patch Review & Explicit Approval</h1>
            <p className="cm-subtitle">
              Patches are never auto-applied. Review diffs and confirm hash-bound human approval.
            </p>
          </div>
          <div className="cm-actions">
            <button
              type="button"
              className="cm-btn cm-btn--primary"
              disabled={busyAction}
              onClick={() => void handleProposeFromContext()}
            >
              {busyAction ? "Working..." : "Propose Repair Patch"}
            </button>
          </div>
        </div>

        {patches.length === 0 ? (
          <div className="cm-empty-state">
            <p className="cm-empty-state__title">No proposed patches available yet</p>
            <p className="cm-empty-state__desc">
              Click Propose Repair Patch or run an agent session that generates a patch proposal.
            </p>
          </div>
        ) : (
          <div className="cm-grid-2">
            <div className="cm-finding-list">
              {patches.map((p) => (
                <button
                  key={p.patchId}
                  type="button"
                  className={`cm-finding-card ${activePatch?.patchId === p.patchId ? "cm-finding-card--active" : ""}`}
                  onClick={() => setSelectedPatchId(p.patchId)}
                >
                  <div className="cm-finding-card__top">
                    <span className="cm-mono cm-endpoint-tag">{p.patchId}</span>
                    <span className="cm-tag cm-tag--accent">{p.status}</span>
                  </div>
                  <div className="cm-finding-card__title cm-mono">{p.targetFile}</div>
                  <div className="cm-finding-card__desc">{p.summary}</div>
                </button>
              ))}
            </div>

            {activePatch && diffPreview && (
              <div className="cm-step-card">
                <div className="cm-step-card__top">
                  <div>
                    <strong className="cm-mono">{activePatch.patchId}</strong> ·{" "}
                    <span className="cm-mono cm-endpoint-tag">{activePatch.targetFile}</span>
                  </div>
                  <span className="cm-tag cm-tag--accent">{activePatch.status}</span>
                </div>

                <div className="cm-hint cm-mt-8">{activePatch.summary}</div>
                <div className="cm-mono cm-hint">
                  Patch SHA-256: {patchHashPreview || "computing..."} | +{diffPreview.added} / -{diffPreview.removed} lines
                </div>

                <div className="cm-evidence-box">
                  <div className="cm-meta-label">Before</div>
                  <pre className="cm-pre cm-mono">{activePatch.beforeCode || "(empty snippet)"}</pre>
                </div>

                <div className="cm-evidence-box">
                  <div className="cm-meta-label">After</div>
                  <pre className="cm-pre cm-mono">{activePatch.afterCode || "(empty snippet)"}</pre>
                </div>

                <div className="cm-evidence-box">
                  <div className="cm-meta-label">Unified Diff</div>
                  <pre className="cm-pre cm-mono">{diffPreview.lines.join("\n")}</pre>
                </div>

                <div className="cm-detail-block">
                  <label className="cm-field">
                    <span className="cm-field__label">Human Reviewer Identity</span>
                    <input
                      type="text"
                      value={reviewerName}
                      onChange={(e) => setReviewerName(e.target.value)}
                      disabled={busyAction}
                    />
                  </label>

                  <label className="cm-checkbox-row">
                    <input
                      type="checkbox"
                      checked={explicitConfirm}
                      onChange={(e) => setExplicitConfirm(e.target.checked)}
                      disabled={busyAction}
                    />
                    <span>
                      I have reviewed this patch diff and explicitly authorize applying this exact patch hash.
                    </span>
                  </label>

                  <div className="cm-actions cm-actions--start cm-mt-8">
                    <button
                      type="button"
                      className="cm-btn cm-btn--primary"
                      disabled={busyAction || !explicitConfirm}
                      onClick={() => void handleApproveAndApply()}
                    >
                      Approve & Apply Patch
                    </button>
                    <button
                      type="button"
                      className="cm-btn"
                      disabled={busyAction}
                      onClick={handleRejectPatch}
                    >
                      Reject Patch
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {decisionLog.length > 0 && (
        <section className="cm-card">
          <h2 className="cm-title">Approval & Application Log</h2>
          <ul className="cm-code-list cm-mono">
            {decisionLog.map((entry, idx) => (
              <li key={`${idx}_${entry.slice(0, 20)}`}>{entry}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};