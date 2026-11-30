import { beforeEach, describe, expect, it } from "vitest";
import { ApiClient, CofyStore } from "@cofy/frontend-sdk";

import { CofyResourceCreate } from "../../src/components/resource/cofy-resource-create.js";
import { testI18n } from "../support/i18n.js";

const catalog = [
  {
    type: "source",
    description: "A timeseries source.",
    schema: {
      type: "object",
      properties: {
        value: {
          oneOf: [{ $ref: "#/$defs/Prices" }],
          discriminator: { propertyName: "type", mapping: { prices: "#/$defs/Prices" } },
        },
      },
      $defs: {
        Prices: {
          type: "object",
          properties: { integration: { type: "object", "x-integration": { type: "entsoe" } } },
        },
      },
    },
  },
];

async function mount(integration: string): Promise<CofyResourceCreate> {
  const fetchStub = (): Promise<Response> =>
    Promise.resolve(new Response(JSON.stringify(catalog), { headers: { "content-type": "application/json" } }));
  const element = Object.assign(new CofyResourceCreate(), { slug: "test", kind: "source", held: "prices", integration });
  element.i18n = testI18n();
  element.cofy = new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
  document.body.append(element);
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  return element;
}

function value(element: CofyResourceCreate): Record<string, unknown> {
  return (element.shadowRoot!.querySelector("cofy-module-form")!.value as Record<string, unknown>)["value"] as Record<string, unknown>;
}

describe("cofy-resource-create", () => {
  beforeEach(() => document.body.replaceChildren());

  it("starts a source on the integration it is added from", async () => {
    expect(value(await mount("prod"))["integration"]).toEqual({ type: "integration", name: "prod" });
  });

  it("leaves the integration out for the one named after its type", async () => {
    for (const integration of ["", "entsoe"]) {
      document.body.replaceChildren();
      expect(value(await mount(integration))).not.toHaveProperty("integration");
    }
  });
});
