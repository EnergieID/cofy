import { ProblemError, withProblem } from "../errors.js";

export interface CommunityApiOptions {
  /**
   * Where the community's API lives, such as `/communities/demo` - on the page's own origin when the
   * deployment serves the runner's APIs beside the console, as COFY's own does.
   */
  baseUrl: string;
  /**
   * The bearer token to send, asked for before every request so a renewed one is used; the community
   * token minted from the management API. None when it gives nothing.
   */
  accessToken?: () => string | undefined | Promise<string | undefined>;
  /** Called when the API turns a request away for want of a valid token (401), before the failure is thrown. */
  onUnauthenticated?: () => void;
  /** Overridable so tests and non-browser hosts can supply their own transport. */
  fetch?: typeof globalThis.fetch;
}

/**
 * One community's own API, called directly rather than through the management API's OpenAPI types:
 * a community's API is served per community and is not part of that document, so its few dispatch
 * endpoints are typed by hand in `./types.js`.
 *
 * As with the management API's client, failures are thrown as {@link ProblemError} carrying the
 * problem document the API returned.
 */
export class CommunityApi {
  private readonly baseUrl: string;
  private readonly accessToken?: () => string | undefined | Promise<string | undefined>;
  private readonly onUnauthenticated?: () => void;
  private readonly fetch: typeof globalThis.fetch;

  public constructor(options: CommunityApiOptions) {
    this.baseUrl = options.baseUrl.replace(/\/$/, "");
    this.accessToken = options.accessToken;
    this.onUnauthenticated = options.onUnauthenticated;
    this.fetch = options.fetch ?? globalThis.fetch.bind(globalThis);
  }

  /** A GET whose JSON answer is *T*; a failure is a {@link ProblemError}. */
  public async get<T>(path: string, query?: Record<string, string>): Promise<T> {
    return withProblem(async () => {
      const response = await this.request("GET", path, query);
      return (await response.json()) as T;
    });
  }

  /** A POST with a JSON *body*; the answer is *T*. */
  public async post<T>(path: string, body: unknown): Promise<T> {
    return withProblem(async () => {
      const response = await this.request("POST", path, undefined, body);
      return (await response.json()) as T;
    });
  }

  /** A DELETE, which answers 204 with no body. */
  public async delete(path: string): Promise<void> {
    await withProblem(() => this.request("DELETE", path));
  }

  /**
   * Open a streaming GET and hand back the response for the caller to read chunk by chunk: the live
   * feed's source. A failure - including 401 - is a {@link ProblemError}, thrown before the response is
   * returned only when it is not ok.
   */
  public async openStream(path: string): Promise<Response> {
    return withProblem(() => this.request("GET", path, undefined, undefined, true));
  }

  private async request(
    method: string,
    path: string,
    query?: Record<string, string>,
    body?: unknown,
    stream = false,
  ): Promise<Response> {
    const url = new URL(`${this.baseUrl}${path}`, windowOrGlobalOrigin());
    if (query !== undefined) {
      for (const [name, value] of Object.entries(query)) url.searchParams.set(name, value);
    }
    const headers = new Headers({ accept: stream ? "application/x-ndjson" : "application/json" });
    if (body !== undefined) headers.set("content-type", "application/json");
    const token = this.accessToken === undefined ? undefined : await this.accessToken();
    if (token !== undefined) headers.set("authorization", `Bearer ${token}`);
    const response = await this.fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      if (response.status === 401) this.onUnauthenticated?.();
      let parsed: unknown = null;
      try {
        parsed = await response.json();
      } catch {
        parsed = await response.text().catch(() => null);
      }
      throw ProblemError.from(response.status, parsed);
    }
    return response;
  }
}

/** The origin relative URLs resolve against: the page's in a browser, a named one in tests. */
function windowOrGlobalOrigin(): string {
  return typeof window === "undefined" ? "http://localhost" : window.location.origin;
}
