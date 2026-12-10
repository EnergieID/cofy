import { describe, expect, it, vi } from "vitest";

import { SessionStore } from "../../src/stores/session-store.js";
import type { OidcSession } from "../../src/auth/oidc-session.js";
import { stubbedApi } from "../support/api.js";

const me = {
  email: "ann@example.com",
  name: "Ann",
  system_admin: false,
  permissions: [
    { slug: null, permissions: [{ action: "read" as const, subject: "community" as const }] },
    {
      slug: "demo",
      permissions: [
        { action: "read" as const, subject: "community" as const },
        { action: "read" as const, subject: "grants" as const },
      ],
    },
  ],
};

describe("SessionStore", () => {
  it("loads who is logged in", async () => {
    const { api, calls } = stubbedApi(() => ({ body: me }));
    const store = new SessionStore(api);

    await store.fetch();

    expect(store.get()).toEqual(me);
    expect(calls[0]!.path).toBe("/auth/me");
  });

  it("keeps the failure when nobody is logged in", async () => {
    const { api } = stubbedApi(() => ({ status: 401, body: { status: 401, code: "not-authenticated" } }));
    const store = new SessionStore(api);

    await store.fetch().catch(() => {});

    expect(store.get()).toBeUndefined();
    expect(store.error()?.status).toBe(401);
  });

  it("asks again who is logged in once invalidated", async () => {
    const { api, calls } = stubbedApi(() => ({ body: me }));
    const store = new SessionStore(api);
    await store.fetch();

    store.invalidate();
    store.get();
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(calls).toHaveLength(2);
  });

  it("logs in at the identity provider", () => {
    const { api } = stubbedApi(() => undefined);
    const login = vi.fn(async () => {});
    const oidc = { login } as unknown as OidcSession;

    new SessionStore(api, oidc).login();

    expect(login).toHaveBeenCalledOnce();
  });

  it("logs out at the identity provider", () => {
    const { api } = stubbedApi(() => undefined);
    const logout = vi.fn(async () => {});
    const oidc = { logout } as unknown as OidcSession;

    new SessionStore(api, oidc).logout();

    expect(logout).toHaveBeenCalledOnce();
  });

  it("does nothing without a login of its own, as when a host brings the token", () => {
    const { api } = stubbedApi(() => undefined);

    new SessionStore(api).login();
    new SessionStore(api).logout();
  });

  it("answers whether an action on a subject is allowed in a community", async () => {
    const { api } = stubbedApi(() => ({ body: me }));
    const store = new SessionStore(api);
    await store.fetch();

    expect(store.can("read", "grants", "demo")).toBe(true);
    expect(store.can("update", "grants", "demo")).toBe(false);
    expect(store.can("read", "grants", "elsewhere")).toBe(false);
  });

  it("answers for outside any one community under a null slug", async () => {
    const { api } = stubbedApi(() => ({ body: me }));
    const store = new SessionStore(api);
    await store.fetch();

    expect(store.can("read", "community", null)).toBe(true);
    expect(store.can("create", "community", null)).toBe(false);
  });

  it("allows nothing before anyone is known to be logged in", () => {
    const { api } = stubbedApi(() => ({ body: me }));

    expect(new SessionStore(api).can("read", "community", null)).toBe(false);
  });
});
