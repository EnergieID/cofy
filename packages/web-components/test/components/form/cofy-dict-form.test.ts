import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import type { JsonSchema } from "@cofy/frontend-sdk";

import "../../../src/components/form/cofy-dict-form.js";
import { i18nContext } from "../../../src/context.js";
import { testI18n } from "../../support/i18n.js";

// A dict key's propertyNames as pydantic emits it: no `type` (it pops it, the pattern moving to
// patternProperties), just the select marker and the injected options.
const KEY_SCHEMA: JsonSchema = {
  format: "select",
  "x-options": [
    { value: "supplier.consumption.total", label: "Supplier consumption — all assets" },
    { value: "supplier.consumption.wind", label: "Supplier consumption — wind" },
  ],
  enum: ["supplier.consumption.total", "supplier.consumption.wind"],
};

const SELECT_DICT: JsonSchema = {
  type: "object",
  propertyNames: KEY_SCHEMA,
  additionalProperties: { type: "object" },
};

const PLAIN_DICT: JsonSchema = { type: "object", additionalProperties: { type: "object" } };

/** A `dict[patterned key, X]`: pydantic emits `patternProperties`, not `additionalProperties`. */
const PATTERN_DICT: JsonSchema = {
  type: "object",
  patternProperties: {
    "^(supplier|shared)\\..+$": {
      oneOf: [{ $ref: "#/$defs/Tariff" }, { $ref: "#/$defs/RefSettings" }],
      "x-referable": { kind: "tariff" },
    },
  },
  propertyNames: KEY_SCHEMA,
  $defs: {
    Tariff: { type: "array", title: "Tariff" },
    RefSettings: { type: "object", properties: { type: { const: "resource" }, name: { type: "string" } } },
  },
};

/** A dict whose keys carry two patterns, each with its own value schema. */
const SUPPLIER_VALUE: JsonSchema = { type: "object", properties: { price: { type: "number" } } };
const SHARED_VALUE: JsonSchema = { type: "object", properties: { fee: { type: "number" } } };
const MULTI_PATTERN_DICT: JsonSchema = {
  type: "object",
  patternProperties: { "^supplier\\..+$": SUPPLIER_VALUE, "^shared\\..+$": SHARED_VALUE },
};

/** Patterns beside additionalProperties: the latter covers the keys no pattern matches. */
const OTHER_VALUE: JsonSchema = { type: "object", properties: { note: { type: "string" } } };
const MIXED_DICT: JsonSchema = {
  type: "object",
  patternProperties: { "^supplier\\..+$": SUPPLIER_VALUE },
  additionalProperties: OTHER_VALUE,
};

async function mount(schema: JsonSchema, value: unknown): Promise<HTMLElement> {
  // The providers sit on a host above the element: an element doesn't consume its own provided context.
  const host = document.createElement("div");
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);

  const element = document.createElement("cofy-dict-form");
  element.schema = schema;
  element.root = schema;
  element.pointer = "/tariffs";
  element.value = value;
  host.append(element);
  await element.updateComplete;
  await settle(element);
  return element;
}

async function settle(element: HTMLElement): Promise<void> {
  // The key editors are `cofy-any-form`s, which mount their field one update later.
  for (const form of element.shadowRoot!.querySelectorAll("cofy-any-form")) {
    await (form as unknown as { updateComplete: Promise<boolean> }).updateComplete;
  }
  await new Promise((resolve) => setTimeout(resolve, 0));
}

/** Each entry's key editor - the first `cofy-any-form` of its accordion item, the value's being the second. */
async function keyEditors(element: HTMLElement): Promise<HTMLElement[]> {
  const editors: HTMLElement[] = [];
  for (const item of element.shadowRoot!.querySelectorAll("wa-accordion-item")) {
    const form = item.querySelector("cofy-any-form");
    if (form === null) continue;
    await (form as unknown as { updateComplete: Promise<boolean> }).updateComplete;
    const editor = form.shadowRoot!.querySelector<HTMLElement>("cofy-select-form, wa-input");
    if (editor !== null) editors.push(editor);
  }
  await new Promise((resolve) => setTimeout(resolve, 0));
  return editors;
}

