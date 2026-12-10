import type { ApiClient } from "../api-client.js";
import type { OidcSession } from "../auth/oidc-session.js";
import { Cache } from "../core/cache.js";
import type { Action, Me, Subject } from "../types.js";

/**
 * Who is logged in and what they may do, and logging in and out.
 *
 * The login is at the identity provider, done by the browser itself with PKCE: the access token it gets is sent as
 * a bearer with every request, and there is no cookie anywhere.
 */
export class SessionStore extends Cache<[], Me> {
  protected readonly path = "/auth/me";

  private readonly oidc?: OidcSession;

  public constructor(api: ApiClient, oidc?: OidcSession) {
    super(api);
    this.oidc = oidc;
  }

  /**
   * The person logged in, or `undefined` until that is known - which reading it starts.
   *
   * Without a login it stays `undefined`, with a 401 as its {@link error}: the client's
   * unauthenticated hook has already started logging in.
   */
  public get(): Me | undefined {
    return this.read();
  }

  /**
   * Whether the person logged in may do *action* to *subject* in community *slug*, or outside any
   * one community - listing or creating communities - when it is `null`.
   *
   * Only decides what to show: the API checks every request itself.
   */
  public can(action: Action, subject: Subject, slug: string | null): boolean {
    const granted = this.get()?.permissions.find((entry) => entry.slug === slug)?.permissions ?? [];
    return granted.some((permission) => permission.action === action && permission.subject === subject);
  }

  /** Log in at the identity provider, coming back to the page shown now. */
  public login(): void {
    void this.oidc?.login();
  }

  /** Log out, here and at the identity provider. */
  public logout(): void {
    void this.oidc?.logout();
  }

}
