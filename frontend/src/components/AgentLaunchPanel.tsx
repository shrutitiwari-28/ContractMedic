import React, { useEffect, useState } from "react";
import { startAgentSession } from "../services/agentApi";
import type { AgentPlanDto, AgentSessionDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";
import type { RepositoryRecord } from "../services/repositoryApi";

interface AgentLaunchPanelProps {
  repositories: RepositoryRecord[];
  activeRepository: RepositoryRecord | null;
  onSelectRepository: (repo: RepositoryRecord) => void;
  activeSession: AgentSessionDto | null;
  onSessionStarted: (payload: {
    session: AgentSessionDto;
    plan: AgentPlanDto | null;
    artifacts: Record<string, unknown>;
    stoppedReason?: string | null;
  }) => void;
  onErrorNotice: (message: string) => void;
}

const PROMPT_PRESETS = [
  "Find all frontend/backend API mismatches.",
  "Investigate why the product API is failing.",
  "Propose fixes for all critical contract mismatches.",
  "Verify whether the proposed repairs resolve the mismatches.",
];

export const AgentLaunchPanel: React.FC<AgentLaunchPanelProps> = ({
  repositories,
  activeRepository,
  onSelectRepository,
  activeSession,
  onSessionStarted,
  onErrorNotice,
}) => {
  const [repoIdInput, setRepoIdInput] = useState(activeRepository?.id || "");
  const [repoPathInput, setRepoPathInput] = useState(activeRepository?.repoPath || "");
  const [goalText, setGoalText] = useState("Find all frontend/backend API mismatches.");
  const [templateName, setTemplateName] = useState("");
  const [maxSteps, setMaxSteps] = useState(12);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [initialPlan, setInitialPlan] = useState<AgentPlanDto | null>(activeSession?.plan || null);
  const [stoppedReason, setStoppedReason] = useState<string | null>(null);

  useEffect(() => {
    if (activeRepository) {
      setRepoIdInput(activeRepository.id);
      if (activeRepository.repoPath) {
        setRepoPathInput(activeRepository.repoPath);
      }
    }
  }, [activeRepository]);

  useEffect(() => {
    if (activeSession?.plan) {
      setInitialPlan(activeSession.plan);
    }
  }, [activeSession]);

  const handleStartSession = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStoppedReason(null);

    const effectiveRepoId = repoIdInput.trim() || activeRepository?.id || "";
    const trimmedGoal = goalText.trim();

    if (!effectiveRepoId) {
      setErrorMsg("Select or enter a repository ID before starting an agent session.");
      return;
    }
    if (!trimmedGoal) {
      setErrorMsg("Enter a task goal for the agent.");
      return;
    }

    setSubmitting(true);
    try {
      const response = await startAgentSession({
        repository_id: effectiveRepoId,
        repo_path: repoPathInput.trim() || undefined,
        goal: trimmedGoal,
        template_name: templateName.trim() || undefined,
        max_steps: maxSteps,
      });

      const sessionObj = (response.session || {}) as unknown as AgentSessionDto;
      const planObj = (response.plan || sessionObj.plan || null) as AgentPlanDto | null;
      const reportObj = (typeof response.report === "object" && response.report !== null
        ? response.report
        : {}) as Record<string, unknown>;
      const reportArtifacts = (typeof reportObj.artifacts === "object" && reportObj.artifacts !== null
        ? reportObj.artifacts
        : sessionObj.execution_summary || {}) as Record<string, unknown>;
      const reason = typeof response.stopped_reason === "string" ? response.stopped_reason : null;

      setInitialPlan(planObj);
      setStoppedReason(reason);
      onSessionStarted({
        session: sessionObj,
        plan: planObj,
        artifacts: reportArtifacts,
        stoppedReason: reason,
      });
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to start agent session.";
      setErrorMsg(msg);
      onErrorNotice(msg);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Agent Workspace — Launch Session</h1>
            <p className="cm-subtitle">
              Instruct ContractMedic in plain English to inspect contracts, plan steps, and propose repairs.
            </p>
          </div>
          {activeSession && (
            <span className="cm-tag cm-tag--accent cm-mono">
              {activeSession.session_id} · {activeSession.state}
            </span>
          )}
        </div>

        <form onSubmit={handleStartSession} className="cm-form">
          <div className="cm-grid-2">
            <label className="cm-field">
              <span className="cm-field__label">Repository Selector</span>
              <select
                className="cm-select"
                value={activeRepository?.id || ""}
                onChange={(e) => {
                  const found = repositories.find((r) => r.id === e.target.value);
                  if (found) {
                    onSelectRepository(found);
                    setRepoIdInput(found.id);
                    setRepoPathInput(found.repoPath || "");
                  }
                }}
              >
                <option value="">-- Choose connected repository --</option>
                {repositories.map((r) => (
                  <option key={`${r.sourceType}:${r.id}`} value={r.id}>
                    {r.name} ({r.sourceType})
                  </option>
                ))}
              </select>
            </label>

            <label className="cm-field">
              <span className="cm-field__label">Repository ID</span>
              <input
                type="text"
                placeholder="e.g. repo_shopflow"
                value={repoIdInput}
                onChange={(e) => setRepoIdInput(e.target.value)}
                disabled={submitting}
              />
            </label>
          </div>

          <div className="cm-grid-2">
            <label className="cm-field">
              <span className="cm-field__label">Local Repository Path (Optional)</span>
              <input
                type="text"
                placeholder="C:\\path\\to\\repo"
                value={repoPathInput}
                onChange={(e) => setRepoPathInput(e.target.value)}
                disabled={submitting}
              />
            </label>

            <label className="cm-field">
              <span className="cm-field__label">Max Steps</span>
              <input
                type="number"
                min={1}
                max={25}
                value={maxSteps}
                onChange={(e) => setMaxSteps(Math.max(1, Math.min(25, Number(e.target.value) || 12)))}
                disabled={submitting}
              />
            </label>
          </div>

          <div className="cm-field">
            <span className="cm-field__label">Quick Task Presets</span>
            <div className="cm-filter-pills">
              {PROMPT_PRESETS.map((preset) => (
                <button
                  key={preset}
                  type="button"
                  className={`cm-chip ${goalText === preset ? "cm-chip--active" : ""}`}
                  onClick={() => setGoalText(preset)}
                >
                  {preset}
                </button>
              ))}
            </div>
          </div>

          <label className="cm-field">
            <span className="cm-field__label">Agent Goal / Instructions</span>
            <textarea
              className="cm-textarea"
              rows={3}
              value={goalText}
              onChange={(e) => setGoalText(e.target.value)}
              disabled={submitting}
            />
          </label>

          <label className="cm-field">
            <span className="cm-field__label">Workflow Template Override (Optional)</span>
            <input
              type="text"
              placeholder="Leave blank for automatic goal routing"
              value={templateName}
              onChange={(e) => setTemplateName(e.target.value)}
              disabled={submitting}
            />
          </label>

          {errorMsg && <div className="cm-status-line cm-status-line--err">{errorMsg}</div>}
          {stoppedReason && <div className="cm-status-line cm-status-line--ok">Engine note: {stoppedReason}</div>}

          <div className="cm-actions cm-actions--start">
            <button type="submit" className="cm-btn cm-btn--primary" disabled={submitting}>
              {submitting ? "Starting Agent Session..." : "Start Agent Session"}
            </button>
          </div>
        </form>
      </section>

      {initialPlan && (
        <section className="cm-card">
          <div className="cm-card__header">
            <div>
              <h2 className="cm-title">Initial Execution Plan Preview</h2>
              <p className="cm-subtitle">
                Plan ID: <span className="cm-mono">{initialPlan.plan_id}</span> · {initialPlan.steps.length} steps
              </p>
            </div>
          </div>
          <div className="cm-plan-preview-list">
            {initialPlan.steps.map((step, idx) => (
              <div key={step.step_id} className="cm-plan-row">
                <div>
                  <span className="cm-mono cm-endpoint-tag">
                    {idx + 1}. {step.step_id}
                  </span>{" "}
                  <strong>{step.tool}</strong>
                  <div className="cm-hint">{step.description || "Orchestration task"}</div>
                </div>
                <span className="cm-tag">{step.status}</span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};