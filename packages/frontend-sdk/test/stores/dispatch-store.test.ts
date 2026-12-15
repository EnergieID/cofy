import { describe, expect, it } from "vitest";

import { CommunityApi } from "../../src/community/client.js";
import { DispatchStore } from "../../src/stores/dispatch-store.js";
import type { ModuleStore } from "../../src/stores/module-store.js";
import { ORIGIN, stubbedApi } from "../support/api.js";
import { stubFetch } from "../support/stub-fetch.js";

/** A store whose community API answers from *handler*, with a fixed bearer, and whose modules list has the dispatch module *name*. */
interface StoreWith {
  store: DispatchStore;
  calls: ReturnType<typeof stubFetch>["calls"];
}

function storeWith(handler: Parameters<typeof stubFetch>[0], dispatchName: string | null = "main"): StoreWith {
  const { fetch, calls } = stubFetch(handler);
  const communityApi = (slug: string): CommunityApi =>
    new CommunityApi({ baseUrl: `${ORIGIN}/communities/${slug}`, accessToken: (): string => "community-token", fetch });
  const modules = {
    all: () => (dispatchName === null ? [{ type: "timeseries", name: "default" }] : [{ type: "dispatch", name: dispatchName }]),
  } as unknown as ModuleStore;
  return { store: new DispatchStore(communityApi, modules), calls };
}

describe("DispatchStore", () => {
  it("reads the overrides from the dispatch module's path, with the bearer", async () => {
    const { store, calls } = storeWith(() => ({ body: [] }));
    await store.overrides("demo");
    expect(calls[0]).toMatchObject({
      method: "GET",
      path: "/communities/demo/dispatch/main/v1/overrides",
      headers: { authorization: "Bearer community-token" },
    });
  });

  it("filters overrides by state", async () => {
    const { store, calls } = storeWith(() => ({ body: [] }));
    await store.overrides("demo", "active");
    expect(calls[0]!.path).toBe("/communities/demo/dispatch/main/v1/overrides");
    expect(new URL(calls[0]!.url).searchParams.get("state")).toBe("active");
  });

  it("requests and cancels an override", async () => {
    const override = { id: "abc", state: "requested" };
    const { store, calls } = storeWith((call): { status: number; body?: unknown } => (call.method === "POST" ? { status: 201, body: override } : { status: 204 }));
    const request = {
      scope: { kind: "asset", name: "pv-1" },
      reason: "test",
      end_at: "2026-12-15T13:00:00Z",
    } as const;
    const created = await store.requestOverride("demo", request);
    expect(created).toEqual(override);
    expect(calls[0]).toMatchObject({ method: "POST", path: "/communities/demo/dispatch/main/v1/overrides", body: request });

    await store.cancelOverride("demo", "abc");
    expect(calls[1]).toMatchObject({ method: "DELETE", path: "/communities/demo/dispatch/main/v1/overrides/abc" });
  });

  it("reads the decisions with since, group and limit as query parameters", async () => {
    const { store, calls } = storeWith(() => ({ body: [] }));
    await store.decisions("demo", { since: "2026-12-15T00:00:00Z", group: "pv", limit: 50 });
    const url = new URL(calls[0]!.url);
    expect(url.pathname).toBe("/communities/demo/dispatch/main/v1/decisions");
    expect(Object.fromEntries(url.searchParams)).toEqual({
      since: "2026-12-15T00:00:00Z",
      group: "pv",
      limit: "50",
    });
  });

  it("falls back to the default module name until the modules are loaded", async () => {
    const { store, calls } = storeWith(() => ({ body: [] }), null);
    await store.overrides("demo");
    expect(calls[0]!.path).toBe("/communities/demo/dispatch/default/v1/overrides");
  });

  it("keeps one live feed per slug and stops it on forget", () => {
    const { store } = storeWith((): { body: string } => ({ body: "[]" }));
    const feed = store.twins("demo");
    expect(store.twins("demo")).toBe(feed);
    expect(store.twins("other")).not.toBe(feed);
    feed.start();
    store.forget("demo");
    expect(feed.connected).toBe(false);
  });

  it("turns a failed answer into a ProblemError", async () => {
    const { store } = storeWith(() => ({ status: 403, body: { title: "Forbidden", status: 403, detail: "no" } }));
    await expect(store.overrides("demo")).rejects.toMatchObject({ name: "ProblemError", status: 403 });
  });
});

describe("CofyStore community tokens", () => {
  it("mints once and reuses until near expiry", async () => {
    const { api, calls } = stubbedApi((call) =>
      call.method === "POST"
        ? { body: { token: "cot1.abc", expires_at: new Date(Date.now() + 5 * 60_000).toISOString() } }
        : { status: 404 },
    );
    const { CofyStore } = await import("../../src/core/cofy-store.js");
    const store = new CofyStore(api);
    expect(await store.communityToken("demo")).toBe("cot1.abc");
    expect(await store.communityToken("demo")).toBe("cot1.abc");
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(1);
    expect(calls[0]).toMatchObject({ method: "POST", path: "/management/communities/demo/token" });
  });

  it("mints again when the cached token is within the refresh margin of expiring", async () => {
    let n = 0;
    const { api, calls } = stubbedApi((call) =>
      call.method === "POST"
        ? { body: { token: `t${++n}`, expires_at: new Date(Date.now() + 10_000).toISOString() } }
        : { status: 404 },
    );
    const { CofyStore } = await import("../../src/core/cofy-store.js");
    const store = new CofyStore(api);
    expect(await store.communityToken("demo")).toBe("t1");
    expect(await store.communityToken("demo")).toBe("t2");
    expect(calls.filter((call) => call.method === "POST")).toHaveLength(2);
  });

  it("points the community API at /communities/<slug> on the same origin by default", async () => {
    const { api, calls } = stubbedApi((call): { body: unknown } =>
      call.path.startsWith("/management") ? { body: { token: "cot1.x", expires_at: new Date(Date.now() + 60_000).toISOString() } } : { body: [] },
    );
    const { CofyStore } = await import("../../src/core/cofy-store.js");
    const store = new CofyStore(api);
    await store.communityApi("demo").get("/health");
    const communityCall = calls.find((call) => call.path.startsWith("/communities"));
    expect(communityCall).toMatchObject({
      method: "GET",
      path: "/communities/demo/health",
      headers: { authorization: "Bearer cot1.x" },
    });
  });
});
