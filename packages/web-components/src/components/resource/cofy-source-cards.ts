import { customElement, property } from "lit/decorators.js";
import type { ProblemError } from "@cofy/frontend-sdk";

import { CofyCardList } from "../cards/card-list.js";
import type { CardItem, CardType } from "../cards/cofy-type-card.js";
import { heldTypesOf } from "../form/schema/held.js";
import { satisfiable } from "../form/schema/satisfiable.js";

/**
 * A community's sources computed from other sources, as a card per type of them: what an integration offers is on its
 * own page. A type the community has nothing to compute from is there, but nothing of it can be added.
 *
 * Reports `source-create` with the type to add one of, and `source-edit` with the name of the one to open.
 */
@customElement("cofy-source-cards")
export class CofySourceCards extends CofyCardList {
  @property({ type: String }) public slug = "";

  protected heading(): { title: string; description: string } {
    return { title: this.t("sourceCards.title"), description: this.t("sourceCards.description") };
  }

  protected cards(): { types: CardType[]; items: CardItem[] } | ProblemError | undefined {
    if (this.cofy === undefined || this.slug === "") return undefined;
    const error = this.cofy.resources.error(this.slug) ?? this.cofy.resourceCatalog.error(this.slug);
    if (error !== null) return error;
    const resources = this.cofy.resources.all(this.slug);
    const catalog = this.cofy.resourceCatalog.all(this.slug);
    if (resources === undefined || catalog === undefined) return undefined;
    const entry = catalog.find((candidate) => candidate.type === "source");
    return {
      types: entry === undefined
        ? []
        : heldTypesOf(entry)
            .filter((held) => held.integration === undefined)
            .map(({ type, description, schema }) => ({ type, description, disabled: !satisfiable(schema) })),
      items: resources
        .filter((resource) => resource.type === "source")
        .map((resource) => ({ type: heldType(resource.value), id: resource.name, label: resource.name })),
    };
  }

  protected may(action: "create" | "delete"): boolean {
    return this.cofy.session.can(action, "resources", this.slug);
  }

  protected create(type: string): void {
    this.report("source-create", { slug: this.slug, type });
  }

  protected open(item: CardItem): void {
    this.report("source-edit", { slug: this.slug, name: item.id });
  }

  protected async deleteItem(item: CardItem, _cascade: boolean): Promise<void> {
    await this.cofy.resources.delete(this.slug, item.id);
  }
}

/** The type of what a resource holds, as its `type`. */
export function heldType(value: unknown): string {
  const type = (value as { type?: unknown } | undefined)?.type;
  return typeof type === "string" ? type : "";
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-source-cards": CofySourceCards;
  }
}
