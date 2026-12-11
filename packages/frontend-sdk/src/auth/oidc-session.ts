import { UserManager } from "oidc-client-ts";

/** Where browsers log in, as the management API's `/auth/config` reports it: both values are public. */
export interface OidcProvider {
  oidc_authority: string;
  oidc_client_id: string;
}

/** The login configuration of the management API at *baseUrl* (the page's own origin when empty). */
export async function fetchOidcProvider(baseUrl: string, fetchFn: typeof globalThis.fetch = globalThis.fetch): Promise<OidcProvider> {
  const base = baseUrl === "" ? window.location.href : baseUrl.endsWith("/") ? baseUrl : `${baseUrl}/`;
  const response = await fetchFn(new URL("auth/config", base).href);
  if (!response.ok) throw new Error(`The management API's login config could not be read (${response.status})`);
  return (await response.json()) as OidcProvider;
}

export interface OidcSessionOptions {
  /** The identity provider's issuer URL, where its discovery document lives. */
  authority: string;
  /** The public client's id at the provider, one that requires PKCE and allows the refresh token grant. */
  clientId: string;
  /**
   * Where the provider sends the browser back after a login; the page the console is on, with `auth/callback`
   * appended, by default.
   */
  redirectUri?: string;
  /** The scopes asked for; `openid profile email` by default. */
  scope?: string;
}

/**
 * A login at the identity provider, done by the browser itself: the authorization code flow with PKCE, as a public
 * client. The PKCE state and the tokens live in `sessionStorage`, the one store that survives the redirect to the
 * provider and back - scoped to the tab, and no more readable to a script on the page than memory would be.
 *
 * The management API takes the access token as a bearer; there is no session cookie anywhere.
 */
export class OidcSession {
  private readonly manager: UserManager;

  private constructor(manager: UserManager) {
    this.manager = manager;
  }

  /**
   * The session for *options*, finishing the login first when the provider has just sent the browser back to
   * *redirectUri* with a code.
   */
  public static async create(options: OidcSessionOptions, location: Location = window.location): Promise<OidcSession> {
    const redirectUri = options.redirectUri ?? new URL("auth/callback", location.href).href;
    const manager = new UserManager({
      authority: options.authority,
      client_id: options.clientId,
      redirect_uri: redirectUri,
      response_type: "code",
      scope: options.scope ?? "openid profile email",
      automaticSilentRenew: true,
    });
    const response = new URLSearchParams(location.search);
    if (response.has("code") || response.has("error")) {
      // The answer was single-use; the address is the page the console lives on again. A callback that can't be
      // finished leaves no login, and the console's first 401 starts a fresh one.
      const backTo = redirectUri.endsWith("/auth/callback") ? redirectUri.slice(0, -"/auth/callback".length) : redirectUri;
      try {
        if (response.has("code")) await manager.signinRedirectCallback();
        else await manager.removeUser();
      } catch {
        await manager.removeUser();
      } finally {
        window.history.replaceState(null, "", backTo);
      }
    }
    return new OidcSession(manager);
  }

  /** The access token to send as a bearer, or nothing when there is no login or it has expired. */
  public async accessToken(): Promise<string | undefined> {
    const user = await this.manager.getUser();
    return user !== null && !user.expired ? user.access_token : undefined;
  }

  /** Log in, sending the browser to the identity provider to come back to the redirect URI. */
  public async login(): Promise<void> {
    await this.manager.signinRedirect();
  }

  /** Log out at the identity provider, which ends its session too. */
  public async logout(): Promise<void> {
    await this.manager.signoutRedirect();
  }
}
