import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import type { JsonSchema } from "@cofy/frontend-sdk";

import "../../../src/components/form/cofy-union-form.js";
import { i18nContext } from "../../../src/context.js";
import type { CofyUnionForm } from "../../../src/components/form/cofy-union-form.js";
import { testI18n } from "../../support/i18n.js";

/** A bare, non-discriminated union whose branches are inline and untitled - like the
 * `Union[int, str]` a plain pydantic annotation (with no `Field(discriminator=...)`) produces. */
const schema: JsonSchema = { oneOf: [{ type: "integer" }, { type: "string" }] };

async function mountUnionForm(value: unknown): Promise<CofyUnionForm> {
  const element = document.createElement("cofy-union-form");
  new ContextProvider(element, { context: i18nContext, initialValue: testI18n() });
  element.schema = schema;
  element.root = schema;
  element.pointer = "/value";
  element.value = value;
  document.body.append(element);
  await element.updateComplete;
  return element;
}

describe("cofy-union-form with untitled, non-discriminated branches", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("gives every option a unique, non-empty value instead of collapsing them onto \"\"", async () => {
    const element = await mountUnionForm(0);

    const options = element.shadowRoot!.querySelectorAll("wa-option");
    const values = Array.from(options).map((option) => option.getAttribute("value"));

    expect(new Set(values).size).toBe(values.length);
    expect(values.every((value) => value !== "")).toBe(true);
  });

  it("actually switches branch when a different option is picked, instead of silently no-opping", async () => {
    const element = await mountUnionForm(0);
    const events: unknown[] = [];
    element.addEventListener("field-change", (event) => events.push((event as CustomEvent).detail));

    const picker = element.shadowRoot!.querySelector<HTMLElement & { value: string }>("wa-select")!;
    const options = element.shadowRoot!.querySelectorAll("wa-option");
    // The second option is the untitled "string" branch - its value only exists because of the
    // index fallback, not a name, since it has none.
    picker.value = options[1]!.getAttribute("value")!;
    picker.dispatchEvent(new Event("change", { bubbles: true }));

    expect(events).toEqual([{ pointer: "/value", value: "" }]);
  });
});

/** A discriminated union with a single member - a family with one source installed. */
const single: JsonSchema = {
  oneOf: [{ $ref: "#/$defs/EnergyID" }],
  discriminator: { propertyName: "type", mapping: { energyid_production: "#/$defs/EnergyID" } },
  $defs: { EnergyID: { type: "object", properties: { type: { const: "energyid_production" } } } },
};

async function mountSingle(unionSchema: JsonSchema, value: unknown): Promise<CofyUnionForm> {
  const element = document.createElement("cofy-union-form");
  element.i18n = testI18n();
  element.schema = unionSchema;
  element.root = unionSchema;
  element.pointer = "/source";
  element.value = value;
  document.body.append(element);
  await element.updateComplete;
  return element;
}

function picker(element: CofyUnionForm): HTMLElement {
  return element.shadowRoot!.querySelector("wa-select")!;
}

describe("cofy-union-form with a single option", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("shows no picker and takes the only type as chosen", async () => {
    const element = await mountSingle(single, { type: "energyid_production" });

    expect(element.shadowRoot!.querySelector("wa-select")).toBeNull();
    expect(element.shadowRoot!.querySelector("cofy-any-form")!.hide).toEqual(["type"]);
  });

  it("takes the only type as chosen even while nothing is tagged yet", async () => {
    const element = await mountSingle(single, undefined);

    expect(element.shadowRoot!.querySelector("wa-select")).toBeNull();
    expect(element.shadowRoot!.querySelector("cofy-any-form")).not.toBeNull();
  });

  it("shows no picker for an untagged union's only branch either", async () => {
    const element = await mountSingle({ oneOf: [{ type: "integer" }] }, 3);

    expect(element.shadowRoot!.querySelector("wa-select")).toBeNull();
    expect(element.shadowRoot!.querySelector("cofy-any-form")).not.toBeNull();
  });

  it("still shows a picker when there is a real choice", async () => {
    const element = await mountSingle(schema, 0);

    expect(picker(element).hasAttribute("disabled")).toBe(false);
  });
});

