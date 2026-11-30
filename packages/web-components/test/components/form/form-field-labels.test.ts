import { describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import type { JsonSchema } from "@cofy/frontend-sdk";

import "../../../src/components/form/cofy-any-form.js";
import type { CofyFieldShell } from "../../../src/components/form/cofy-field-shell.js";
import { CofyIntegrationRefForm } from "../../../src/components/form/cofy-integration-ref-form.js";
import { CofySecretForm } from "../../../src/components/form/cofy-secret-form.js";
import { i18nContext } from "../../../src/context.js";
import { testI18n } from "../../support/i18n.js";

/** The field shell a `cofy-any-form` draws for *field* of an object, as its schema's `api_key` property. */
async function shellOf(field: JsonSchema, defs: Record<string, JsonSchema>): Promise<CofyFieldShell> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);

  const element = document.createElement("cofy-any-form");
  element.schema = field;
  element.root = { $defs: defs };
  element.pointer = "/api_key";
  element.value = {};
  host.append(element);
  await element.updateComplete;
  const shell = element.shadowRoot?.querySelector<CofyFieldShell>("cofy-field-shell");
  if (shell === null || shell === undefined) throw new Error("No field shell");
  return shell;
}

const secret: JsonSchema = {
  title: "Secret",
  description: "A credential, given as its value or encrypted.",
  type: "object",
  properties: { value: { type: "string" } },
  "x-secret": true,
};

describe("fields under their own label", () => {
  it("label their control for assistive technology only, so the label isn't shown twice", () => {
    for (const field of [CofySecretForm, CofyIntegrationRefForm]) {
      const styles = [field.styles].flat(Infinity).map((style) => String((style as { cssText?: string }).cssText ?? ""));
      expect(styles.join("\n")).toContain("wa-visually-hidden-label");
    }
  });
});

describe("a secret field", () => {
  it("is labelled and described as the field it is in", async () => {
    const shell = await shellOf({ $ref: "#/$defs/Secret", description: "An API key." }, { Secret: secret });

    expect(shell.label).toBe("Api Key");
    expect(shell.description).toBe("An API key.");
  });

  it("isn't described as what a secret is, when the field says nothing itself", async () => {
    const shell = await shellOf({ $ref: "#/$defs/Secret" }, { Secret: secret });

    expect(shell.description).toBe("");
  });
});
