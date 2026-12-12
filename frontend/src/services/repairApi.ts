import { apiRequest } from "./apiClient";

export function proposeRepair(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/api/repairs/propose", {
    method: "POST",
    body: payload,
  });
}

export function approveAndApplyRepair(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/api/repairs/approve-and-apply", {
    method: "POST",
    body: payload,
  });
}

export function rollbackRepair(payload: Record<string, unknown>): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/api/repairs/rollback", {
    method: "POST",
    body: payload,
  });
}

export function fetchRepairHistory(repoId?: string): Promise<Record<string, unknown>> {
  const query = repoId ? `?repo_id=${encodeURIComponent(repoId)}` : "";
  return apiRequest<Record<string, unknown>>(`/api/repairs/history${query}`, {
    method: "GET",
  });
}