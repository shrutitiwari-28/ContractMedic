export type MismatchSeverity = "critical" | "high" | "medium" | "low";

export interface ContractEndpointInfo {
  method: string;
  path: string;
  source: "backend" | "frontend" | "shared";
  filePath?: string;
  line?: number;
}

export interface MismatchFinding {
  id: string;
  title: string;
  severity: MismatchSeverity;
  category:
    | "http_method"
    | "missing_endpoint"
    | "parameter"
    | "type_mismatch"
    | "missing_field"
    | "extra_field"
    | "other";
  endpoint?: string;
  description: string;
  frontendEvidence?: string;
  backendEvidence?: string;
  filePath?: string;
  line?: number;
  raw?: Record<string, unknown>;
}

export function normalizeMismatchSeverity(rawSeverity: unknown): MismatchSeverity {
  const val = String(rawSeverity || "medium").toLowerCase();
  if (val === "critical" || val === "high" || val === "medium" || val === "low") {
    return val;
  }
  if (val.includes("crit")) return "critical";
  if (val.includes("high")) return "high";
  if (val.includes("low")) return "low";
  return "medium";
}

export function extractFindingsFromArtifacts(artifacts: Record<string, unknown> | undefined): MismatchFinding[] {
  if (!artifacts) return [];
  const rawMismatches = Array.isArray(artifacts.mismatches) ? artifacts.mismatches : [];
  return rawMismatches.map((item, idx) => {
    const rec = (typeof item === "object" && item !== null ? item : {}) as Record<string, unknown>;
    const sev = normalizeMismatchSeverity(rec.severity);
    const catRaw = String(rec.category || rec.type || "other").toLowerCase();
    let category: MismatchFinding["category"] = "other";
    if (catRaw.includes("method")) category = "http_method";
    else if (catRaw.includes("missing_endpoint") || catRaw.includes("route")) category = "missing_endpoint";
    else if (catRaw.includes("param")) category = "parameter";
    else if (catRaw.includes("type")) category = "type_mismatch";
    else if (catRaw.includes("missing_field") || catRaw.includes("missing")) category = "missing_field";
    else if (catRaw.includes("extra")) category = "extra_field";

    return {
      id: String(rec.id || rec.issue_id || `mismatch_${idx + 1}`),
      title: String(rec.title || rec.summary || rec.message || `Contract mismatch #${idx + 1}`),
      severity: sev,
      category,
      endpoint: typeof rec.endpoint === "string" ? rec.endpoint : typeof rec.path === "string" ? rec.path : undefined,
      description: String(rec.description || rec.detail || rec.message || "Deterministic contract mismatch detected."),
      frontendEvidence:
        typeof rec.frontend_evidence === "string"
          ? rec.frontend_evidence
          : typeof rec.frontend === "string"
          ? rec.frontend
          : undefined,
      backendEvidence:
        typeof rec.backend_evidence === "string"
          ? rec.backend_evidence
          : typeof rec.backend === "string"
          ? rec.backend
          : undefined,
      filePath: typeof rec.file_path === "string" ? rec.file_path : undefined,
      line: typeof rec.line === "number" ? rec.line : undefined,
      raw: rec,
    };
  });
}