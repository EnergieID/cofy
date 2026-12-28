import { describe, expect, it } from "vitest";
import type { JsonSchema } from "@cofy/frontend-sdk";

import { defaultFieldRegistry, FieldRegistry, type AS_YAML_OPTION } from "../../../src/components/form/field-registry.js";
import { deref } from "../../../src/components/form/schema/ref.js";

/** Dispatches *schema* through *registry*, the same way `cofy-any-form` does - the mounted tag always gets the node resolved past its `$ref`. */
function dispatch(
  schema: JsonSchema,
  root: JsonSchema = {},
  registry = defaultFieldRegistry,
): { tag: string; schema: JsonSchema } | undefined {
  const node = deref(schema, root);
  const match = registry.getFirstMatch(node, root);
  return match === undefined ? undefined : { tag: match.tag, schema: node };
}

describe("defaultFieldRegistry", () => {
  it("dispatches a field nothing is valid against, or a union with none of its types left, ahead of anything else", () => {
    const root = { $defs: { Gone: { not: {} } } };

    expect(dispatch({ not: {} })?.tag).toBe("cofy-never-form");
    expect(dispatch({ not: {}, title: "Source" })?.tag).toBe("cofy-never-form");
    expect(dispatch({ $ref: "#/$defs/Gone" }, root)?.tag).toBe("cofy-never-form");
    expect(dispatch({ oneOf: [{ $ref: "#/$defs/Gone" }] }, root)?.tag).toBe("cofy-never-form");
  });

  it("dispatches a plain string", () => {
    expect(dispatch({ type: "string" })).toEqual({ tag: "cofy-string-form", schema: { type: "string" } });
  });

  it("dispatches a select with backend-provided options, ahead of the enum it also carries", () => {
    const schema = {
      type: "string",
      format: "select",
      "x-options": [
        { value: "shared.consumption.total", label: "Shared consumption — all assets" },
        { value: "shared.consumption.wind", label: "Shared consumption — wind" },
      ],
      enum: ["shared.consumption.total", "shared.consumption.wind"],
    };
    expect(dispatch(schema)).toEqual({ tag: "cofy-select-form", schema });
  });

  it("dispatches a select without a type, as a dict key's propertyNames comes out of pydantic", () => {
    const schema = {
      format: "select",
      "x-options": [{ value: "shared.consumption.total", label: "Shared consumption total" }],
      enum: ["shared.consumption.total"],
    };
    expect(dispatch(schema)).toEqual({ tag: "cofy-select-form", schema });
  });

  it("dispatches a select without options as a plain string, since nothing is provided to pick from", () => {
    expect(dispatch({ type: "string", format: "select" })?.tag).toBe("cofy-string-form");
  });

  it("dispatches a number and integer alike", () => {
    expect(dispatch({ type: "number" })?.tag).toBe("cofy-number-form");
    expect(dispatch({ type: "integer" })?.tag).toBe("cofy-number-form");
  });

  it("dispatches a boolean", () => {
    expect(dispatch({ type: "boolean" })?.tag).toBe("cofy-boolean-form");
  });

  it("dispatches a const-only discriminator field, like `type`, ahead of the plain string it also is", () => {
    const schema = { const: "billing", default: "billing", type: "string" };
    expect(dispatch(schema)).toEqual({ tag: "cofy-const-form", schema });
  });

  it("dispatches a secret as a secret, ahead of the object it also is", () => {
    const schema = { type: "object", properties: { value: { type: "string" } }, "x-secret": true };
    expect(dispatch(schema)).toEqual({ tag: "cofy-secret-form", schema });
  });

  it("dispatches an object with properties, carrying the resolved node", () => {
    const schema = { type: "object", properties: { name: { type: "string" } } };
    expect(dispatch(schema)).toEqual({ tag: "cofy-object-form", schema });
  });

  it("dispatches a dict-shaped object (additionalProperties, no fixed properties), carrying the resolved node", () => {
    // `dict[str, Formula]` - no `properties` key for the object renderer to draw a field for.
    const schema = { type: "object", additionalProperties: { oneOf: [{ type: "string" }] } };
    expect(dispatch(schema)).toEqual({ tag: "cofy-dict-form", schema });
  });

  it("dispatches a dict whose keys carry a pattern (patternProperties instead of additionalProperties)", () => {
    // `dict[Annotated[str, Field(pattern=...)], X]` - pydantic puts the values under the pattern.
    const schema = {
      type: "object",
      patternProperties: { "^(supplier|shared)\\..+$": { oneOf: [{ $ref: "#/$defs/Tariff" }, { $ref: "#/$defs/RefSettings" }] } },
      propertyNames: { type: "string", format: "select", "x-select": "evo-datasets" },
    };
    expect(dispatch(schema)).toEqual({ tag: "cofy-dict-form", schema });
  });

  it("dispatches an array, carrying the resolved node", () => {
    const schema = { type: "array", items: { type: "string" } };
    expect(dispatch(schema)).toEqual({ tag: "cofy-list-form", schema });
  });

  it("leaves a missing/unrecognized type unmatched, not a crash", () => {
    expect(dispatch({})).toBeUndefined();
  });

  it("resolves a local $ref before dispatching", () => {
    const costGroup = { enum: ["low", "high"] };
    const root: JsonSchema = { $defs: { CostGroup: costGroup } };
    expect(dispatch({ $ref: "#/$defs/CostGroup" }, root)).toEqual({ tag: "cofy-enum-form", schema: costGroup });
  });

  it("dispatches a discriminated oneOf as a union", () => {
    const schema: JsonSchema = {
      discriminator: { propertyName: "type", mapping: { directive: "#/$defs/DirectiveSourceSettings" } },
      oneOf: [{ $ref: "#/$defs/DirectiveSourceSettings" }],
    };
    expect(dispatch(schema)).toEqual({ tag: "cofy-union-form", schema });
  });

  it("dispatches a bare oneOf with no discriminator key as a union too", () => {
    // The energy_cost `Formula` shape: a callable/`kind`-tagged discriminator pydantic can't
    // express as `discriminator.mapping`.
    const schema: JsonSchema = { oneOf: [{ $ref: "#/$defs/MinimumFormula" }, { $ref: "#/$defs/TieredFormula" }] };
    expect(dispatch(schema)?.tag).toBe("cofy-union-form");
  });

  it("dispatches an Optional - of a single input, a container, or several types - to the optional form, whole", () => {
    const optionalString = { anyOf: [{ type: "string" }, { type: "null" }], default: null };
    expect(dispatch(optionalString)).toEqual({ tag: "cofy-optional-form", schema: optionalString });
    expect(dispatch({ anyOf: [{ type: "array", items: { type: "string" } }, { type: "null" }] })?.tag).toBe("cofy-optional-form");
    expect(dispatch({ anyOf: [{ type: "string" }, { type: "integer" }, { type: "null" }] })?.tag).toBe("cofy-optional-form");
  });

  it("summarizes an Optional as what it holds, and as nothing while it is null", () => {
    const optionalTags = { anyOf: [{ type: "array", items: { type: "string" } }, { type: "null" }] };
    expect(defaultFieldRegistry.getSummary(optionalTags, {}, ["a", "b"])).toBe("2");
    expect(defaultFieldRegistry.getSummary(optionalTags, {}, null)).toBeUndefined();
  });

  it("treats a multi-branch anyOf with no null option as a union", () => {
    const schema = { anyOf: [{ type: "string" }, { type: "integer" }] };
    expect(dispatch(schema)?.tag).toBe("cofy-union-form");
  });
});

