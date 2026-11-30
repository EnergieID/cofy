import { Cache } from "../core/cache.js";
import type { IntegrationStatus } from "../types.js";

/** Whether each integration works with its settings, checked against its outside system each time it is loaded. */
export class IntegrationStatusStore extends Cache<[slug: string, name: string], IntegrationStatus> {
  protected readonly path = "/management/communities/{slug}/integrations/{name}/status";

  /** The status of the integration *name* of *slug*, or `undefined` until it is checked - which reading it starts. */
  public get(slug: string, name: string): IntegrationStatus | undefined {
    return this.read(slug, name);
  }
}
