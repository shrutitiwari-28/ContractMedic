import React, { useCallback, useEffect, useState } from "react";
import {
  cancelAgentSession,
  getAgentPlan,
  getAgentSession,
  resumeAgentSession,
} from "../services/agentApi";
import type { AgentPlanDto, AgentSessionDto, PlanStepDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";

interface AgentPlanViewerProps {
  session: AgentSessionDto | null;
  sessionArtifacts?: Record<string, unknown>;
  onSessionSynced: (session: AgentSessionDto) => void;
  onNotice: (kind: "info" | "success" | "warning" | "error", message: string) => void;
}

function stepBadgeClass(status: string): string {
  const up = status.toUpperCase();
  if (up === "SUCCEEDED" || up === "COMPLETED") return "cm-tag--ok";
  if (up === "FAILED" || up === "CANCELLED" || up === "TIMED_OUT") return "cm-tag--err";
  if (up === "RUNNING" || up === "WAITING_FOR_APPROVAL" || up === "BLOCKED") return "cm-tag--accent";
  return "";
}

export const AgentPlanViewer: React.FC<AgentPlanViewerProps> = ({
  session,
  sessionArtifacts,
  onSessionSynced,
  onNotice,
}) => {
  const [plan, setPlan] = useState<AgentPlanDto | null>(session?.plan || null);
  const [loading, setLoading] = useState(false);
  const [acting, setActing] = useState(false);

  const sessionId = session?.session_id || null;

  useEffect(() => {
    if (session?.plan) {
      setPlan(session.plan);
    }
  }, [session]);

  const refreshPlanAndSession = useCallback(
    async (sid: string) => {
      setLoading(true);
      try {
        const [sessRes, planRes] = await Promise.all([
          getAgentSession(sid),
          getAgentPlan(sid),
        ]);
        const merged: AgentSessionDto = {
          ...sessRes.session,
          plan: planRes.plan ?? sessRes.session.plan ?? null,
        };
        setPlan(merged.plan ?? null);
        onSessionSynced(merged);
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Failed to load agent plan.";
        onNotice("error", msg);
      } finally {
        setLoading(false);
      }
    },
    [onNotice, onSessionSynced],
  );

  useEffect(() => {
    if (!sessionId) {
      setPlan(null);
      return;
    }
    void refreshPlanAndSession(sessionId);
  }, [sessionId, refreshPlanAndSession]);

  if (!sessionId || !session) {
    return (
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Agent Execution Plan</h2>
            <p className="cm-subtitle">Inspect task graph dependencies, step states, blocked steps, and failures.</p>
          </div>
        </div>
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">No session plan available</p>
          <p className="cm-empty-state__desc">Start an agent session to view its planned steps and execution status.</p>
        </div>
      </section>
    );
  }

  const steps: PlanStepDto[] = plan?.steps || [];
  const canCancel = !["COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"].includes(session.state.toUpperCase());
  const canResume = ["PAUSED", "PARTIALLY_COMPLETED", "FAILED", "READY"].includes(session.state.toUpperCase());

  const handleResume = async () => {
    setActing(true);
    try {
      const res = await resumeAgentSession(sessionId, { actor: "human_reviewer" });
      if (res.session) {
        onSessionSynced(res.session as unknown as AgentSessionDto);
      }
      await refreshPlanAndSession(sessionId);
      onNotice("info", `Requested resume for session ${sessionId}.`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Cannot resume session.";
      onNotice("error", msg);
    } finally {
      setActing(false);
    }
  };

  const handleCancel = async () => {
    setActing(true);
    try {
      const res = await cancelAgentSession(sessionId, "Cancelled from Execution Plan viewer.");
      if (res.session) {
        onSessionSynced(res.session as unknown as AgentSessionDto);
      }
      await refreshPlanAndSession(sessionId);
      onNotice("warning", `Session ${sessionId} cancelled.`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to cancel session.";
      onNotice("error", msg);
    } finally {
      setActing(false);
    }
  };

  const artifactKeys = sessionArtifacts ? Object.keys(sessionArtifacts) : [];

  return (
    <section className="cm-card">
      <div className="cm-card__header">
        <div>
          <h2 className="cm-title">Agent Execution Plan</h2>
          <p className="cm-subtitle">
            Goal: <strong>{plan?.goal || session.user_request}</strong>
          </p>
          <div className="cm-plan-meta cm-mono">
            Session: {session.session_id} · State: {session.state}
            {plan?.plan_id ? ` · Plan: ${plan.plan_id}` : ""}
            {session.pending_approval_step_id ? ` · Pending Approval: ${session.pending_approval_step_id}` : ""}
          </div>
        </div>

        <div className="cm-actions">
          <button
            type="button"
            className="cm-btn"
            disabled={loading || acting}
            onClick={() => void refreshPlanAndSession(sessionId)}
          >
            {loading ? "Refreshing..." : "Refresh Plan"}
          </button>
          {canResume && (
            <button
              type="button"
              className="cm-btn cm-btn--primary"
              disabled={loading || acting}
              onClick={() => void handleResume()}
            >
              Resume Session
            </button>
          )}
          {canCancel && (
            <button
              type="button"
              className="cm-btn"
              disabled={loading || acting}
              onClick={() => void handleCancel()}
            >
              Cancel Session
            </button>
          )}
        </div>
      </div>

      {steps.length === 0 ? (
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">No plan steps returned yet</p>
          <p className="cm-empty-state__desc">Click Refresh Plan to query GET /api/agent/{sessionId}/plan.</p>
        </div>
      ) : (
        <div className="cm-step-list">
          {steps.map((step, idx) => (
            <div key={step.step_id} className="cm-step-card">
              <div className="cm-step-card__top">
                <div className="cm-step-card__title">
                  <span className="cm-mono cm-endpoint-tag">#{idx + 1} · {step.step_id}</span>
                  <strong>{step.tool}</strong>
                  {step.requires_approval && (
                    <span className="cm-tag cm-tag--accent">Approval Gate</span>
                  )}
                </div>
                <span className={`cm-tag ${stepBadgeClass(step.status)}`}>{step.status}</span>
              </div>

              {step.description && <div className="cm-step-card__desc">{step.description}</div>}

              <div className="cm-step-card__deps cm-mono">
                <span>
                  Depends on:{" "}
                  {step.depends_on && step.depends_on.length > 0 ? step.depends_on.join(", ") : "none"}
                </span>
                <span>Timeout: {step.timeout_seconds}s</span>
              </div>
            </div>
          ))}
        </div>
      )}

      {artifactKeys.length > 0 && (
        <div className="cm-detail-block">
          <div className="cm-meta-label">Session Shared Summary Keys</div>
          <div className="cm-mono cm-hint">{artifactKeys.join(", ")}</div>
        </div>
      )}
    </section>
  );
};