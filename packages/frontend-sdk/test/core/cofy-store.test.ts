import { describe, expect, it, vi } from "vitest";

import { OidcSession } from "../../src/auth/oidc-session.js";
import { CofyStore } from "../../src/core/cofy-store.js";
import { ORIGIN, stubbedApi } from "../support/api.js";
import { stubFetch, type Call, type StubResponse } from "../support/stub-fetch.js";

const billing = { type: "billing", name: "default" };
const live = { state: "live", revision: 1, running_revision: 1 };
const me = { email: "ann@example.com", name: "Ann", system_admin: false, permissions: [] };
const availability = { group: "module", type: "billing", description: "Billing", default: true, exceptions: [] };
const community = { slug: "test", title: "Test", module_count: 0, revision: 1, api_url: "http://localhost/test/" };

/** Answers every request the way the API would, for a community "test". */
function answer(call: Call): StubResponse {
  if (call.method === "DELETE") return { status: 204 };
  if (call.path.endsWith("/allowed-types/source/entsoe_day_ahead") && call.path.startsWith("/management/communities/")) {
    return { body: { group: "source", type: "entsoe_day_ahead", description: "", allowed: false } };
  }
  if (/^\/management\/allowed-/.test(call.path)) return { body: call.method === "GET" ? [availability] : availability };
  if (call.path === "/auth/me") return { body: me };
  if (call.path.endsWith("/status")) return { body: live };
  if (call.path === "/management/communities") return { body: call.method === "GET" ? [community] : community };
  if (call.path === "/management/communities/test") return { body: community };
  if (call.path.endsWith("/grants")) return { body: { email: "bob@example.com", role: "community_admin", bound: false } };
  if (call.path.includes("/secrets")) return { body: call.method === "GET" ? [] : { name: "key", description: null } };
  if (call.path.includes("/resources")) return { body: call.method === "GET" ? [] : { type: "source", name: "s", value: {} } };
  return { body: call.method === "GET" ? [billing] : billing };
}

function cofy(): { store: CofyStore; calls: Call[] } {
  const { api, calls } = stubbedApi(answer);
  return { store: new CofyStore(api), calls };
}

/** The requests made since *from*, as `METHOD path`. */
function requestsSince(calls: Call[], from: number): string[] {
  return calls.slice(from).map((call) => `${call.method} ${call.path}`);
}

/** Let background fetches settle. */
async function flush(): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve, 0));
}

