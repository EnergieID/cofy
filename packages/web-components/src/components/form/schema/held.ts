import type { CatalogEntry, JsonSchema } from "@cofy/frontend-sdk";

import { isNever } from "./never.js";
import { deref, isRecord } from "./ref.js";
import { referableBranches, referableOf } from "./referable.js";
import { discriminatorOf } from "./resolve.js";

/** One type a kind of resource holds, such as a type of source: its tag, what it is for, and its schema. */
export interface HeldType {
  type: string;
  description: string;
  schema: JsonSchema;
  /** The type of integration it reads from, if any. */
  integration?: string;
}

/**
 * The types of value a kind of resource holds, each its own - the types of source, say - leaving out those the community
 * can't configure. Empty for a kind holding a value of one type, such as a tariff.
 */
export function heldTypesOf(entry: CatalogEntry): HeldType[] {
  const root = entry.schema;
  const properties = root["properties"];
  if (!isRecord(properties) || !isRecord(properties["value"])) return [];

  let node = deref(properties["value"], root);
  if (referableOf(node) !== undefined) {
    const value = referableBranches(node)?.value;
    if (value === undefined) return [];
    node = deref(value, root);
  }
  const discriminator = discriminatorOf(node);
  if (discriminator === undefined) return [];

  return Object.entries(discriminator.mapping).flatMap(([type, ref]): HeldType[] => {
    const schema = deref({ $ref: ref }, root);
    if (isNever(schema, root)) return [];
    const description = typeof schema["description"] === "string" ? schema["description"] : "";
    const integration = integrationOfHeld(schema, root);
    return [{ type, description, schema: { ...schema, $defs: root["$defs"] }, ...(integration === undefined ? {} : { integration }) }];
  });
}

/** The type of integration a held type reads from: the `x-integration` of one of its fields. */
function integrationOfHeld(schema: JsonSchema, root: JsonSchema): string | undefined {
  const properties = schema["properties"];
  if (!isRecord(properties)) return undefined;
  for (const property of Object.values(properties)) {
    if (!isRecord(property)) continue;
    const integration = deref(property, root)["x-integration"];
    if (isRecord(integration) && typeof integration["type"] === "string") return integration["type"];
  }
  return undefined;
}
