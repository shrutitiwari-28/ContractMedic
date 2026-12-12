export interface ApiErrorPayload {
  status: number;
  message: string;
  detail?: unknown;
}

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly detail?: unknown;

  constructor(payload: ApiErrorPayload) {
    super(payload.message);
    this.name = "ApiClientError";
    this.status = payload.status;
    this.detail = payload.detail;
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
}

const DEFAULT_BASE_URL = "http://127.0.0.1:8000";

export function getApiBaseUrl(): string {
  const envUrl = import.meta.env.VITE_API_BASE_URL as string | undefined;
  if (envUrl && envUrl.trim().length > 0) {
    return envUrl.trim().replace(/\/+$/, "");
  }
  return DEFAULT_BASE_URL;
}

export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${getApiBaseUrl()}${normalizedPath}`;
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const {
    method = options.body !== undefined || options.formData !== undefined ? "POST" : "GET",
    body,
    formData,
    headers = {},
    timeoutMs = 20000,
    signal,
  } = options;

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const reqHeaders: Record<string, string> = { ...headers };
  let payload: BodyInit | undefined;

  if (formData) {
    payload = formData;
  } else if (body !== undefined) {
    reqHeaders["Content-Type"] = reqHeaders["Content-Type"] ?? "application/json";
    payload = JSON.stringify(body);
  }

  try {
    const response = await fetch(buildApiUrl(path), {
      method,
      headers: reqHeaders,
      body: payload,
      signal: controller.signal,
    });

    const contentType = response.headers.get("content-type") || "";
    const parsedBody = contentType.includes("application/json")
      ? await response.json().catch(() => null)
      : await response.text().catch(() => "");

    if (!response.ok) {
      const detailMessage =
        typeof parsedBody === "object" && parsedBody !== null && "detail" in parsedBody
          ? typeof (parsedBody as { detail?: unknown }).detail === "string"
            ? ((parsedBody as { detail: string }).detail)
            : JSON.stringify((parsedBody as { detail?: unknown }).detail)
          : typeof parsedBody === "string" && parsedBody.trim().length > 0
          ? parsedBody
          : `Request failed with status ${response.status}`;

      throw new ApiClientError({
        status: response.status,
        message: detailMessage,
        detail: parsedBody,
      });
    }

    return parsedBody as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiClientError({
        status: 408,
        message: `Request to ${path} timed out or was aborted.`,
      });
    }
    throw new ApiClientError({
      status: 0,
      message: err instanceof Error ? err.message : "Network error communicating with backend.",
    });
  } finally {
    window.clearTimeout(timer);
    if (signal) {
      signal.removeEventListener("abort", onExternalAbort);
    }
  }
}

export interface SseSubscriptionOptions {
  onEvent: (data: Record<string, unknown>, rawEventName: string) => void;
  onError?: (error: Error) => void;
  onOpen?: () => void;
}

export function subscribeToSseStream(
  pathWithQuery: string,
  options: SseSubscriptionOptions,
): () => void {
  const url = buildApiUrl(pathWithQuery);
  const eventSource = new EventSource(url);

  eventSource.onopen = () => {
    options.onOpen?.();
  };

  eventSource.onmessage = (evt: MessageEvent<string>) => {
    try {
      const parsed = JSON.parse(evt.data) as Record<string, unknown>;
      options.onEvent(parsed, evt.type || "message");
    } catch {
      options.onEvent({ message: evt.data }, evt.type || "message");
    }
  };

  eventSource.addEventListener("STEP_SUCCEEDED", (evt: Event) => {
    const msg = evt as MessageEvent<string>;
    try {
      options.onEvent(JSON.parse(msg.data) as Record<string, unknown>, "STEP_SUCCEEDED");
    } catch {
      options.onEvent({ message: msg.data }, "STEP_SUCCEEDED");
    }
  });

  eventSource.addEventListener("STEP_FAILED", (evt: Event) => {
    const msg = evt as MessageEvent<string>;
    try {
      options.onEvent(JSON.parse(msg.data) as Record<string, unknown>, "STEP_FAILED");
    } catch {
      options.onEvent({ message: msg.data }, "STEP_FAILED");
    }
  });

  eventSource.onerror = () => {
    options.onError?.(new Error("SSE stream disconnected or encountered a network error."));
  };

  return () => {
    eventSource.close();
  };
}