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
