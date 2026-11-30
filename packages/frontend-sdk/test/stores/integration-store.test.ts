import { describe, expect, it } from "vitest";

import { IntegrationStore } from "../../src/stores/integration-store.js";
import { stubbedApi } from "../support/api.js";

const entsoe = { type: "entsoe", api_key: {} };
const other = { type: "entsoe", name: "other", api_key: {} };
const demo = { type: "demo" };

describe("IntegrationStore", () => {
  it("identifies an integration by its name, or its type when it has none", async () => {
    const { api, calls } = stubbedApi(() => ({ body: [entsoe, other, demo] }));
    const store = new IntegrationStore(api);

    await store.fetch("test");

    expect(store.get("test", "entsoe")).toEqual(entsoe);
    expect(store.get("test", "other")).toEqual(other);
    expect(calls[0]!.path).toBe("/management/communities/test/integrations");
  });

  it("lists the integrations of one type", async () => {
    const { api } = stubbedApi(() => ({ body: [entsoe, other, demo] }));
    const store = new IntegrationStore(api);
    await store.fetch("test");

    expect(store.ofType("test", "entsoe")).toEqual([entsoe, other]);
  });

  it("replaces an integration at the path of its name", async () => {
    const { api, calls } = stubbedApi((call) => (call.method === "GET" ? { body: [other] } : { body: other }));
    const store = new IntegrationStore(api);
    await store.fetch("test");

    await store.replace("test", "other", { ...other, api_key: { value: "new" } });

    expect(calls[1]).toMatchObject({ method: "PUT", path: "/management/communities/test/integrations/other" });
  });
});
