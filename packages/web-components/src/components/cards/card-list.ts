import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { state } from "lit/decorators.js";
import type { ProblemError } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";

import { CofyElement } from "../../cofy-element.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "../layout/cofy-heading.js";
import "./cofy-type-cards.js";
import type { CardItem, CardType } from "./cofy-type-card.js";

/**
 * What every list of cards shares: a heading, a card per type, and deleting an item after asking - showing why the
 * server refused, for one still in use, with a second button to delete it anyway when that cascades.
 *
 * A subclass says what its types and items are, what deleting one does, and what opening or adding one reports.
 */
export abstract class CofyCardList extends CofyElement {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @state() private deleteError: ProblemError | null = null;

  /** The item whose plain delete was refused as still in use; the second button retries it with cascading. */
  @state() private cascadeItem: CardItem | null = null;

  /** The title and description over the cards. */
  protected abstract heading(): { title: string; description: string };

  /** The types and the items made of them, `undefined` while loading, or the problem loading them. */
  protected abstract cards(): { types: readonly CardType[]; items: readonly CardItem[] } | ProblemError | undefined;

  /** Whether the person logged in may add, or delete, items. */
  protected abstract may(action: "create" | "delete"): boolean;

  protected abstract create(type: string): void;
  protected abstract open(item: CardItem): void;
  protected abstract deleteItem(item: CardItem, cascade: boolean): Promise<void>;

  /** Whether a delete refused as still in use can be retried with its cascading effects; integrations only. */
  protected supportsCascadeDelete(): boolean {
    return false;
  }

  public override render(): TemplateResult | typeof nothing {
    const cards = this.cards();
    const { title, description } = this.heading();
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${title}</span>
          <span slot="description">${description}</span>
        </cofy-heading>
        ${this.deleteError === null ? nothing : html`<cofy-problem-details .problem=${this.deleteError}></cofy-problem-details>`}
        ${this.cascadeItem === null
          ? nothing
          : html`<wa-button
              variant="danger"
              @click=${(): void => {
                const item = this.cascadeItem;
                if (item !== null) void this.delete(item, true);
              }}
            >
              ${this.t("typeCards.deleteCascade")}
            </wa-button>`}
        ${cards === undefined
          ? html`<div class="wa-stack">${Array.from({ length: 3 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`
          : "types" in cards
            ? html`<cofy-type-cards
                .types=${cards.types}
                .items=${cards.items}
                ?can-create=${this.may("create")}
                ?can-delete=${this.may("delete")}
                @type-create=${(event: CustomEvent<{ type: string }>): void => this.create(event.detail.type)}
                @item-open=${(event: CustomEvent<{ type: string; id: string }>): void => this.onItem(cards.items, event, false)}
                @item-delete=${(event: CustomEvent<{ type: string; id: string }>): void => this.onItem(cards.items, event, true)}
              ></cofy-type-cards>`
            : html`<cofy-problem-details .problem=${cards}></cofy-problem-details>`}
      </div>
    `;
  }

  private onItem(items: readonly CardItem[], event: CustomEvent<{ type: string; id: string }>, deleting: boolean): void {
    const item = items.find((candidate) => candidate.type === event.detail.type && candidate.id === event.detail.id);
    if (item === undefined) return;
    if (deleting) void this.delete(item);
    else this.open(item);
  }

  private async delete(item: CardItem, cascade = false): Promise<void> {
    // The second button is the confirmation for a cascading delete; a plain one asks first.
    if (!cascade && !window.confirm(this.t("typeCards.deleteConfirm", { name: item.label }))) return;
    this.deleteError = null;
    this.cascadeItem = null;
    try {
      await this.deleteItem(item, cascade);
    } catch (error) {
      const problem = error as ProblemError;
      this.deleteError = problem;
      if (!cascade && problem.isConflict && this.supportsCascadeDelete()) this.cascadeItem = item;
    }
  }

  /** Report *name* with *detail*, for the page to navigate. */
  protected report(name: string, detail: Record<string, unknown>): void {
    this.dispatchEvent(new CustomEvent(name, { detail, bubbles: true, composed: true }));
  }
}
