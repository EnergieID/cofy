import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore, type IntegrationStatus } from "@cofy/frontend-sdk";

import { CofyIntegrationOffers } from "../../src/components/integration/cofy-integration-offers.js";
import { CofyIntegrationStatus } from "../../src/components/integration/cofy-integration-status.js";
import { i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

const integrations = [{ type: "evo", credentials: {} }, { type: "evo", name: "other", credentials: {} }];

const integrationCatalog = [
  {
    type: "evo",
    description: "EvO",
    offers: [
      { kind: "source", type: "evo_allocation" },
      { kind: "source", type: "evo_forecast" },
      { kind: "evo_setup" },
      { kind: "source", type: "evo_volumes" },
      { kind: "source", type: "evo_costs" },
    ],
    schema: {},
  },
];

const resourceCatalog = [
  {
    type: "source",
    description: "A source",
    schema: {
      properties: {
        value: {
          oneOf: [{ $ref: "#/$defs/A" }, { $ref: "#/$defs/F" }, { $ref: "#/$defs/V" }, { $ref: "#/$defs/C" }],
          discriminator: {
            propertyName: "type",
            mapping: { evo_allocation: "#/$defs/A", evo_forecast: "#/$defs/F", evo_volumes: "#/$defs/V", evo_costs: "#/$defs/C" },
          },
        },
      },
      $defs: {
        A: { description: "Measured" },
        F: { description: "Forecast" },
        V: { description: "Volumes", type: "object", properties: { integration: { "x-integration": { type: "evo" } } } },
        C: {
          description: "Costs",
          type: "object",
          properties: { integration: { "x-integration": { type: "evo" } }, tariff: { not: {} } },
          required: ["tariff"],
        },
      },
    },
  },
  { type: "evo_setup", description: "Who shares", schema: {} },
];

const resources = [
  { type: "source", name: "measured", value: { type: "evo_allocation" } },
  { type: "source", name: "elsewhere", value: { type: "evo_allocation", integration: { type: "integration", name: "other" } } },
  { type: "source", name: "forecast", value: { type: "evo_forecast" } },
  { type: "evo_setup", name: "community", value: {} },
  { type: "source", name: "matched", value: { type: "evo_volumes" } },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

/** A store whose integrations answer with *statuses*, one after the other, counting how often it is asked. */
function store(statuses: IntegrationStatus[] = []): { cofy: CofyStore; checks: () => number } {
  let checks = 0;
  const fetchStub = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const path = new URL((input instanceof Request ? input : new Request(input, init)).url).pathname;
    if (path.endsWith("/status")) return Promise.resolve(json(statuses[Math.min(checks++, statuses.length - 1)]));
    if (path.endsWith("/catalog/integrations")) return Promise.resolve(json(integrationCatalog));
    if (path.endsWith("/catalog/resources")) return Promise.resolve(json(resourceCatalog));
    if (path.endsWith("/integrations")) return Promise.resolve(json(integrations));
    if (path.endsWith("/me")) return Promise.resolve(json({ email: "a@b", name: null, system_admin: true, permissions: [] }));
    return Promise.resolve(json(resources));
  };
  return { cofy: new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" })), checks: () => checks };
}

async function mount<T extends CofyIntegrationStatus | CofyIntegrationOffers>(
  element: T,
  cofy: CofyStore,
  name = "evo",
): Promise<T> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);
  element.cofy = cofy;
  element.slug = "test";
  element.name = name;
  host.append(element);
  await settled(element);
  return element;
}

async function settled(element: HTMLElement & { updateComplete: Promise<boolean> }): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

/** The items of each card, by its type. */
function cardItems(element: CofyIntegrationOffers): Record<string, string[]> {
  const cards = element.shadowRoot!.querySelector("cofy-type-cards")!.shadowRoot!.querySelectorAll("cofy-type-card");
  const items: Record<string, string[]> = {};
  for (const card of Array.from(cards)) {
    items[card.getAttribute("data-type") ?? ""] = Array.from(
      card.shadowRoot!.querySelectorAll("li[data-key]"),
      (item) => item.getAttribute("data-key") ?? "",
    );
  }
  return items;
}

describe("cofy-integration-status", () => {
  beforeEach(() => document.body.replaceChildren());

  it("shows whether the integration works, and why not", async () => {
    const { cofy } = store([{ state: "failing", detail: "EvO refused the key." }]);
    const element = await mount(new CofyIntegrationStatus(), cofy);

    expect(element.shadowRoot!.querySelector("wa-badge")!.getAttribute("variant")).toBe("danger");
    expect(element.shadowRoot!.querySelector("wa-tooltip")!.textContent).toContain("EvO refused the key.");
  });

  it("checks again when asked", async () => {
    const { cofy, checks } = store([{ state: "failing", detail: "down" }, { state: "connected" }]);
    const element = await mount(new CofyIntegrationStatus(), cofy);

    element.shadowRoot!.querySelector("wa-button")!.dispatchEvent(new MouseEvent("click"));
    await settled(element);

    expect(checks()).toBe(2);
    expect(element.shadowRoot!.querySelector("wa-badge")!.getAttribute("variant")).toBe("success");
  });
});

describe("cofy-integration-offers", () => {
  beforeEach(() => document.body.replaceChildren());

  it("has a card for each thing the integration offers, with what reads from this integration", async () => {
    const element = await mount(new CofyIntegrationOffers(), store().cofy);

    expect(cardItems(element)).toEqual({
      evo_allocation: ["measured"],
      evo_forecast: ["forecast"],
      evo_setup: ["community"],
      evo_volumes: ["matched"],
      evo_costs: [],
    });
  });

  it("lists what names a second integration of the type on that one's page", async () => {
    const element = await mount(new CofyIntegrationOffers(), store().cofy, "other");

    expect(cardItems(element)).toEqual({ evo_allocation: ["elsewhere"], evo_forecast: [], evo_setup: [], evo_volumes: [], evo_costs: [] });
  });

  it("can't add what the community has nothing to compute from", async () => {
    const element = await mount(new CofyIntegrationOffers(), store().cofy);
    const cards = element.shadowRoot!.querySelector("cofy-type-cards")!.shadowRoot!.querySelectorAll("cofy-type-card");
    const disabled = Array.from(cards, (card) => [card.getAttribute("data-type"), card.entry.disabled === true]);

    expect(Object.fromEntries(disabled)).toMatchObject({ evo_volumes: false, evo_costs: true, evo_setup: false });
  });

  it("asks to add a source of a type, or community data of a kind", async () => {
    const element = await mount(new CofyIntegrationOffers(), store().cofy);
    const asked: unknown[] = [];
    element.addEventListener("resource-create", (event) => asked.push((event as CustomEvent).detail));
    const cards = element.shadowRoot!.querySelector("cofy-type-cards")!;

    for (const type of ["evo_forecast", "evo_setup"]) {
      cards.dispatchEvent(new CustomEvent("type-create", { detail: { type }, bubbles: true, composed: true }));
    }

    expect(asked).toEqual([
      { slug: "test", kind: "source", type: "evo_forecast" },
      { slug: "test", kind: "evo_setup", type: "" },
    ]);
  });
});
