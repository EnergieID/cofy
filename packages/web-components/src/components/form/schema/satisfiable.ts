import type { JsonSchema } from "@cofy/frontend-sdk";

import { itemSchema, prefixItemsOf, sizeLimits } from "./collection.js";
import { isNever } from "./never.js";
import { deref, isRecord } from "./ref.js";
import { referableBranches, referableOf } from "./referable.js";
import { optionalInner, unionBranches } from "./resolve.js";

/**
 * Whether anything is valid against *schema*: whether, with the types a community may not use left out of it, there is
 * still a way to fill in each of its required fields.
 *
 * A referable field counts by its value alone, as a resource it could refer to holds a value of the same types.
 */
export function satisfiable(schema: JsonSchema, root: JsonSchema = schema): boolean {
  return check(schema, root, new Set(), new Set());
}

/**
 * *path* holds the nodes being checked on the way here: one leading back to itself is no way to fill it in, so another
 * branch has to be. Only what holds is remembered in *satisfied*, as what doesn't may hold by another path.
 */
function check(schema: JsonSchema, root: JsonSchema, path: ReadonlySet<JsonSchema>, satisfied: Set<JsonSchema>): boolean {
  const node = deref(schema, root);
  if (satisfied.has(node)) return true;
  if (path.has(node)) return false;
  const holds = checkNode(node, root, new Set([...path, node]), satisfied);
  if (holds) satisfied.add(node);
  return holds;
}

function checkNode(node: JsonSchema, root: JsonSchema, path: ReadonlySet<JsonSchema>, satisfied: Set<JsonSchema>): boolean {
  if ("default" in node || "const" in node) return true;
  if (optionalInner(node, root) !== undefined) return true;
  if (isNever(node, root)) return false;

  if (referableOf(node) !== undefined) {
    const value = referableBranches(node)?.value;
    return value !== undefined && check(value, root, path, satisfied);
  }

  const branches = unionBranches(node, root);
  if (branches !== undefined) return branches.some((branch) => check(branch, root, path, satisfied));

  switch (node["type"]) {
    case "object": {
      const properties = isRecord(node["properties"]) ? node["properties"] : {};
      const required = Array.isArray(node["required"]) ? (node["required"] as string[]) : [];
      return required.every((name) => {
        const property = properties[name];
        return !isRecord(property) || check(property, root, path, satisfied);
      });
    }
    case "array": {
      const length = Math.max(prefixItemsOf(node).length, sizeLimits(node, "items").min);
      return Array.from({ length }, (_, index) => itemSchema(node, index)).every((item) =>
        check(item, root, path, satisfied),
      );
    }
    default:
      return true;
  }
}