describe("FieldRegistry.getSummary", () => {
  it("summarizes a leaf by its own value", () => {
    expect(defaultFieldRegistry.getSummary({ type: "string" }, {}, "spot")).toBe("spot");
    expect(defaultFieldRegistry.getSummary({ type: "integer" }, {}, 3)).toBe("3");
    expect(defaultFieldRegistry.getSummary({ type: "boolean" }, {}, false)).toBe("false");
    expect(defaultFieldRegistry.getSummary({ enum: ["low", "high"] }, {}, "low")).toBe("low");
  });

  it("summarizes a select by the label of its value", () => {
    const schema = {
      type: "string",
      format: "select",
      "x-options": [
        { value: "a", label: "A first" },
        { value: "b", label: "B second" },
      ],
    };
    expect(defaultFieldRegistry.getSummary(schema, {}, "b")).toBe("B second");
    expect(defaultFieldRegistry.getSummary(schema, {}, "unlisted")).toBe("unlisted");
  });

  it("returns an empty string for a leaf with no value yet", () => {
    expect(defaultFieldRegistry.getSummary({ type: "string" }, {}, undefined)).toBe("");
  });

  it("never summarizes a secret, which a form never holds", () => {
    const schema = { type: "object", "x-secret": true };
    expect(defaultFieldRegistry.getSummary(schema, {}, { value: "typed" })).toBeUndefined();
  });

  it("dispatches a reference to an integration ahead of the object it also is, summarized by the one it names", () => {
    const schema = { type: "object", properties: { name: { type: "string" } }, "x-integration": { type: "evo" } };
    expect(dispatch(schema)).toEqual({ tag: "cofy-integration-ref-form", schema });
    expect(defaultFieldRegistry.getSummary(schema, {}, {})).toBe("evo");
    expect(defaultFieldRegistry.getSummary(schema, {}, { name: "other" })).toBe("other");
  });

  it("summarizes an object by its own `type` value, title-cased, read directly rather than scanned from the schema's own const declarations", () => {
    const schema = { type: "object", properties: { type: { const: "csv" }, name: { type: "string" } } };
    expect(defaultFieldRegistry.getSummary(schema, {}, { type: "csv", name: "report.csv" })).toBe("Csv");
  });

  it("prefers `type` over `kind` when a value somehow has both", () => {
    const schema = { type: "object", properties: {} };
    expect(defaultFieldRegistry.getSummary(schema, {}, { type: "a", kind: "b" })).toBe("A");
  });

  it("falls back to `kind` when there is no `type`", () => {
    const schema = { type: "object", properties: {} };
    expect(defaultFieldRegistry.getSummary(schema, {}, { kind: "index" })).toBe("Index");
  });

  it("returns undefined for an object with neither tag", () => {
    const schema = { type: "object", properties: { name: { type: "string" } } };
    expect(defaultFieldRegistry.getSummary(schema, {}, { name: "spot" })).toBeUndefined();
  });

  it("summarizes a union the same way, since its value already carries whichever branch's tag is chosen", () => {
    const schema = { oneOf: [{ $ref: "#/$defs/A" }, { $ref: "#/$defs/B" }] };
    expect(defaultFieldRegistry.getSummary(schema, {}, { type: "b" })).toBe("B");
  });

  it("returns undefined for a union with nothing chosen yet", () => {
    const schema = { oneOf: [{ $ref: "#/$defs/A" }, { $ref: "#/$defs/B" }] };
    expect(defaultFieldRegistry.getSummary(schema, {}, null)).toBeUndefined();
  });

  it("returns undefined for a schema nothing matches", () => {
    expect(defaultFieldRegistry.getSummary({}, {}, "x")).toBeUndefined();
  });

  it("summarizes an array by its own length", () => {
    expect(defaultFieldRegistry.getSummary({ type: "array", items: { type: "string" } }, {}, ["a"])).toBe("1");
  });

  it("summarizes a dict by its own entry count", () => {
    const schema = { type: "object", additionalProperties: { type: "string" } };
    expect(defaultFieldRegistry.getSummary(schema, {}, { peak: "flat", off_peak: "flat" })).toBe("2");
  });
});

