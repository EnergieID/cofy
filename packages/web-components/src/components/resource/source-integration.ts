import type { CofyStore } from "@cofy/frontend-sdk";

import { heldTypesOf } from "../form/schema/held.js";
import { isRecord } from "../form/schema/ref.js";

/**
 * The name of the integration on whose page a source of *type* is, holding *value* if it exists already: the integration
 * it names, or the one named after the type of integration it belongs to. `undefined` for a calculation of none, or
 * while what it takes to tell isn't loaded.
 */
export function sourceIntegration(cofy: CofyStore | undefined, slug: string, type: string, value?: unknown): string | undefined {
  const kind = cofy?.resourceCatalog.all(slug)?.find((entry) => entry.type === "source");
  const integration = kind === undefined ? undefined : heldTypesOf(kind).find((held) => held.type === type)?.integration;
  if (integration === undefined) return undefined;
  const ref = isRecord(value) ? value["integration"] : undefined;
  return isRecord(ref) && typeof ref["name"] === "string" ? ref["name"] : integration;
}
