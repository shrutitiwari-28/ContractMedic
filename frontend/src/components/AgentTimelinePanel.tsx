import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  getAgentEvents,
  getAgentSession,
  subscribeAgentStream,
} from "../services/agentApi";
import type { AgentEventDto, AgentSessionDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";

interface AgentTimelinePanelProps {
  sessionId: string | null;
  onSessionUpdated?: (session: AgentSessionDto) => void;
  onErrorNotice?: (message: string) => void;
}

type StreamMode = "idle" | "sse_connected" | "polling_fallback" | "error";

function normalizeEvent(raw: Record<string, unknown>, fallbackSessionId: string): AgentEventDto | null {
  const eventId = typeof raw.event_id === "string" && raw.event_id ? raw.event_id : null;
  const seq = typeof raw.seq === "number" ? raw.seq : undefined;
  if (!eventId && seq === undefined) return null;

  return {
    seq,
    event_id: eventId || `evt_seq_${String(seq)}`,
    session_id: typeof raw.session_id === "string" ? raw.session_id : fallbackSessionId,
    step_id: typeof raw.step_id === "string" ? raw.step_id : null,
    event_type: typeof raw.event_type === "string" ? raw.event_type : "EVENT",
    status: typeof raw.status === "string" ? raw.status : "INFO",
    message: typeof raw.message === "string" ? raw.message : "Agent event recorded.",
    output_ref: typeof raw.output_ref === "string" ? raw.output_ref : null,
    payload:
      typeof raw.payload === "object" && raw.payload !== null
        ? (raw.payload as Record<string, unknown>)
        : {},
    timestamp: typeof raw.timestamp === "string" ? raw.timestamp : new Date().toISOString(),
  };
}

export const AgentTimelinePanel: React.FC<AgentTimelinePanelProps> = ({
  sessionId,
  onSessionUpdated,
  onErrorNotice,
}) => {
  const [events, setEvents] = useState<AgentEventDto[]>([]);
  const [streamMode, setStreamMode] = useState<StreamMode>("idle");
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [reconnectToken, setReconnectToken] = useState(0);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const maxSeqRef = useRef<number>(0);

  const appendEvents = useCallback((incoming: AgentEventDto[]) => {
    if (incoming.length === 0) return;
    const fresh: AgentEventDto[] = [];
    for (const item of incoming) {
      if (seenIdsRef.current.has(item.event_id)) continue;
      seenIdsRef.current.add(item.event_id);
      if (typeof item.seq === "number" && item.seq > maxSeqRef.current) {
        maxSeqRef.current = item.seq;
      }
      fresh.push(item);
    }
    if (fresh.length > 0) {
      setEvents((prev) => [...prev, ...fresh]);
    }
  }, []);

  const pollEventsOnce = useCallback(
    async (sid: string) => {
      try {
        const res = await getAgentEvents(sid, maxSeqRef.current);
        appendEvents(res.events || []);
        try {
          const sessRes = await getAgentSession(sid);
          if (sessRes.session && onSessionUpdated) {
            onSessionUpdated(sessRes.session);
          }
        } catch {
          // Session refresh is best-effort during event polling
        }
      } catch (err) {
        const msg = err instanceof ApiClientError ? err.message : "Failed to poll agent events.";
        setStatusNote(msg);
      }
    },
    [appendEvents, onSessionUpdated],
  );

  useEffect(() => {
    seenIdsRef.current = new Set();
    maxSeqRef.current = 0;
    setEvents([]);
    setStatusNote(null);

    if (!sessionId) {
      setStreamMode("idle");
      return;
    }

    let cancelled = false;
    let pollTimer: number | null = null;

    const startPolling = (reasonLabel: string) => {
      if (cancelled) return;
      setStreamMode("polling_fallback");
      setStatusNote(reasonLabel);
      void pollEventsOnce(sessionId);
      if (pollTimer === null) {
        pollTimer = window.setInterval(() => {
          void pollEventsOnce(sessionId);
        }, 5000);
      }
    };

    // Hydrate existing persisted events immediately before/alongside SSE
    void pollEventsOnce(sessionId);

    const unsubscribe = subscribeAgentStream(
      sessionId,
      0,
      (rawEvt, eventName) => {
        if (cancelled) return;
        const enriched: Record<string, unknown> = {
          ...rawEvt,
          event_type: rawEvt.event_type || eventName,
        };
        const normalized = normalizeEvent(enriched, sessionId);
        if (normalized) {
          appendEvents([normalized]);
        }
      },
      () => {
        if (cancelled) return;
        startPolling("SSE stream unavailable or closed; polling /events fallback.");
      },
      () => {
        if (cancelled) return;
        setStreamMode("sse_connected");
        setStatusNote("Connected to live SSE event stream.");
      },
    );

    return () => {
      cancelled = true;
      unsubscribe();
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
      }
    };
  }, [sessionId, reconnectToken, appendEvents, pollEventsOnce]);

  if (!sessionId) {
    return (
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Agent Execution Timeline</h2>
            <p className="cm-subtitle">Live backend event stream with automatic event-polling fallback.</p>
          </div>
        </div>
        <div className="cm-empty-state">
          <p className="cm-empty-state__title">No active agent session</p>
          <p className="cm-empty-state__desc">Start an agent session in Agent Workspace to stream live execution events.</p>
        </div>
      </section>
    );
  }

  return (
    <section className="cm-card">
      <div className="cm-card__header">
        <div>
          <h2 className="cm-title">Agent Execution Timeline</h2>
          <p className="cm-subtitle">
            Session <span className="cm-mono">{sessionId}</span> · {events.length} events recorded
          </p>
        </div>
        <div className="cm-actions">
          <span
            className={`cm-tag ${
              streamMode === "sse_connected"
                ? "cm-tag--ok"
                : streamMode === "polling_fallback"
                ? "cm-tag--accent"
                : ""
            }`}
          >
            {streamMode === "sse_connected"
              ? "SSE Live"
              : streamMode === "polling_fallback"
              ? "Polling Fallback"
              : streamMode.toUpperCase()}
          </span>
          <button
            type="button"
            className="cm-btn"
            onClick={() => {
              setReconnectToken((t) => t + 1);
              onErrorNotice?.("");
            }}
          >
            Reconnect Stream
          </button>
        </div>
      </div>

      {statusNote && <div className="cm-hint">{statusNote}</div>}

      {events.length === 0 ? (
        <div className="cm-empty-state cm-mt-8">
          <p className="cm-empty-state__title">Waiting for backend events</p>
          <p className="cm-empty-state__desc">No events received yet for session {sessionId}.</p>
        </div>
      ) : (
        <div className="cm-timeline">
          {events.map((evt) => {
            const isFail =
              evt.status.toUpperCase().includes("FAIL") ||
              evt.status.toUpperCase().includes("CANCEL") ||
              evt.event_type.toUpperCase().includes("FAIL");
            const isSuccess =
              evt.status.toUpperCase().includes("SUCCEED") ||
              evt.status.toUpperCase().includes("COMPLETE") ||
              evt.status.toUpperCase().includes("APPROV");
            return (
              <div
                key={evt.event_id}
                className={`cm-timeline__item ${
                  isFail ? "cm-timeline__item--fail" : isSuccess ? "cm-timeline__item--ok" : ""
                }`}
              >
                <div className="cm-timeline__head">
                  <span className="cm-mono cm-endpoint-tag">{evt.event_type}</span>
                  {evt.step_id && <span className="cm-tag cm-mono">step: {evt.step_id}</span>}
                  <span className={`cm-tag ${isFail ? "cm-tag--err" : isSuccess ? "cm-tag--ok" : "cm-tag--accent"}`}>
                    {evt.status}
                  </span>
                  <span className="cm-timeline__time cm-mono">{evt.timestamp}</span>
                </div>
                <div className="cm-timeline__msg">{evt.message}</div>
                {evt.output_ref && (
                  <div className="cm-timeline__ref cm-mono">ref: {evt.output_ref}</div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};