describe("CofyStore", () => {
  it("logs in at the provider the API's login config reports when created from the API's path", async () => {
    const login = vi.fn(async () => {});
    const create = vi.spyOn(OidcSession, "create").mockResolvedValue({
      accessToken: () => Promise.resolve("the-logins-token"),
      login,
      logout: vi.fn(async () => {}),
    } as unknown as OidcSession);
    const { fetch, calls } = stubFetch(answer);
    vi.stubGlobal("fetch", fetch);

    const store = await CofyStore.create({ apiPath: ORIGIN, redirectUri: `${ORIGIN}/auth/callback` });

    expect(create).toHaveBeenCalledWith({ apiPath: ORIGIN, redirectUri: `${ORIGIN}/auth/callback` });
    await store.session.fetch();
    expect(calls[0]?.path).toBe("/auth/me");
    expect(calls[0]?.headers["authorization"]).toBe("Bearer the-logins-token");
    create.mockRestore();
  });

  it.each([
    ["a module", (store: CofyStore): Promise<unknown> => store.modules.replace("test", billing, billing)],
    [
      "a resource",
      (store: CofyStore): Promise<unknown> => store.resources.create("test", { type: "source", name: "s", value: {} }),
    ],
    ["an integration", (store: CofyStore): Promise<unknown> => store.integrations.delete("test", "entsoe")],
    ["a token", (store: CofyStore): Promise<unknown> => store.tokens.delete("test", "app")],
    ["its settings", (store: CofyStore): Promise<unknown> => store.communities.replace("test", { title: "Renamed" })],
  ])("makes a community's status out of date on a write to %s", async (_, write) => {
    const { store, calls } = cofy();
    await store.status.fetch("test");

    await write(store);
    const from = calls.length;
    store.status.get("test");
    await flush();

    expect(requestsSince(calls, from)).toEqual(["GET /management/communities/test/status"]);
  });

  it("recounts the communities' modules when one is created or deleted, not when it is replaced", async () => {
    const { store, calls } = cofy();
    await store.communities.fetch();

    await store.modules.replace("test", billing, billing);
    let from = calls.length;
    store.communities.all();
    await flush();
    expect(requestsSince(calls, from)).toEqual([]);

    await store.modules.delete("test", billing);
    from = calls.length;
    store.communities.all();
    await flush();
    expect(requestsSince(calls, from)).toEqual(["GET /management/communities"]);
  });

  it.each([
    [
      "given",
      (store: CofyStore): Promise<unknown> =>
        store.grants.create("test", { email: "bob@example.com", role: "community_admin" }),
      ["GET /auth/me"],
    ],
    [
      "revoked",
      (store: CofyStore): Promise<unknown> => store.grants.delete("test", "bob@example.com"),
      ["GET /auth/me", "GET /management/communities"],
    ],
  ])("makes who is logged in out of date when a grant is %s, and the communities they see when revoked", async (_, write, expected) => {
    // The grant may be their own.
    const { store, calls } = cofy();
    await Promise.all([store.session.fetch(), store.communities.fetch()]);

    await write(store);
    const from = calls.length;
    store.session.get();
    store.communities.all();
    await flush();

    expect(requestsSince(calls, from)).toEqual(expected);
  });

  it("makes everything about a community out of date when a grant to it is revoked, which may be their own", async () => {
    const { store, calls } = cofy();
    await Promise.all([store.modules.fetch("test"), store.integrations.fetch("test"), store.modules.fetch("other")]);

    await store.grants.delete("test", "bob@example.com");
    const from = calls.length;
    store.modules.all("test");
    store.integrations.all("test");
    store.modules.all("other");
    await flush();

    expect(requestsSince(calls, from)).toEqual([
      "GET /management/communities/test/modules",
      "GET /management/communities/test/integrations",
    ]);
  });

  it("makes who is logged in out of date after creating a community, since it reports permissions per community", async () => {
    const { store, calls } = cofy();
    await store.session.fetch();

    await store.communities.create({ slug: "test", title: "Test" });
    const from = calls.length;
    store.session.get();
    await flush();

    expect(requestsSince(calls, from)).toEqual(["GET /auth/me"]);
  });

  it("forgets everything about a deleted community", async () => {
    const { store } = cofy();
    await Promise.all([store.modules.fetch("test"), store.status.fetch("test"), store.modules.fetch("other")]);

    await store.communities.delete("test");

    expect(store.modules.all("test")).toBeUndefined();
    expect(store.status.get("test")).toBeUndefined();
    expect(store.modules.all("other")).toEqual([billing]);
  });

  it("makes what every community may configure out of date when a type's availability changes", async () => {
    const { store, calls } = cofy();
    await Promise.all([
      store.moduleCatalog.fetch("test"),
      store.moduleCatalog.fetch("other"),
      store.resourceCatalog.fetch("test"),
    ]);

    await store.typeAvailability.replace({ group: "source", type: "entsoe_day_ahead" }, { default: false });
    const from = calls.length;
    store.moduleCatalog.all("test");
    store.moduleCatalog.all("other");
    store.resourceCatalog.all("test");
    await flush();

    expect(requestsSince(calls, from)).toEqual([
      "GET /management/communities/test/catalog/modules",
      "GET /management/communities/other/catalog/modules",
      "GET /management/communities/test/catalog/resources",
    ]);
  });

  it("makes the availability of every type out of date when a community is deleted", async () => {
    const { store, calls } = cofy();
    await store.typeAvailability.fetch();

    await store.communities.delete("test");
    const from = calls.length;
    store.typeAvailability.all();
    await flush();

    expect(requestsSince(calls, from)).toEqual(["GET /management/allowed-types"]);
  });

  it("makes what one community may configure, and every type's availability, out of date when a type is allowed to it", async () => {
    const { store, calls } = cofy();
    await Promise.all([
      store.moduleCatalog.fetch("test"),
      store.moduleCatalog.fetch("other"),
      store.resourceCatalog.fetch("test"),
      store.typeAvailability.fetch(),
    ]);

    await store.communityTypeAvailability.setAllowed("test", { group: "source", type: "entsoe_day_ahead" }, false);
    const from = calls.length;
    store.moduleCatalog.all("test");
    store.moduleCatalog.all("other");
    store.resourceCatalog.all("test");
    store.typeAvailability.all();
    await flush();

    expect(requestsSince(calls, from)).toEqual([
      "GET /management/communities/test/catalog/modules",
      "GET /management/communities/test/catalog/resources",
      "GET /management/allowed-types",
    ]);
  });
});
