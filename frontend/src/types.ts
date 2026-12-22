// Hand-written from real responses of the local API (curl), not generated.
export type Mode = "llm" | "fallback";
export type Severity = "LOW" | "MEDIUM" | "HIGH";
export type Flag = boolean | 0 | 1; // DB rows (/alerts, /diff) give 0|1; SSE and /inject payloads give booleans

export interface Health { ok: boolean; llm_available: boolean }
export interface Summary { text: string; source: "llm" | "fallback"; llm_model: string | null }

export interface Alert {
  id: string;
  rule_id: string;
  severity: Severity;
  entity_id: string | null;
  zone: string | null;
  visit_no: number | null;
  message: string;
  suggested_action: string | null;
  explanation: string | null;
  frame_ids: string[];
  first_ts: string;
  last_ts: string;
  last_notified_ts?: string; // SSE/inject only
  occurrences: number;
  unverified: Flag;
  source: "template";
  status: "new" | "acknowledged" | "resolved";
  enrichment_source: "llm" | "fallback" | null;
  enrichment_model: string | null;
  action_guarded: Flag;
}

export interface FrameRow {
  frame_id: string;
  ts: string;
  zone: string | null;
  type: string;
  subtype: string | null;
  color: string | null;
  make: string | null;
  model: string | null;
  action: string;
  entity_id: string | null;
}

export interface LogLine { text: string; source: "llm" | "fallback"; entity_id: string | null; signature: string | null; zone: string | null }
export interface Telemetry {
  ts: string; zone: string; altitude: number; battery: number;
  state: "docked" | "patrolling" | "returning" | "charging"; lat: number | null; lon: number | null;
}
/** One item of GET /events (same shape as /stream data, plus throttled telemetry). */
export type Ev =
  | { kind: "log"; ts: string; line: string; payload: LogLine }
  | { kind: "telemetry"; ts: string; line: ""; payload: Telemetry }
  | { kind: "alert" | "alert_update" | "resolved" | "enriched"; ts: string; line: string; payload: Alert; context?: AlertContext };
/** Why the rule fired, computed when the event was emitted (absent on resolved events). */
export interface AlertContext { rule_detail: string; zone_unobserved_min: number | null; drone_action: string }
/** GET /frames/{id}: UI evidence view, the only response with the raw description. */
export interface FrameDetail {
  frame_id: string; ts: string; description: string; zone: string | null; altitude: number | null; telemetry_stale: number;
  detections: (Pick<Detection, "type" | "subtype" | "color" | "make" | "model" | "action" | "zone" | "confidence" | "source"> & { entity_id: string | null })[];
}

export type DiffAlert = Pick<Alert, "rule_id" | "entity_id" | "zone" | "visit_no" | "severity" | "status" | "unverified">;
export interface Diff { llm: DiffAlert[]; fallback: DiffAlert[]; identical: boolean }

export interface Answer { text: string; cited_frame_ids: string[]; source: "llm" | "fallback"; llm_model: string | null }

export interface Detection {
  type: string;
  subtype: string | null;
  color: string | null;
  make: string | null;
  model: string | null;
  action: string;
  zone: string | null;
  confidence: number;
  track_id: string | null;
  source: "llm" | "fallback";
  llm_model: string | null;
}
export interface InjectResult { detections: Detection[]; entities: { entity_id: string; signature: string }[]; alerts: Alert[]; lines: string[] }

export type EvalResults = Record<string, unknown>; // shape set by T10; rendered generically

/** GET /telemetry: every reading (unthrottled), zone positions in metres, safety thresholds from rules.yaml. */
export type Reading = Pick<Telemetry, "ts" | "zone" | "state" | "battery" | "altitude">;
export interface TelemetryData {
  readings: Reading[];
  dock: [number, number];
  zones: Record<string, { pos: [number, number]; restricted: boolean }>;
  thresholds: { altitude_min_m: number; altitude_max_m: number; battery_below: number; gap_s: number };
}
