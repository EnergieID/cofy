import { Collection } from "../core/collection.js";
import { integrationName, type IntegrationSettings } from "../types.js";

/** The integrations of each community, identified by the name they are referred to by. */
export class IntegrationStore extends Collection<[slug: string], IntegrationSettings, string, IntegrationSettings> {
  protected readonly path = "/management/communities/{slug}/integrations";
  protected readonly itemPath = "/management/communities/{slug}/integrations/{name}";

  /** The integrations of *slug* of *type*, for picking one. */
  public ofType(slug: string, type: string): IntegrationSettings[] {
    return (this.all(slug) ?? []).filter((integration) => integration.type === type);
  }

  protected idOf(integration: IntegrationSettings): string {
    return integrationName(integration);
  }
}
