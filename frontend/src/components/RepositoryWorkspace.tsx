import React, { useState } from "react";
import {
  connectGitHubRepository,
  extractUploadedRepository,
  loadPulsePaySampleRepository,
  loadShopflowSampleRepository,
  uploadRepositoryZip,
} from "../services/repositoryApi";
import type { RepositoryRecord } from "../services/repositoryApi";
import { startAgentSession } from "../services/agentApi";
import type { AgentPlanDto, AgentSessionDto } from "../services/agentApi";
import { ApiClientError } from "../services/apiClient";

interface RepositoryWorkspaceProps {
  repositories: RepositoryRecord[];
  activeRepository: RepositoryRecord | null;
  onSelectRepository: (repo: RepositoryRecord) => void;
  onRepositoryRegistered: (repo: RepositoryRecord, noticeMessage: string) => void;
  onDemoCompleted?: (payload: {
    session: AgentSessionDto;
    plan: AgentPlanDto | null;
    artifacts: Record<string, unknown>;
    stoppedReason?: string | null;
  }) => void;
  onErrorNotice: (message: string) => void;
}

function extractStringField(obj: Record<string, unknown>, keys: string[]): string | undefined {
  for (const k of keys) {
    const val = obj[k];
    if (typeof val === "string" && val.trim().length > 0) {
      return val.trim();
    }
  }
  return undefined;
}

