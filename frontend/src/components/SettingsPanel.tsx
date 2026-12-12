import React, { useState } from "react";
import { getApiBaseUrl } from "../services/apiClient";
import { fetchHealth } from "../services/repositoryApi";

interface SettingsPanelProps {
  backendHealthy: boolean | null;
  onRefreshHealth: (healthy: boolean) => void;
  onNotice: (kind: "info" | "success" | "warning" | "error", message: string) => void;
}

export const SettingsPanel: React.FC<SettingsPanelProps> = ({
  backendHealthy,
  onRefreshHealth,
  onNotice,
}) => {
  const [checking, setChecking] = useState(false);
  const apiBaseUrl = getApiBaseUrl();

  const handleCheckConnection = async () => {
    setChecking(true);
    try {
      const res = await fetchHealth();
      const ok = res.status === "healthy" || Boolean(res.status);
      onRefreshHealth(ok);
      onNotice("success", `Backend reachable at ${apiBaseUrl} (${res.status || "ok"}).`);
    } catch {
      onRefreshHealth(false);
      onNotice("error", `Unable to reach backend at ${apiBaseUrl}.`);
    } finally {
      setChecking(false);
    }
  };

  return (
    <div className="cm-stack">
      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h1 className="cm-title">Workspace Settings & Runtime Configuration</h1>
            <p className="cm-subtitle">
              Inspect backend endpoint configuration, safety defaults, and connection health.
            </p>
          </div>
          <div className="cm-actions">
            <button
              type="button"
              className="cm-btn cm-btn--primary"
              disabled={checking}
              onClick={() => void handleCheckConnection()}
            >
              {checking ? "Checking..." : "Test Backend Health"}
            </button>
          </div>
        </div>

        <div className="cm-detail-block">
          <div className="cm-detail-row">
            <span className="cm-meta-label">Backend Base URL (VITE_API_BASE_URL)</span>
            <span className="cm-mono">{apiBaseUrl}</span>
          </div>
          <div className="cm-detail-row">
            <span className="cm-meta-label">Health Status</span>
            <span className="cm-mono">
              {backendHealthy === true ? "HEALTHY" : backendHealthy === false ? "UNREACHABLE" : "CHECKING"}
            </span>
          </div>
          <div className="cm-detail-row">
            <span className="cm-meta-label">Patch Auto-Apply Policy</span>
            <span className="cm-mono">DISABLED (Explicit Human Approval + SHA-256 Binding Required)</span>
          </div>
          <div className="cm-detail-row">
            <span className="cm-meta-label">Agent Self-Approval</span>
            <span className="cm-mono">BLOCKED</span>
          </div>
        </div>
      </section>
    </div>
  );
};