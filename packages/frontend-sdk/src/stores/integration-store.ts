import type { ApiClient } from "../api-client.js";
import { Collection, type Change } from "../core/collection.js";
import { withProblem } from "../errors.js";
import { integrationName, type IntegrationSettings, type ResourceSettings } from "../types.js";

/** The integrations of each community, identified by the name they are referred to by. */
export class IntegrationStore extends Collection<[slug: string], IntegrationSettings, string, IntegrationSettings> {
  protected readonly path = "/management/communities/{slug}/integrations";
  protected readonly itemPath = "/management/communities/{slug}/integrations/{name}";

  /** Called after templates were added as resources, so what holds resources can invalidate. */
  private readonly onResourcesAdded?: (slug: string) => void;

  public constructor(
    api: ApiClient,
    onChange?: (change: Change<[slug: string], string>) => void,
    onResourcesAdded?: (slug: string) => void,
  ) {
    super(api, onChange);
    this.onResourcesAdded = onResourcesAdded;
  }

  /** The integrations of *slug* of *type*, for picking one. */
  public ofType(slug: string, type: string): IntegrationSettings[] {
    return (this.all(slug) ?? []).filter((integration) => integration.type === type);
  }

  protected idOf(integration: IntegrationSettings): string {
    return integrationName(integration);
  }

  /**
   * Add the resources the integration's type provides as templates, stored as real resources.
   * *templates* names the ones to add; omitted, every one not already there.
   */
  public async addResources(slug: string, name: string, templates?: string[]): Promise<ResourceSettings[]> {
    const created = await withProblem(() =>
      this.api.POST("/management/communities/{slug}/integrations/{name}/resources", {
        params: { path: { slug, name } },
        body: templates === undefined ? {} : { templates },
      }),
    );
    this.onResourcesAdded?.(slug);
    return created;
  }

  /** Delete the integration; *cascade* also deletes the resources and modules that would be left dangling. */
  public override async delete(slug: string, name: string, options: { cascade?: boolean } = {}): Promise<void> {
    await withProblem(() =>
      this.api.DELETE(this.itemPath, {
        params: { path: { slug, name }, query: options.cascade ? { cascade: true } : {} },
      }),
    );
    this.update([slug], (items) => items.filter((item) => !this.matches(item, name)));
    this.onChange?.({ action: "delete", scope: [slug], id: name, cascaded: options.cascade === true });
  }
}