/** A source union where the community may not use ENTSO-E: its branch is one nothing is valid against. */
const partlyGone: JsonSchema = {
  oneOf: [{ $ref: "#/$defs/EnergyID" }, { $ref: "#/$defs/Entsoe" }],
  discriminator: {
    propertyName: "type",
    mapping: { energyid_production: "#/$defs/EnergyID", entsoe_day_ahead: "#/$defs/Entsoe" },
  },
  $defs: {
    EnergyID: { type: "object", properties: { type: { const: "energyid_production" } } },
    Entsoe: { not: {} },
  },
};

describe("cofy-union-form with a type the community may not use", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("offers only the type the community may use, with no picker left to show", async () => {
    const element = await mountSingle(partlyGone, undefined);

    expect(element.shadowRoot!.querySelector("wa-select")).toBeNull();
    expect(element.shadowRoot!.querySelector("cofy-any-form")).not.toBeNull();
  });

  it("keeps a value tagged with the switched-off type on its own branch, shown as unavailable", async () => {
    const element = await mountSingle(partlyGone, { type: "entsoe_day_ahead" });

    // The sole branch may not be forced onto a value that contradicts it: the picker stays to
    // choose a type the community may use,
    expect(element.shadowRoot!.querySelector("wa-select")).not.toBeNull();
    // and the value resolves to its own branch - one nothing is valid against.
    const child = element.shadowRoot!.querySelector("cofy-any-form") as unknown as {
      updateComplete: Promise<boolean>;
      shadowRoot: ShadowRoot;
    };
    await child.updateComplete;
    expect(child.shadowRoot.querySelector("cofy-never-form")).not.toBeNull();
  });
});

/** A union told apart by a callable discriminator, like `energy_cost.Formula`: no `discriminator`, a `kind` const per branch. */
const formula: JsonSchema = {
  oneOf: [{ $ref: "#/$defs/IndexFormula" }, { $ref: "#/$defs/PeriodicFormula" }],
  $defs: {
    IndexFormula: {
      type: "object",
      description: "A price per unit.",
      properties: { kind: { const: "index" }, constant_cost: { type: "number" } },
    },
    PeriodicFormula: {
      type: "object",
      description: "A fixed amount every period.",
      properties: { kind: { const: "periodic" }, constant_cost: { type: "number" } },
    },
  },
};

describe("cofy-union-form with a const-tagged union", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("describes each option, as the module type picker does", async () => {
    const element = await mountSingle(formula, { kind: "index", constant_cost: 2 });

    const options = Array.from(element.shadowRoot!.querySelectorAll("wa-option"));
    expect(options.map((option) => option.textContent?.trim())).toEqual([
      "IndexFormula — A price per unit.",
      "PeriodicFormula — A fixed amount every period.",
    ]);
  });

  it("leaves the tag to the picker rather than showing it as a field", async () => {
    const element = await mountSingle(formula, { kind: "index", constant_cost: 2 });

    expect(element.shadowRoot!.querySelector("cofy-any-form")!.hide).toEqual(["kind"]);
  });
});

describe("cofy-union-form with a discriminator", () => {
  it("describes each option by its branch", async () => {
    const described: JsonSchema = {
      oneOf: [{ $ref: "#/$defs/EnergyID" }, { $ref: "#/$defs/Entsoe" }],
      discriminator: {
        propertyName: "type",
        mapping: { energyid_production: "#/$defs/EnergyID", entsoe_day_ahead: "#/$defs/Entsoe" },
      },
      $defs: {
        EnergyID: { type: "object", description: "Production from EnergyID.", properties: { type: { const: "energyid_production" } } },
        Entsoe: { type: "object", description: "Day-ahead prices from ENTSO-E.", properties: { type: { const: "entsoe_day_ahead" } } },
      },
    };
    const element = await mountSingle(described, { type: "energyid_production" });

    expect(element.shadowRoot!.querySelector("wa-option")!.textContent?.trim()).toBe(
      "Energyid Production — Production from EnergyID.",
    );
  });
});
