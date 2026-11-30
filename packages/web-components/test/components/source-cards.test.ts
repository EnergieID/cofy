import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore } from "@cofy/frontend-sdk";

import { CofySourceCards } from "../../src/components/resource/cofy-source-cards.js";
import { i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

const resourceCatalog = [
  {
    type: "source",
    description: "A source",
    schema: {
      properties: {
        value: {
          oneOf: [{ $ref: "#/$defs/Prices" }, { $ref: "#/$defs/Directive" }, { $ref: "#/$defs/Simultaneity" }],
          discriminator: {
            propertyName: "type",
            mapping: { prices: "#/$defs/Prices", directive: "#/$defs/Directive", simultaneity: "#/$defs/Simultaneity" },
          },
        },
      },
      $defs: {
        Prices: {
          type: "object",
          properties: { integration: { type: "object", "x-integration": { type: "entsoe" } } },
        },
        Directive: { type: "object", properties: { source: { type: "number" } }, required: ["source"] },
        Simultaneity: { type: "object", properties: { balances: { not: {} } }, required: ["balances"] },
      },
    },
  },
];

const resources = [
  { type: "source", name: "day_ahead", value: { type: "prices" } },
  { type: "source", name: "steps", value: { type: "directive" } },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

function store(): CofyStore {
  const fetchStub = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const path = new URL((input instanceof Request ? input : new Request(input, init)).url).pathname;
    if (path.endsWith("/catalog/resources")) return Promise.resolve(json(resourceCatalog));
    if (path.endsWith("/me")) return Promise.resolve(json({ email: "a@b", name: null, system_admin: true, permissions: [] }));
    return Promise.resolve(json(resources));
  };
  return new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
}

async function settled(element: HTMLElement & { updateComplete: Promise<boolean> }): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

describe("cofy-source-cards", () => {
  beforeEach(() => document.body.replaceChildren());

  it("leaves what an integration offers to its page, and puts last what can't be computed", async () => {
    const host = document.createElement("div");
    new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
    document.body.append(host);
    const element = Object.assign(new CofySourceCards(), { cofy: store(), slug: "test" });
    host.append(element);
    await settled(element);

    const cards = Array.from(
      element.shadowRoot!.querySelector("cofy-type-cards")!.shadowRoot!.querySelectorAll("cofy-type-card"),
      (card) => [card.getAttribute("data-type"), card.entry.disabled === true],
    );

    expect(cards).toEqual([
      ["directive", false],
      ["simultaneity", true],
    ]);
  });
});
