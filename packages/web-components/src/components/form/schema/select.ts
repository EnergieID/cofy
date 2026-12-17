import { isRecord } from "./ref.js";

export interface SelectOption {
  /** What is stored when this option is chosen. */
  value: string;
  /** What is shown for it. */
  label: string;
}

/**
 * The backend-provided options of a `format: "select"` node, as `{value, label}` pairs - injected
 * as `x-options` next to the node when the schema was built. Undefined without them, so the node
 * falls back to whatever else it matches (a plain string field, say).
 */
export function selectOptionsOf(node: Record<string, unknown>): SelectOption[] | undefined {
  if (node["format"] !== "select") return undefined;
  const options = node["x-options"];
  if (!Array.isArray(options)) return undefined;
  const result: SelectOption[] = [];
  for (const option of options) {
    if (isRecord(option) && typeof option["value"] === "string") {
      result.push({ value: option["value"], label: typeof option["label"] === "string" ? option["label"] : option["value"] });
    }
  }
  return result.length > 0 ? result : undefined;
}

/** The label shown for *value* among a select node's *options*, or the value itself. */
export function selectLabelOf(options: SelectOption[], value: unknown): string {
  const text = typeof value === "string" ? value : "";
  return options.find((option) => option.value === text)?.label ?? text;
}
