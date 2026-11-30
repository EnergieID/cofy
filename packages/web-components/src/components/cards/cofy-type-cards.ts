import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";

import { CofyElement } from "../../cofy-element.js";
import { cardGridStyles } from "../../theme/card-grid.js";
import "./cofy-type-card.js";
import type { CardItem, CardType } from "./cofy-type-card.js";

/**
 * A card for each type something can be made of, listing what is made of it: types in use first, then the others, and
 * last those nothing can be added of, each group in the order given.
 *
 * The events of its cards - `type-create`, `item-open`, `item-delete` - bubble on through it.
 */
@customElement("cofy-type-cards")
export class CofyTypeCards extends CofyElement {
  public static override styles = [
    cardGridStyles,
    css`
      :host {
        display: block;
      }
      .empty {
        color: var(--wa-color-text-quiet);
      }
    `,
  ];

  @property({ attribute: false }) public types: readonly CardType[] = [];
  @property({ attribute: false }) public items: readonly CardItem[] = [];
  @property({ type: Boolean, attribute: "can-create" }) public canCreate = false;
  @property({ type: Boolean, attribute: "can-delete" }) public canDelete = false;

  public override render(): TemplateResult {
    if (this.types.length === 0) return html`<p class="empty wa-caption-m">${this.t("typeCards.empty")}</p>`;

    const used = new Set(this.items.map((item) => item.type));
    const rank = (type: CardType): number => (type.disabled === true ? 2 : used.has(type.type) ? 0 : 1);
    const ordered = [0, 1, 2].flatMap((place) => this.types.filter((type) => rank(type) === place));
    return html`<div class="cards">
      ${repeat(
        ordered,
        (type) => type.type,
        (type) => html`<cofy-type-card
          data-type=${type.type}
          .entry=${type}
          .items=${this.items.filter((item) => item.type === type.type)}
          ?can-create=${this.canCreate}
          ?can-delete=${this.canDelete}
        ></cofy-type-card>`,
      )}
    </div>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-type-cards": CofyTypeCards;
  }
}
