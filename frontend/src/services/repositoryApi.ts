import { apiRequest } from "./apiClient";

export interface RepositoryRecord {
  id: string;
  name: string;
  sourceType: "zip" | "github" | "sample";
  status: string;
  repoPath?: string;
  uploadId?: string;
  raw?: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  service?: string;
  message?: string;
}

export async function fetchHealth(): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/health", { method: "GET", timeoutMs: 8000 });
}

export async function loadShopflowSampleRepository(): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/repositories/sample/shopflow", {
    method: "POST",
    timeoutMs: 30000,
  });
}

export async function loadPulsePaySampleRepository(): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/repositories/sample/pulsepay", {
    method: "POST",
    timeoutMs: 30000,
  });
}

export async function uploadRepositoryZip(file: File): Promise<Record<string, unknown>> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<Record<string, unknown>>("/repositories/upload", {
    method: "POST",
    formData,
    timeoutMs: 60000,
  });
}

export async function extractUploadedRepository(uploadId: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(`/repositories/${encodeURIComponent(uploadId)}/extract`, {
    method: "POST",
    timeoutMs: 60000,
  });
}

export async function connectGitHubRepository(repositoryUrl: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>("/repositories/github", {
    method: "POST",
    body: { repository_url: repositoryUrl },
    timeoutMs: 60000,
  });
}
