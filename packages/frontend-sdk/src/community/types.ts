/**
 * The wire types of a community's own API - the dispatch module's twins, overrides and decisions.
 *
 * These are hand-written rather than generated: the SDK's OpenAPI types are the management API's, and a
 * community's API is served per community, not part of that document.
 */

/** What a twin's live state says, best to worst - the same five the dispatcher computes. */
export type Verdict = "conforming" | "awaiting_confirmation" | "no_feedback" | "offline" | "reports_something_else";

/** The verdicts, worst first, for sorting a fleet by what most needs attention. */
export const VERDICT_WORST_FIRST: readonly Verdict[] = [
  "reports_something_else",
  "no_feedback",
  "offline",
  "awaiting_confirmation",
  "conforming",
];

/** One asset's twin as the community API reports it: desired, reported, lease and verdict. Timestamps are ISO strings. */
export interface Twin {
  asset_id: string;
  desired: Record<string, unknown> | null;
  desired_layer: string | null;
  desired_reason: string | null;
  desired_at: string | null;
  reported: Record<string, unknown> | null;
  reported_at: string | null;
  online: boolean;
  verdict: Verdict | null;
  lease_seq: number | null;
  lease_until: string | null;
}

/** What an override applies to: one asset, one group, one signal's value, or the whole community. */
export interface OverrideScope {
  kind: "asset" | "group" | "signal" | "community";
  name: string;
}

/** The states an override goes through: requested by a person, decided by the dispatcher, or cancelled. */
export type OverrideState = "requested" | "active" | "rejected" | "cancelled";

/** An override as the community API reports it, including the dispatcher's decision and its reason. */
export interface Override {
  id: string;
  scope: OverrideScope;
  layer: string;
  target: Record<string, unknown> | null;
  reason: string;
  state: OverrideState;
  requested_by: string | null;
  requested_at: string;
  end_at: string;
  decided_at: string | null;
  decided_reason: string | null;
}

/** An override as requested through the API: time-bounded by construction. */
export interface OverrideRequest {
  scope: OverrideScope;
  layer?: string | null;
  target?: Record<string, unknown> | null;
  reason: string;
  /** When the override ends, required, as an ISO string; at most a week out. */
  end_at: string;
}

/** One tick's decision for one group: the inputs it saw and the outputs it gave, with the planner's version. */
export interface Decision {
  id: number | null;
  at: string;
  group: string;
  inputs: Record<string, unknown>;
  outputs: Record<string, unknown>;
  version: string;
}
