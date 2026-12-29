import { customElement, property } from "lit/decorators.js";
import type { ProblemError } from "@cofy/frontend-sdk";

import { CofyCardList } from "../cards/card-list.js";
import type { CardItem, CardType } from "../cards/cofy-type-card.js";
import { satisfiable } from "../form/schema/satisfiable.js";

/**
 * A community's modules, as a card per module type it may configure; one its integrations offer nothing to fill in with
 * is there, but nothing of it can be added.
 *
 * Reports `module-create` with the type to add one of, and `module-edit` with the module to open.
 */
@customElement("cofy-module-cards")
export class CofyModuleCards extends CofyCardList {
  @property({ type: String }) public slug = "";

  protected heading(): { title: string; description: string } {
    return { title: this.t("moduleCards.title"), description: this.t("moduleCards.description") };
  }

  protected cards(): { types: CardType[]; items: CardItem[] } | ProblemError | undefined {
    if (this.cofy === undefined || this.slug === "") return undefined;
    const error = this.cofy.modules.error(this.slug) ?? this.cofy.moduleCatalog.error(this.slug);
    if (error !== null) return error;
    const modules = this.cofy.modules.all(this.slug);
    const catalog = this.cofy.moduleCatalog.all(this.slug);
    if (modules === undefined || catalog === undefined) return undefined;
    return {
      types: catalog.map((entry) => ({
        type: entry.type,
        description: entry.description,
        disabled: !satisfiable(entry.schema),
      })),
      items: modules.map((module) => ({ type: module.type, id: module.name, label: module.display_name || module.name })),
    };
  }

  protected may(action: "create" | "delete"): boolean {
    return this.cofy.session.can(action, "modules", this.slug);
  }

  protected create(type: string): void {
    this.report("module-create", { slug: this.slug, type });
  }

  protected open(item: CardItem): void {
    this.report("module-edit", { slug: this.slug, id: { type: item.type, name: item.id } });
  }

  protected async deleteItem(item: CardItem, _cascade: boolean): Promise<void> {
    await this.cofy.modules.delete(this.slug, { type: item.type, name: item.id });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-module-cards": CofyModuleCards;
  }
}
