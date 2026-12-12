import { apiRequest, subscribeToSseStream } from "./apiClient";

export interface PlanStepDto {
  step_id: string;
  tool: string;
  description: string;
  depends_on: string[];
  inputs: Record<string, unknown>;
  requires_approval: boolean;
  timeout_seconds: number;
  status: string;
}

export interface AgentPlanDto {
  plan_id: string;
  session_id?: string | null;
  goal: string;
  steps: PlanStepDto[];
  created_at: string;
  metadata: Record<string, unknown>;
}

export interface AgentSessionDto {
  session_id: string;
  repository_id: string;
  user_request: string;
  state: string;
  created_at: string;
  updated_at: string;
  current_plan_step?: string | null;
  execution_summary: Record<string, unknown>;
  plan?: AgentPlanDto | null;
  pending_approval_step_id?: string | null;
}

export interface AgentEventDto {
  seq?: number;
  event_id: string;
  session_id: string;
  step_id?: string | null;
  event_type: string;
  status: string;
  message: string;
  output_ref?: string | null;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface StartAgentPayload {
  repository_id: string;
  repo_path?: string;
  goal: string;
  template_name?: string;
  max_steps?: number;
  use_mock_ai?: boolean;
  custom_plan?: Record<string, unknown>;
}

export interface ApproveAgentPayload {
  approval_id: string;
  patch_id: string;
  patch_proposal: Record<string, unknown>;
  approved_by: string;
  step_ids?: string[];
  ttl_seconds?: number;
  resume_after_approval?: boolean;
}

export function startAgentSession(payload: StartAgentPayload): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/api/agent/start", {
    method: "POST",
    body: payload,
    timeoutMs: 60000,
  });
}

export function getAgentSession(sessionId: string): Promise<{ session: AgentSessionDto }> {
  return apiRequest<{ session: AgentSessionDto }>(`/api/agent/${encodeURIComponent(sessionId)}`);
}

export function getAgentPlan(sessionId: string): Promise<{ session_id: string; plan: AgentPlanDto | null }> {
  return apiRequest<{ session_id: string; plan: AgentPlanDto | null }>(
    `/api/agent/${encodeURIComponent(sessionId)}/plan`,
  );
}

export function getAgentEvents(
  sessionId: string,
  afterSeq = 0,
): Promise<{ session_id: string; count: number; events: AgentEventDto[] }> {
  return apiRequest<{ session_id: string; count: number; events: AgentEventDto[] }>(
    `/api/agent/${encodeURIComponent(sessionId)}/events?after_seq=${encodeURIComponent(String(afterSeq))}`,
  );
}

export function approveAgentSession(
  sessionId: string,
  payload: ApproveAgentPayload,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(`/api/agent/${encodeURIComponent(sessionId)}/approve`, {
    method: "POST",
    body: payload,
  });
}

export function cancelAgentSession(sessionId: string, reason = "Cancelled by user."): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(`/api/agent/${encodeURIComponent(sessionId)}/cancel`, {
    method: "POST",
    body: { reason },
  });
}

export function resumeAgentSession(
  sessionId: string,
  payload: {
    approve_step_ids?: string[];
    approval_id?: string;
    patch_proposal?: Record<string, unknown>;
    actor?: string;
  } = {},
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(`/api/agent/${encodeURIComponent(sessionId)}/resume`, {
    method: "POST",
    body: payload,
  });
}

export function getAgentReport(sessionId: string): Promise<{ report: Record<string, unknown> }> {
  return apiRequest<{ report: Record<string, unknown> }>(`/api/agent/${encodeURIComponent(sessionId)}/report`);
}

export function subscribeAgentStream(
  sessionId: string,
  afterSeq: number,
  onEvent: (event: Record<string, unknown>, eventType: string) => void,
  onError?: (err: Error) => void,
  onOpen?: () => void,
): () => void {
  return subscribeToSseStream(
    `/api/agent/${encodeURIComponent(sessionId)}/stream?after_seq=${encodeURIComponent(String(afterSeq))}`,
    { onEvent, onError, onOpen },
  );
}