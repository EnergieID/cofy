import { Collection } from "../core/collection.js";
import type { AssetSettings } from "../types.js";

/** The assets of each community, identified by their name. */
export class AssetStore extends Collection<[slug: string], AssetSettings, string, AssetSettings> {
  protected readonly path = "/management/communities/{slug}/assets";
  protected readonly itemPath = "/management/communities/{slug}/assets/{name}";

  /** The assets of *slug* of *type*, for picking one. */
  public ofType(slug: string, type: string): AssetSettings[] {
    return (this.all(slug) ?? []).filter((asset) => asset.type === type);
  }

  protected idOf(asset: AssetSettings): string {
    return asset.name;
  }
}