describe("cofy-dict-form's key editor", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("renders the key through the field registry when propertyNames says more than a bare string", async () => {
    const element = await mount(SELECT_DICT, { "supplier.consumption.total": {} });

    const editors = await keyEditors(element);
    expect(editors).toHaveLength(1);
    expect(editors[0]!.tagName.toLowerCase()).toBe("cofy-select-form");
    expect(element.shadowRoot!.querySelector("wa-input")).toBeNull();
  });

  it("keeps a plain input for keys of a dict without a propertyNames schema", async () => {
    const element = await mount(PLAIN_DICT, { key: {} });

    const editors = await keyEditors(element);
    expect(editors).toHaveLength(0);
    expect(element.shadowRoot!.querySelector("wa-input")).not.toBeNull();
  });

  it("renders the values of a pattern-keyed dict from its patternProperties schema", async () => {
    const element = await mount(PATTERN_DICT, { "supplier.consumption.total": { price: 1 } });

    // the entry's value editor is the second cofy-any-form of the accordion item
    const item = element.shadowRoot!.querySelector("wa-accordion-item")!;
    const forms = [...item.querySelectorAll("cofy-any-form")];
    expect(forms).toHaveLength(2);
    await (forms[1]! as unknown as { updateComplete: Promise<boolean> }).updateComplete;
    expect(forms[1]!.shadowRoot!.querySelector("cofy-referable-form")).not.toBeNull();
    // and its key editor is still the select
    expect((await keyEditors(element))[0]!.tagName.toLowerCase()).toBe("cofy-select-form");
  });

  it("renames the entry when the key editor picks another option", async () => {
    const element = await mount(SELECT_DICT, { "supplier.consumption.total": { price: 1 } });
    const changes: unknown[] = [];
    element.addEventListener("field-change", (event) => changes.push((event as CustomEvent).detail));

    const keyForm = (await keyEditors(element))[0]!;
    keyForm.dispatchEvent(
      new CustomEvent("field-change", {
        bubbles: true,
        composed: true,
        detail: { pointer: "/tariffs/supplier.consumption.total", value: "supplier.consumption.wind" },
      }),
    );

    expect(changes).toEqual([{ pointer: "/tariffs", value: { "supplier.consumption.wind": { price: 1 } } }]);
  });

  it("shows an error when a rename would collide with another entry's key, leaving the value unchanged", async () => {
    const element = await mount(SELECT_DICT, {
      "supplier.consumption.total": {},
      "supplier.consumption.wind": {},
    });
    const changes: unknown[] = [];
    element.addEventListener("field-change", (event) => changes.push((event as CustomEvent).detail));

    const keyForm = (await keyEditors(element))[0]!;
    keyForm.dispatchEvent(
      new CustomEvent("field-change", {
        bubbles: true,
        composed: true,
        detail: { pointer: "/tariffs/supplier.consumption.total", value: "supplier.consumption.wind" },
      }),
    );
    await (element as unknown as { updateComplete: Promise<boolean> }).updateComplete;

    // No merge into one entry, but the invalid pick is shown as such, not silently snapped back.
    expect(changes).toEqual([]);
    expect(element.shadowRoot!.querySelector(".key-error")?.textContent).toContain("supplier.consumption.wind");
  });

  it("adds a new entry under the first option not already a key", async () => {
    const element = await mount(SELECT_DICT, { "supplier.consumption.total": {} });
    const changes: unknown[] = [];
    element.addEventListener("field-change", (event) => changes.push((event as CustomEvent).detail));

    const add = element.shadowRoot!.querySelector(".cofy-dict-add")!;
    element.shadowRoot!.querySelector("wa-accordion")!.dispatchEvent(
      new CustomEvent("wa-expand", { bubbles: true, detail: { item: add } }),
    );

    expect(changes).toHaveLength(1);
    const value = (changes[0] as { value: Record<string, unknown> }).value;
    expect(Object.keys(value)).toEqual(["supplier.consumption.total", "supplier.consumption.wind"]);
  });
});

describe("cofy-dict-form's value schemas", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  /** Each entry's value editor - the one `cofy-any-form` of its accordion item, the key editor
   * being a plain input in these schemas. */
  function valueSchemas(element: HTMLElement): JsonSchema[] {
    return [...element.shadowRoot!.querySelectorAll("wa-accordion-item:not(.cofy-dict-add)")].map(
      (item) => (item.querySelector("cofy-any-form") as unknown as { schema: JsonSchema }).schema,
    );
  }

  it("renders each entry's value from the schema of the pattern its key matches", async () => {
    const element = await mount(MULTI_PATTERN_DICT, {
      "supplier.consumption.total": { price: 1 },
      "shared.consumption.wind": { fee: 2 },
    });

    expect(valueSchemas(element)).toEqual([SUPPLIER_VALUE, SHARED_VALUE]);
  });

  it("falls back to additionalProperties for a key no pattern matches", async () => {
    const element = await mount(MIXED_DICT, {
      "supplier.consumption.total": { price: 1 },
      other: { note: "x" },
    });

    expect(valueSchemas(element)).toEqual([SUPPLIER_VALUE, OTHER_VALUE]);
  });
});

