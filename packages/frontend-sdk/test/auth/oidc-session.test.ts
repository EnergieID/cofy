import { beforeEach, describe, expect, it, vi } from "vitest";

const signinRedirectCallback = vi.fn(async () => {});
const removeUser = vi.fn(async () => {});
const managerOptions: unknown[] = [];

vi.mock("oidc-client-ts", () => ({
  // A plain function, so `new UserManager(...)` works.
  UserManager: function (this: unknown, options: unknown): object {
    managerOptions.push(options);
    return {
      signinRedirectCallback,
      removeUser,
      getUser: vi.fn((): Promise<null> => Promise.resolve(null)),
      signinRedirect: vi.fn((): Promise<void> => Promise.resolve()),
      signoutRedirect: vi.fn((): Promise<void> => Promise.resolve()),
    };
  },
}));

import { OidcSession } from "../../src/auth/oidc-session.js";

const PROVIDER = { oidc_authority: "https://identity.example", oidc_client_id: "cofy-console" };

let fetched: string[] = [];

beforeEach(() => {
  fetched = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL): Promise<Response> => {
      fetched.push(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
      return Promise.resolve(Response.json(PROVIDER));
    }),
  );
  managerOptions.length = 0;
  signinRedirectCallback.mockClear();
  removeUser.mockClear();
  replaceState = vi.fn();
  vi.stubGlobal("window", { location: { origin: "http://localhost:3000" }, history: { replaceState } });
});

let replaceState: ReturnType<typeof vi.fn>;

/** A location on the login callback address, as the provider sent the browser back to. */
function callbackLocation(): Location {
  return {
    href: "http://localhost:3000/console/auth/callback?code=abc&state=xyz",
    origin: "http://localhost:3000",
    search: "?code=abc&state=xyz",
  } as Location;
}

describe("OidcSession.create", () => {
  it("asks the page's own origin for the API's login config, also on the deep callback address", async () => {
    await OidcSession.create({}, callbackLocation());

    expect(fetched).toEqual(["http://localhost:3000/auth/config"]);
    expect(managerOptions[0]).toMatchObject({
      authority: PROVIDER.oidc_authority,
      client_id: PROVIDER.oidc_client_id,
      redirect_uri: "http://localhost:3000/auth/callback",
    });
  });

  it("asks the API under its path when one is given", async () => {
    await OidcSession.create({ apiPath: "https://api.example/cofy" }, callbackLocation());

    expect(fetched).toEqual(["https://api.example/cofy/auth/config"]);
  });

  it("finishes a login the provider just sent back, and cleans the address", async () => {
    await OidcSession.create({}, callbackLocation());

    expect(signinRedirectCallback).toHaveBeenCalled();
    expect(replaceState).toHaveBeenCalledWith(null, "", "http://localhost:3000");
  });

  it("leaves no login when the provider sent back an error, and cleans the address", async () => {
    const error = { href: "http://localhost:3000/console/auth/callback?error=access_denied", origin: "http://localhost:3000", search: "?error=access_denied" } as Location;
    await OidcSession.create({}, error);

    expect(removeUser).toHaveBeenCalled();
    expect(signinRedirectCallback).not.toHaveBeenCalled();
    expect(replaceState).toHaveBeenCalledWith(null, "", "http://localhost:3000");
  });
});