describe("FieldMapper.asYaml", () => {
  it("marks a plain array as optionally yaml, form by default", () => {
    const schema = { type: "array", items: { type: "string" } };
    expect(defaultFieldRegistry.getFirstMatch(deref(schema, {}), {})?.asYaml).toBe("optional");
  });

  it("marks an array specifically titled Tariff as yaml by default", () => {
    const schema = { type: "array", items: { type: "string" }, title: "Tariff" };
    expect(defaultFieldRegistry.getFirstMatch(deref(schema, {}), {})?.asYaml).toBe("default");
  });

  it("does not mark an array with an unrelated title as yaml by default", () => {
    const schema = { type: "array", items: { type: "string" }, title: "Tags" };
    expect(defaultFieldRegistry.getFirstMatch(deref(schema, {}), {})?.asYaml).toBe("optional");
  });

  it("marks object, dict, and union as optionally yaml", () => {
    const asYaml = (schema: JsonSchema): AS_YAML_OPTION | undefined =>
      defaultFieldRegistry.getFirstMatch(deref(schema, {}), {})?.asYaml;

    expect(asYaml({ type: "object", properties: { name: { type: "string" } } })).toBe("optional");
    expect(asYaml({ type: "object", additionalProperties: { type: "string" } })).toBe("optional");
    expect(asYaml({ oneOf: [{ $ref: "#/$defs/A" }, { $ref: "#/$defs/B" }] })).toBe("optional");
  });

  it("leaves plain leaves with no asYaml option at all", () => {
    expect(defaultFieldRegistry.getFirstMatch(deref({ type: "string" }, {}), {})?.asYaml).toBeUndefined();
    expect(defaultFieldRegistry.getFirstMatch(deref({ type: "boolean" }, {}), {})?.asYaml).toBeUndefined();
  });
});

describe("new FieldRegistry(overrides)", () => {
  it("tries the override before the built-ins", () => {
    const formula = { $ref: "#/$defs/Formula" };
    const registry = new FieldRegistry([
      { tag: "cofy-formula-form", component: HTMLElement, kind: "container", matches: (node): boolean => node === formula },
    ]);

    // No $defs to resolve `formula` against, so the node handed to `matches` is `formula` itself.
    expect(dispatch(formula, {}, registry)?.tag).toBe("cofy-formula-form");
  });

  it("still leaves an Optional to the optional form, even where an override matches on the title it carries", () => {
    const registry = new FieldRegistry([
      { tag: "cofy-tariff-form", component: HTMLElement, kind: "container", matches: (node): boolean => node["title"] === "Tariff" },
    ]);

    expect(dispatch({ title: "Tariff", anyOf: [{ type: "array" }, { type: "null" }] }, {}, registry)?.tag).toBe("cofy-optional-form");
  });

  it("falls through to the built-ins for anything the override does not itself match", () => {
    const registry = new FieldRegistry([
      { tag: "cofy-formula-form", component: HTMLElement, kind: "container", matches: (): boolean => false },
    ]);

    expect(dispatch({ type: "string" }, {}, registry)).toEqual({ tag: "cofy-string-form", schema: { type: "string" } });
  });

  it("registering nothing still dispatches through exactly the built-ins", () => {
    const registry = new FieldRegistry([]);

    expect(dispatch({ type: "string" }, {}, registry)?.tag).toBe("cofy-string-form");
    expect(dispatch({ type: "object", properties: {} }, {}, registry)?.tag).toBe("cofy-object-form");
  });
});