/** The shape the catalog serves for the EvO setup's tariffs: a pattern-keyed dict whose values are
a Tariff or a reference to a tariff resource. */
const TARIFF_VALUE: JsonSchema = { type: "array", title: "Tariff", items: { $ref: "#/$defs/TariffVersion" } };
const TARIFFS_DICT: JsonSchema = {
  type: "object",
  title: "Tariffs",
  patternProperties: {
    "^(?:supplier|shared)\\..+$": {
      oneOf: [{ $ref: "#/$defs/Tariff" }, { $ref: "#/$defs/RefSettings" }],
      "x-referable": { kind: "tariff" },
    },
  },
  $defs: {
    Tariff: TARIFF_VALUE,
    TariffVersion: {
      type: "object",
      properties: {
        start: { type: "string", format: "date-time", title: "Start" },
        consumption: {
          type: "object",
          title: "Consumption",
          additionalProperties: {
            oneOf: [{ $ref: "#/$defs/IndexFormula" }, { $ref: "#/$defs/PeriodicFormula" }],
          },
        },
      },
    },
    IndexFormula: {
      type: "object",
      properties: { kind: { const: "index" }, constant_cost: { type: "number" } },
    },
    PeriodicFormula: {
      type: "object",
      properties: { kind: { const: "periodic" }, constant_cost: { type: "number" } },
    },
    RefSettings: { type: "object", properties: { type: { const: "resource" }, name: { type: "string" } } },
  },
};

describe("cofy-dict-form's tariff values", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  /** The first descendant with *tag*, through shadow roots - the value editor nests its field
   * through the any-form and referable form's own shadows. */
  function deepQuery(root: Element | ShadowRoot, tag: string): Element | null {
    for (const child of root.children) {
      if (child.tagName.toLowerCase() === tag) return child;
      const found = deepQuery(child, tag);
      if (found !== null) return found;
    }
    if (root instanceof Element && root.shadowRoot !== null) return deepQuery(root.shadowRoot, tag);
    return null;
  }

  /** Every descendant with *tag*, through shadow roots. */
  function deepQueryAll(root: Element | ShadowRoot, tag: string): Element[] {
    const found: Element[] = [];
    for (const child of root.children) {
      if (child.tagName.toLowerCase() === tag) found.push(child);
      found.push(...deepQueryAll(child, tag));
    }
    if (root instanceof Element && root.shadowRoot !== null) found.push(...deepQueryAll(root.shadowRoot, tag));
    return found;
  }

  it("defaults a tariff to its YAML editor, with the toggle to its form in the options menu", async () => {
    const element = await mount(TARIFFS_DICT, {
      "supplier.consumption.total": [
        { start: "2026-01-01T00:00:00+01:00", consumption: { commodity: { kind: "index", constant_cost: 0.1 } } },
      ],
    });
    // The value editor nests several fields deep (any-form, referable form, list, item), each
    // mounting on its own update cycle.
    await new Promise((resolve) => setTimeout(resolve, 100));

    const item = element.shadowRoot!.querySelector("wa-accordion-item:not(.cofy-dict-add)")!;
    // YAML by default, as a tariff everywhere - but bare, so the toggle must still be offered,
    // in the same options menu as the referable form's actions.
    expect(deepQuery(item, "cofy-yaml-form")).not.toBeNull();
    expect(deepQuery(item, "cofy-list-form")).toBeNull();

    const menus = deepQueryAll(item, "cofy-action-menu") as unknown as {
      actions: { id: string; run: () => void }[];
    }[];
    const toggle = menus.flatMap((menu) => menu.actions).find((action) => action.id === "toggle-yaml");
    expect(toggle).toBeDefined();

    toggle!.run();
    await new Promise((resolve) => setTimeout(resolve, 100));

    expect(deepQuery(item, "cofy-yaml-form")).toBeNull();
    expect(deepQuery(item, "cofy-list-form")).not.toBeNull();
    expect(deepQuery(item, "cofy-object-form")).not.toBeNull();
  });
});
