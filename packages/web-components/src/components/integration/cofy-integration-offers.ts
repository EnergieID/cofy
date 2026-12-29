import { customElement, property } from "lit/decorators.js";
import {
  integrationName,
  type IntegrationSettings,
  type Offer,
  type ProblemError,
  type ResourceSettings,
} from "@cofy/frontend-sdk";

import { CofyCardList } from "../cards/card-list.js";
import type { CardItem, CardType } from "../cards/cofy-type-card.js";
import { isRecord } from "../form/schema/ref.js";
import { heldTypesOf } from "../form/schema/held.js";
import { satisfiable } from "../form/schema/satisfiable.js";
import { heldType } from "../resource/cofy-source-cards.js";

/**
 * What one integration offers, as a card per type of source and kind of community data: the EvO integration's
 * allocations, forecasts and matched volumes, say. Each lists what reads from this integration; one the community has
 * nothing to compute from can't be added.
 *
 * Reports `resource-create` with the kind - and, for a kind holding several types, the type - to add one of, and
 * `resource-edit` with the kind and name of the one to open.
 */
@customElement("cofy-integration-offers")
export class CofyIntegrationOffers extends CofyCardList {
  @property({ type: String }) public slug = "";
  @property({ type: String }) public name = "";

  protected heading(): { title: string; description: string } {
    return { title: this.t("integrationOffers.title"), description: this.t("integrationOffers.description") };
  }

  protected cards(): { types: CardType[]; items: CardItem[] } | ProblemError | undefined {
    const { cofy, slug } = this;
    if (cofy === undefined || slug === "" || this.name === "") return undefined;
    const error = cofy.integrations.error(slug) ?? cofy.integrationCatalog.error(slug) ?? cofy.resources.error(slug) ?? cofy.resourceCatalog.error(slug);
    if (error !== null) return error;
    const integration = cofy.integrations.get(slug, this.name);
    const resources = cofy.resources.all(slug);
    const kinds = cofy.resourceCatalog.all(slug);
    const offers = this.offers();
    if (integration === undefined || resources === undefined || kinds === undefined || offers === undefined) return undefined;

    return {
      types: offers.map((offer) => {
        const kind = kinds.find((entry) => entry.type === offer.kind);
        const held = kind === undefined || !offer.type ? undefined : heldTypesOf(kind).find((type) => type.type === offer.type);
        return {
          type: cardType(offer),
          description: held?.description ?? kind?.description ?? "",
          disabled: held !== undefined && !satisfiable(held.schema),
        };
      }),
      items: offers.flatMap((offer) =>
        resources
          .filter((resource) => offers_(offer, resource) && readsFrom(offer, resource, integration))
          .map((resource) => ({ type: cardType(offer), id: resource.name, label: resource.name })),
      ),
    };
  }

  protected may(action: "create" | "delete"): boolean {
    return this.cofy.session.can(action, "resources", this.slug);
  }

  protected create(type: string): void {
    const offer = this.offer(type);
    if (offer !== undefined) this.report("resource-create", { slug: this.slug, kind: offer.kind, type: offer.type ?? "" });
  }

  protected open(item: CardItem): void {
    const offer = this.offer(item.type);
    if (offer !== undefined) this.report("resource-edit", { slug: this.slug, kind: offer.kind, name: item.id });
  }

  protected async deleteItem(item: CardItem, _cascade: boolean): Promise<void> {
    await this.cofy.resources.delete(this.slug, item.id);
  }

  private offer(type: string): Offer | undefined {
    return this.offers()?.find((offer) => cardType(offer) === type);
  }

  /** What the integration's type offers. */
  private offers(): Offer[] | undefined {
    const integration = this.cofy.integrations.get(this.slug, this.name);
    return this.cofy.integrationCatalog.all(this.slug)?.find((candidate) => candidate.type === integration?.type)?.offers ?? undefined;
  }
}

/** The card an offer gets: its type of source, or its kind of community data. */
function cardType(offer: Offer): string {
  return offer.type || offer.kind;
}

/** Whether *resource* is of what *offer* offers. */
function offers_(offer: Offer, resource: ResourceSettings): boolean {
  return resource.type === offer.kind && (!offer.type || heldType(resource.value) === offer.type);
}

/**
 * Whether *resource* reads from *integration*: through the `integration` of what it holds, for a type held, or of its
 * own, for a kind - the one it names, or without a name, the one named after the integration's type.
 */
function readsFrom(offer: Offer, resource: ResourceSettings, integration: IntegrationSettings): boolean {
  const ref = offer.type ? (isRecord(resource.value) ? resource.value["integration"] : undefined) : resource["integration"];
  const name = isRecord(ref) && typeof ref["name"] === "string" ? ref["name"] : integration.type;
  return name === integrationName(integration);
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-offers": CofyIntegrationOffers;
  }
}
