import { customElement, property } from "lit/decorators.js";
import { integrationName, type ProblemError } from "@cofy/frontend-sdk";

import { CofyCardList } from "../cards/card-list.js";
import type { CardItem, CardType } from "../cards/cofy-type-card.js";

/**
 * A community's integrations, as a card per type of integration it may configure.
 *
 * Reports `integration-create` with the type to add one of, and `integration-edit` with the name of the one to open.
 */
@customElement("cofy-integration-cards")
export class CofyIntegrationCards extends CofyCardList {
  @property({ type: String }) public slug = "";

  protected heading(): { title: string; description: string } {
    return { title: this.t("integrationCards.title"), description: this.t("integrationCards.description") };
  }

  protected cards(): { types: CardType[]; items: CardItem[] } | ProblemError | undefined {
    if (this.cofy === undefined || this.slug === "") return undefined;
    const error = this.cofy.integrations.error(this.slug) ?? this.cofy.integrationCatalog.error(this.slug);
    if (error !== null) return error;
    const integrations = this.cofy.integrations.all(this.slug);
    const catalog = this.cofy.integrationCatalog.all(this.slug);
    if (integrations === undefined || catalog === undefined) return undefined;
    return {
      types: catalog.map((entry) => ({ type: entry.type, description: entry.description })),
      items: integrations.map((integration) => {
        const name = integrationName(integration);
        return { type: integration.type, id: name, label: name };
      }),
    };
  }

  protected may(action: "create" | "delete"): boolean {
    return this.cofy.session.can(action, "integrations", this.slug);
  }

  protected create(type: string): void {
    this.report("integration-create", { slug: this.slug, type });
  }

  protected open(item: CardItem): void {
    this.report("integration-edit", { slug: this.slug, name: item.id });
  }

  protected override supportsCascadeDelete(): boolean {
    return true;
  }

  protected async deleteItem(item: CardItem, cascade: boolean): Promise<void> {
    await this.cofy.integrations.delete(this.slug, item.id, { cascade });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-cards": CofyIntegrationCards;
  }
}
