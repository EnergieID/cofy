import { StateMap } from "@dodona/lit-state";

import type { CommunityApi } from "../community/client.js";
import type { Decision, Override, OverrideRequest, Twin } from "../community/types.js";
import { LiveFeed } from "../core/live-feed.js";
import type { ModuleStore } from "./module-store.js";

/** The dispatch module's routes on one community's API, at `/dispatch/{name}/v1`. */
export class DispatchStore {
  private readonly communityApi: (slug: string) => CommunityApi;
  private readonly modules: ModuleStore;
  private readonly feeds = new StateMap<string, LiveFeed<Twin>>();

  public constructor(communityApi: (slug: string) => CommunityApi, modules: ModuleStore) {
    this.communityApi = communityApi;
    this.modules = modules;
  }

  /**
   * The community's live twins: a feed per slug, created on first ask, started and stopped by the page
   * showing it. What it holds is `undefined` until the first snapshot arrives.
   */
  public twins(slug: string): LiveFeed<Twin> {
    let feed = this.feeds.get(slug);
    if (feed === undefined) {
      feed = new LiveFeed<Twin>({
        open: (): Promise<Response> => this.communityApi(slug).openStream(`${this.base(slug)}/live`),
        parse: (line: string): Twin[] => JSON.parse(line) as Twin[],
      });
      this.feeds.set(slug, feed);
    }
    return feed;
  }

  /** The overrides, all of them or one state's. */
  public overrides(slug: string, state?: Override["state"]): Promise<Override[]> {
    return this.communityApi(slug).get<Override[]>(`${this.base(slug)}/overrides`, state ? { state } : undefined);
  }

  /** Request an override; the dispatcher decides it (active or rejected, with a reason). */
  public requestOverride(slug: string, request: OverrideRequest): Promise<Override> {
    return this.communityApi(slug).post<Override>(`${this.base(slug)}/overrides`, request);
  }

  /** Cancel a requested or active override. */
  public cancelOverride(slug: string, id: string): Promise<void> {
    return this.communityApi(slug).delete(`${this.base(slug)}/overrides/${encodeURIComponent(id)}`);
  }

  /** The decisions the dispatcher recorded, newest last, optionally from one moment or one group. */
  public decisions(slug: string, query?: { since?: string; group?: string; limit?: number }): Promise<Decision[]> {
    const params: Record<string, string> = {};
    if (query?.since !== undefined) params.since = query.since;
    if (query?.group !== undefined) params.group = query.group;
    if (query?.limit !== undefined) params.limit = String(query.limit);
    return this.communityApi(slug).get<Decision[]>(`${this.base(slug)}/decisions`, params);
  }

  /** Stop and drop the live feed of *slug*, a community that no longer exists. */
  public forget(slug: string): void {
    this.feeds.get(slug)?.stop();
    this.feeds.delete(slug);
  }

  /** The dispatch module's path on the community's API; `default` until the modules are loaded. */
  private base(slug: string): string {
    const name = this.modules.all(slug)?.find((module) => module.type === "dispatch")?.name ?? "default";
    return `/dispatch/${encodeURIComponent(name)}/v1`;
  }
}
