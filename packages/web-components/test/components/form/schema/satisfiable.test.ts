import { describe, expect, it } from "vitest";
import type { JsonSchema } from "@cofy/frontend-sdk";

import { satisfiable } from "../../../../src/components/form/schema/satisfiable.js";

const NEVER = { not: {} };

describe("satisfiable", () => {
  it("holds for a schema whose required fields can each be filled in", () => {
    expect(satisfiable({ type: "object", properties: { name: { type: "string" } }, required: ["name"] })).toBe(true);
  });

  it("doesn't hold when a required field accepts nothing, but does when that field is optional", () => {
    const schema = { type: "object", properties: { source: NEVER }, required: ["source"] };

    expect(satisfiable(schema)).toBe(false);
    expect(satisfiable({ ...schema, required: [] })).toBe(true);
    expect(satisfiable({ type: "object", properties: { source: { anyOf: [NEVER, { type: "null" }] } }, required: ["source"] })).toBe(true);
  });

  it("holds for a union while one of its branches does", () => {
    const union = (...branches: JsonSchema[]): JsonSchema => ({
      type: "object",
      properties: { source: { oneOf: branches } },
      required: ["source"],
    });

    expect(satisfiable(union(NEVER, { type: "number" }))).toBe(true);
    expect(satisfiable(union(NEVER, NEVER))).toBe(false);
  });

  it("counts a referable field by its value, as what it refers to holds the same", () => {
    const field = (value: JsonSchema): JsonSchema => ({
      type: "object",
      properties: {
        source: { "x-referable": { kind: "source" }, oneOf: [value, { type: "object", properties: { type: { const: "resource" } } }] },
      },
      required: ["source"],
    });

    expect(satisfiable(field({ type: "object" }))).toBe(true);
    expect(satisfiable(field(NEVER))).toBe(false);
  });

  it("needs a way out of a schema leading back to itself", () => {
    const root = {
      $defs: {
        Loop: { type: "object", properties: { next: { $ref: "#/$defs/Loop" } }, required: ["next"] },
        Formula: {
          oneOf: [
            { type: "object", properties: { add: { $ref: "#/$defs/Formula" } }, required: ["add"] },
            { type: "number" },
          ],
        },
      },
    };

    expect(satisfiable({ $ref: "#/$defs/Loop" }, root)).toBe(false);
    expect(satisfiable({ $ref: "#/$defs/Formula" }, root)).toBe(true);
  });
});