export const RepositoryWorkspace: React.FC<RepositoryWorkspaceProps> = ({
  repositories,
  activeRepository,
  onSelectRepository,
  onRepositoryRegistered,
  onDemoCompleted,
  onErrorNotice,
}) => {
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [githubUrl, setGithubUrl] = useState("");
  const [uploading, setUploading] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [loadingSample, setLoadingSample] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  const busy = uploading || connecting || loadingSample;

  const handleRunFullDemo = async () => {
    setLocalError(null);
    setStatusMessage(null);
    setLoadingSample(true);
    try {
      setStatusMessage("Step 1/2: Provisioning ShopFlow sample repository...");
      const res = await loadShopflowSampleRepository();
      const repoId =
        extractStringField(res, ["repository_id", "repo_id", "upload_id", "id"]) ||
        `shopflow_${Date.now()}`;
      const repoName = extractStringField(res, ["name", "repository_name"]) || "shopflow-demo";
      const repoPath = extractStringField(res, ["extraction_path", "repo_path", "path"]);

      const record: RepositoryRecord = {
        id: repoId,
        name: repoName,
        sourceType: "sample",
        status: extractStringField(res, ["status"]) || "extracted",
        repoPath,
        uploadId: repoId,
        raw: res,
      };
      onRepositoryRegistered(record, `Loaded ShopFlow sample repository '${repoName}' (${repoId}).`);

      setStatusMessage("Step 2/2: Running agent through patch proposal (stopping at human approval)...");
      const agentRes = await startAgentSession({
        repository_id: repoId,
        repo_path: repoPath,
        goal: "Propose fixes for all critical contract mismatches.",
        max_steps: 12,
      });

      const sessionObj = (agentRes.session || {}) as unknown as AgentSessionDto;
      const planObj = (agentRes.plan || sessionObj.plan || null) as AgentPlanDto | null;
      const reportObj = (typeof agentRes.report === "object" && agentRes.report !== null
        ? agentRes.report
        : {}) as Record<string, unknown>;
      const reportArtifacts = (typeof reportObj.artifacts === "object" && reportObj.artifacts !== null
        ? reportObj.artifacts
        : sessionObj.execution_summary || {}) as Record<string, unknown>;
      const reason = typeof agentRes.stopped_reason === "string" ? agentRes.stopped_reason : null;

      setStatusMessage("Demo ready: patch proposals generated and paused at human approval gate.");
      if (onDemoCompleted) {
        onDemoCompleted({
          session: sessionObj,
          plan: planObj,
          artifacts: reportArtifacts,
          stoppedReason: reason,
        });
      }
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Failed to run guided ShopFlow demo.";
      setLocalError(msg);
      onErrorNotice(msg);
    } finally {
      setLoadingSample(false);
    }
  };

  const handleLoadPulsePay = async () => {
    setLocalError(null);
    setStatusMessage(null);
    setLoadingSample(true);
    try {
      setStatusMessage("Provisioning PulsePay sample repository...");
      const res = await loadPulsePaySampleRepository();
      const repoId =
        extractStringField(res, ["repository_id", "repo_id", "upload_id", "id"]) ||
        `pulsepay_${Date.now()}`;
      const repoName = extractStringField(res, ["name", "repository_name"]) || "pulsepay-demo";
      const repoPath = extractStringField(res, ["extraction_path", "repo_path", "path"]);
      const record: RepositoryRecord = {
        id: repoId,
        name: repoName,
        sourceType: "sample",
        status: extractStringField(res, ["status"]) || "extracted",
        repoPath,
        uploadId: repoId,
        raw: res,
      };
      const unfixableNote = extractStringField(res, ["unfixable_note"]);
      setStatusMessage(
        unfixableNote
          ? `Loaded sample repository '${repoName}'. Note: ${unfixableNote}`
          : `Loaded sample repository '${repoName}'.`,
      );
      onRepositoryRegistered(record, `Loaded PulsePay sample repository '${repoName}' (${repoId}).`);
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Failed to load PulsePay sample repository.";
      setLocalError(msg);
      onErrorNotice(msg);
    } finally {
      setLoadingSample(false);
    }
  };

  const handleLoadSample = async () => {
    setLocalError(null);
    setStatusMessage(null);
    setLoadingSample(true);
    try {
      setStatusMessage("Provisioning ShopFlow sample repository...");
      const res = await loadShopflowSampleRepository();
      const repoId =
        extractStringField(res, ["repository_id", "repo_id", "upload_id", "id"]) ||
        `shopflow_${Date.now()}`;
      const repoName = extractStringField(res, ["name", "repository_name"]) || "shopflow-demo";
      const repoPath = extractStringField(res, ["extraction_path", "repo_path", "path"]);

      const record: RepositoryRecord = {
        id: repoId,
        name: repoName,
        sourceType: "sample",
        status: extractStringField(res, ["status"]) || "extracted",
        repoPath,
        uploadId: repoId,
        raw: res,
      };

      setStatusMessage(`Loaded sample repository '${repoName}'.`);
      onRepositoryRegistered(record, `Loaded ShopFlow sample repository '${repoName}' (${repoId}).`);
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Failed to load ShopFlow sample repository.";
      setLocalError(msg);
      onErrorNotice(msg);
    } finally {
      setLoadingSample(false);
    }
  };

  const handleZipSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    setStatusMessage(null);

    if (!selectedFile) {
      setLocalError("Please choose a .zip archive before uploading.");
      return;
    }

    setUploading(true);
    try {
      setStatusMessage("Uploading ZIP archive to backend...");
      const uploadRes = await uploadRepositoryZip(selectedFile);
      const uploadId = extractStringField(uploadRes, ["upload_id", "id", "repository_id"]);

      let finalRes = uploadRes;
      if (uploadId) {
        setStatusMessage(`Extracting archive (${uploadId})...`);
        finalRes = await extractUploadedRepository(uploadId);
      }

      const repoId =
        extractStringField(finalRes, ["repository_id", "repo_id", "upload_id", "id"]) ||
        uploadId ||
        `repo_${Date.now()}`;
      const repoName =
        extractStringField(finalRes, ["name", "repository_name"]) ||
        selectedFile.name.replace(/\.zip$/i, "");
      const repoPath = extractStringField(finalRes, ["repo_path", "extracted_path", "path"]);

      const record: RepositoryRecord = {
        id: repoId,
        name: repoName,
        sourceType: "zip",
        status: extractStringField(finalRes, ["status"]) || "extracted",
        repoPath,
        uploadId,
        raw: finalRes,
      };

      setStatusMessage(`Repository '${repoName}' uploaded and extracted.`);
      setSelectedFile(null);
      onRepositoryRegistered(record, `Loaded ZIP repository '${repoName}' (${repoId}).`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to upload or extract ZIP repository.";
      setLocalError(msg);
      onErrorNotice(msg);
    } finally {
      setUploading(false);
    }
  };

  const handleGitHubSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    setStatusMessage(null);

    const trimmed = githubUrl.trim();
    if (!trimmed) {
      setLocalError("Enter a valid GitHub repository URL.");
      return;
    }

    setConnecting(true);
    try {
      setStatusMessage("Connecting GitHub repository...");
      const res = await connectGitHubRepository(trimmed);
      const inferredName =
        extractStringField(res, ["name", "repository_name"]) ||
        trimmed.split("/").filter(Boolean).pop()?.replace(/\.git$/i, "") ||
        "github-repo";
      const repoId = extractStringField(res, ["repository_id", "repo_id", "id"]) || inferredName;
      const repoPath = extractStringField(res, ["repo_path", "local_path", "path"]);

      const record: RepositoryRecord = {
        id: repoId,
        name: inferredName,
        sourceType: "github",
        status: extractStringField(res, ["status"]) || "connected",
        repoPath,
        raw: res,
      };

      setStatusMessage(`Connected GitHub repository '${inferredName}'.`);
      setGithubUrl("");
      onRepositoryRegistered(record, `Connected GitHub repository '${inferredName}' (${repoId}).`);
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to connect GitHub repository.";
      setLocalError(msg);
      onErrorNotice(msg);
    } finally {
      setConnecting(false);
    }
  };

  return (
    <div className="cm-grid-2">
      <section className="cm-card cm-span-2">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Quick Demo: ShopFlow Sample Repository</h2>
            <p className="cm-subtitle">
              Load a ready-to-inspect full-stack sample repo with API contract mismatches in one click.
            </p>
          </div>
          <div className="cm-actions">
            <button
              type="button"
              className="cm-btn cm-btn--primary"
              onClick={handleRunFullDemo}
              disabled={busy}
            >
              {loadingSample ? "Running Demo..." : "Run Full Demo"}
            </button>
            <button
              type="button"
              className="cm-btn cm-btn--secondary"
              onClick={handleLoadSample}
              disabled={busy}
            >
              Load ShopFlow Sample
            </button>
            <button
              type="button"
              className="cm-btn cm-btn--secondary"
              onClick={handleLoadPulsePay}
              disabled={busy}
            >
              Load PulsePay Sample
            </button>
          </div>
        </div>
      </section>

      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Upload ZIP Archive</h2>
            <p className="cm-subtitle">Upload and extract a full-stack repository archive without Docker.</p>
          </div>
        </div>

        <form onSubmit={handleZipSubmit} className="cm-form">
          <label className="cm-field">
            <span className="cm-field__label">Repository ZIP File</span>
            <input
              type="file"
              accept=".zip"
              onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
              disabled={busy}
            />
          </label>
          {selectedFile && (
            <div className="cm-hint cm-mono">
              Selected: {selectedFile.name} ({Math.max(1, Math.round(selectedFile.size / 1024))} KB)
            </div>
          )}
          <div className="cm-actions cm-actions--start">
            <button type="submit" className="cm-btn cm-btn--primary" disabled={busy}>
              {uploading ? "Uploading & Extracting..." : "Upload & Extract ZIP"}
            </button>
          </div>
        </form>
      </section>

      <section className="cm-card">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Connect GitHub Repository</h2>
            <p className="cm-subtitle">Link a public or accessible GitHub repository URL for contract inspection.</p>
          </div>
        </div>

        <form onSubmit={handleGitHubSubmit} className="cm-form">
          <label className="cm-field">
            <span className="cm-field__label">GitHub Repository URL</span>
            <input
              type="url"
              placeholder="https://github.com/org/shopflow-demo"
              value={githubUrl}
              onChange={(e) => setGithubUrl(e.target.value)}
              disabled={busy}
            />
          </label>
          <div className="cm-actions cm-actions--start">
            <button type="submit" className="cm-btn cm-btn--primary" disabled={busy}>
              {connecting ? "Connecting..." : "Connect Repository"}
            </button>
          </div>
        </form>
      </section>

      {(statusMessage || localError) && (
        <section className="cm-card cm-span-2">
          {statusMessage && <div className="cm-status-line cm-status-line--ok">{statusMessage}</div>}
          {localError && <div className="cm-status-line cm-status-line--err">{localError}</div>}
        </section>
      )}

      <section className="cm-card cm-span-2">
        <div className="cm-card__header">
          <div>
            <h2 className="cm-title">Connected Repositories ({repositories.length})</h2>
            <p className="cm-subtitle">Select the active repository used across Overview, Intelligence, and Agent runs.</p>
          </div>
        </div>

        {repositories.length === 0 ? (
          <div className="cm-empty-state">
            <p className="cm-empty-state__title">No repositories connected yet</p>
            <p className="cm-empty-state__desc">Load the ShopFlow sample, upload a ZIP file, or connect a GitHub repository above.</p>
          </div>
        ) : (
          <div className="cm-repo-list">
            {repositories.map((repo) => {
              const isSelected = activeRepository?.id === repo.id && activeRepository?.name === repo.name;
              return (
                <div
                  key={`${repo.sourceType}:${repo.id}:${repo.name}`}
                  className={`cm-repo-item ${isSelected ? "cm-repo-item--active" : ""}`}
                >
                  <div>
                    <div className="cm-repo-item__title">
                      <strong>{repo.name}</strong>
                      <span className="cm-tag">{repo.sourceType.toUpperCase()}</span>
                      <span className="cm-tag cm-tag--accent">{repo.status}</span>
                    </div>
                    <div className="cm-repo-item__meta cm-mono">
                      ID: {repo.id}
                      {repo.repoPath ? ` | Path: ${repo.repoPath}` : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    className={`cm-btn ${isSelected ? "cm-btn--primary" : ""}`}
                    onClick={() => onSelectRepository(repo)}
                  >
                    {isSelected ? "Active" : "Select Repository"}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
};
