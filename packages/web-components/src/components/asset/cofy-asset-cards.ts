import { customElement, property } from "lit/decorators.js";
import type { ProblemError } from "@cofy/frontend-sdk";

import { CofyCardList } from "../cards/card-list.js";
import type { CardItem, CardType } from "../cards/cofy-type-card.js";

/**
 * A community's assets, as a card per type of asset its device integrations offer.
 *
 * Reports `asset-create` with the type to add one of, and `asset-edit` with the name of the one to open.
 */
@customElement("cofy-asset-cards")
export class CofyAssetCards extends CofyCardList {
  @property({ type: String }) public slug = "";

  protected heading(): { title: string; description: string } {
    return { title: this.t("assetCards.title"), description: this.t("assetCards.description") };
  }

  protected cards(): { types: CardType[]; items: CardItem[] } | ProblemError | undefined {
    if (this.cofy === undefined || this.slug === "") return undefined;
    const error = this.cofy.assets.error(this.slug) ?? this.cofy.assetCatalog.error(this.slug);
    if (error !== null) return error;
    const assets = this.cofy.assets.all(this.slug);
    const catalog = this.cofy.assetCatalog.all(this.slug);
    if (assets === undefined || catalog === undefined) return undefined;
    return {
      types: catalog.map((entry) => ({ type: entry.type, description: entry.description })),
      items: assets.map((asset) => ({ type: asset.type, id: asset.name, label: asset.name })),
    };
  }

  protected may(action: "create" | "delete"): boolean {
    return this.cofy.session.can(action, "assets", this.slug);
  }

  protected create(type: string): void {
    this.report("asset-create", { slug: this.slug, type });
  }

  protected open(item: CardItem): void {
    this.report("asset-edit", { slug: this.slug, name: item.id });
  }

  protected async deleteItem(item: CardItem): Promise<void> {
    await this.cofy.assets.delete(this.slug, item.id);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-asset-cards": CofyAssetCards;
  }
}
