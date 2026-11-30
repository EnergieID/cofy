import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore } from "@cofy/frontend-sdk";

import { CofyIntegrationRefForm } from "../../../src/components/form/cofy-integration-ref-form.js";
import { CofySecretForm } from "../../../src/components/form/cofy-secret-form.js";
import { communitySlugContext, i18nContext } from "../../../src/context.js";
import { testI18n } from "../../support/i18n.js";

function storeWith(integrations: unknown[]): CofyStore {
  const fetchStub = (): Promise<Response> =>
    Promise.resolve(new Response(JSON.stringify(integrations), { headers: { "content-type": "application/json" } }));
  return new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
}

async function mount<T extends HTMLElement & { updateComplete: Promise<boolean> }>(element: T): Promise<T> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  new ContextProvider(host, { context: communitySlugContext, initialValue: "test" });
  document.body.append(host);
  host.append(element);
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  return element;
}

function changes(element: HTMLElement): unknown[] {
  const seen: unknown[] = [];
  element.addEventListener("field-change", (event) => seen.push((event as CustomEvent<{ value: unknown }>).detail.value));
  return seen;
}

describe("cofy-secret-form", () => {
  beforeEach(() => document.body.replaceChildren());

  it("asks for a secret not stored yet, and keeps one stored", async () => {
    const asked = await mount(new CofySecretForm());
    const kept = await mount(Object.assign(new CofySecretForm(), { value: { stored: "abc" } }));

    expect(asked.shadowRoot!.querySelector("wa-input")!.getAttribute("placeholder")).toContain("never shown again");
    expect(kept.shadowRoot!.querySelector("wa-input")!.getAttribute("placeholder")).toContain("Kept as it is");
  });

  it("passes the id of the one stored on with what is typed, and alone for an emptied input", async () => {
    const element = await mount(Object.assign(new CofySecretForm(), { value: { stored: "abc" } }));
    const seen = changes(element);
    const input = element.shadowRoot!.querySelector("wa-input") as HTMLElement & { value: string };

    for (const typed of ["new-key", ""]) {
      input.value = typed;
      input.dispatchEvent(new Event("input"));
    }

    expect(seen).toEqual([{ stored: "abc", value: "new-key" }, { stored: "abc" }]);
  });
});

describe("cofy-integration-ref-form", () => {
  beforeEach(() => document.body.replaceChildren());

  const schema = { type: "object", "x-integration": { type: "evo" } };

  it("reads from the integration named after its type when nothing names another", async () => {
    const element = Object.assign(new CofyIntegrationRefForm(), { schema, value: {} });
    element.cofy = storeWith([{ type: "evo" }]);
    await mount(element);

    const select = element.shadowRoot!.querySelector("wa-select") as HTMLElement & { value: string; disabled: boolean };
    expect(select.value).toBe("evo");
    expect(select.disabled).toBe(true);
  });

  it("can pick the only integration of its type when it isn't named after the type", async () => {
    const element = Object.assign(new CofyIntegrationRefForm(), { schema, value: {} });
    element.cofy = storeWith([{ type: "evo", name: "prod" }]);
    await mount(element);
    const seen = changes(element);
    const select = element.shadowRoot!.querySelector("wa-select") as HTMLElement & { value: string; disabled: boolean };

    expect(select.disabled).toBe(false);
    select.value = "prod";
    select.dispatchEvent(new Event("change"));

    expect(seen).toEqual([{ type: "integration", name: "prod" }]);
  });

  it("names another integration of its type when one is picked, and none for the default", async () => {
    const element = Object.assign(new CofyIntegrationRefForm(), { schema, value: {} });
    element.cofy = storeWith([{ type: "evo" }, { type: "evo", name: "other" }, { type: "entsoe" }]);
    await mount(element);
    const seen = changes(element);
    const select = element.shadowRoot!.querySelector("wa-select") as HTMLElement & { value: string };

    expect(element.shadowRoot!.querySelectorAll("wa-option")).toHaveLength(2);
    for (const name of ["other", "evo"]) {
      select.value = name;
      select.dispatchEvent(new Event("change"));
    }

    expect(seen).toEqual([{ type: "integration", name: "other" }, {}]);
  });
});
