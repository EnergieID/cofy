import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";

import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/icon/icon.js";

import "../../icons.js";

import { CofyElement } from "../../cofy-element.js";
import { rowListStyles } from "../../theme/row-list.js";
import { titleCase } from "../form/schema/summary.js";
import "./cofy-collapsible-card.js";

/** A type something can be made of: a module type, a type of source, a type of integration. */
export interface CardType {
  type: string;
  /** What it is for. */
  description: string;
  /** Whether nothing of it can be added, as what it needs isn't there; what it has can still be opened or deleted. */
  disabled?: boolean;
}

/** Something made of a type, as a card lists it. */
export interface CardItem {
  type: string;
  /** What identifies it among its type's items. */
  id: string;
  label: string;
}

/**
 * One type, with what it is for, how many items are made of it and the way to add one and, opened, those items.
 *
 * Reports `type-create` for its Add button, and `item-open` and `item-delete` for one of its items, each with the type
 * and, for an item, its id.
 */
@customElement("cofy-type-card")
export class CofyTypeCard extends CofyElement {
  public static override styles = [
    rowListStyles,
    css`
      :host {
        display: block;
      }
      .unavailable {
        color: var(--wa-color-warning-on-quiet);
      }
    `,
  ];

  @property({ attribute: false }) public entry: CardType = { type: "", description: "" };
  @property({ attribute: false }) public items: readonly CardItem[] = [];
  @property({ type: Boolean, attribute: "can-create" }) public canCreate = false;
  @property({ type: Boolean, attribute: "can-delete" }) public canDelete = false;

  public override render(): TemplateResult {
    const disabled = this.entry.disabled === true;
    return html`
      <cofy-collapsible-card
        heading=${titleCase(this.entry.type)}
        description=${this.entry.description}
        .count=${this.items.length}
        ?empty=${this.items.length === 0}
        ?muted=${disabled}
      >
        ${disabled ? html`<span slot="note" class="unavailable wa-caption-s">${this.t("typeCards.unavailable")}</span>` : nothing}
        ${this.canCreate && !disabled
          ? html`<wa-button slot="action" class="add" appearance="plain" size="small" @click=${(): void => this.emit("type-create")}>
              <wa-icon slot="start" name="plus" library="cofy"></wa-icon>
              ${this.t("typeCards.add")}
            </wa-button>`
          : nothing}
        ${this.items.length === 0
          ? nothing
          : html`<ul class="rows">
              ${repeat(
                this.items,
                (item) => item.id,
                (item) => html`<li
                  data-key=${item.id}
                  role="link"
                  tabindex="0"
                  @click=${(): void => this.emit("item-open", item.id)}
                  @keydown=${(event: KeyboardEvent): void => {
                    if (event.key === "Enter" && event.target === event.currentTarget) this.emit("item-open", item.id);
                  }}
                >
                  <span>${item.label}</span>
                  ${this.canDelete
                    ? html`<wa-button
                        appearance="plain"
                        size="small"
                        @click=${(event: Event): void => {
                          event.stopPropagation();
                          this.emit("item-delete", item.id);
                        }}
                      >
                        ${this.t("typeCards.delete")}
                      </wa-button>`
                    : nothing}
                </li>`,
              )}
            </ul>`}
      </cofy-collapsible-card>
    `;
  }

  private emit(name: string, id?: string): void {
    const detail = id === undefined ? { type: this.entry.type } : { type: this.entry.type, id };
    this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-type-card": CofyTypeCard;
  }
}
