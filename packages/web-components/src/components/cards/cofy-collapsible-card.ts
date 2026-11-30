import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

import "@awesome.me/webawesome/dist/components/details/details.js";

import { CofyElement } from "../../cofy-element.js";
import { utilityStyles } from "../../theme/utility-styles.js";

/**
 * A card that opens to show what is in it: a heading, with a count beside it and a description under it, and an action
 * on the right that is clicked without opening the card. A card with nothing in it doesn't open.
 *
 * @slot - What opening it shows.
 * @slot action - A control beside the heading, such as an Add button or a switch.
 * @slot note - A line under the description.
 */
@customElement("cofy-collapsible-card")
export class CofyCollapsibleCard extends CofyElement {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
        /* The heading's line: the toggle and the action stay centred on it, however long the description runs. */
        --title-line: var(--wa-form-control-height);
      }
      wa-details::part(header) {
        align-items: flex-start;
      }
      wa-details::part(icon) {
        block-size: var(--title-line);
      }
      wa-details::part(content) {
        display: flex;
        flex-direction: column;
        gap: var(--wa-space-2xs);
        padding-block-start: 0;
      }
      /* Nothing to open: no icon, and no pointer suggesting it opens. */
      wa-details.empty::part(icon) {
        display: none;
      }
      wa-details.empty::part(header) {
        cursor: default;
      }
      .summary {
        display: flex;
        flex: 1;
        align-items: flex-start;
        justify-content: space-between;
        gap: var(--wa-space-s);
      }
      .title {
        min-inline-size: 0;
      }
      h3 {
        display: flex;
        align-items: center;
        gap: 0.25em;
        min-block-size: var(--title-line);
        margin: 0;
      }
      h3.muted,
      .quiet {
        color: var(--wa-color-text-quiet);
      }
      .count {
        color: var(--wa-color-text-quiet);
        font-weight: var(--wa-font-weight-normal);
      }
      .action {
        display: flex;
        align-items: center;
        block-size: var(--title-line);
      }
    `,
  ];

  @property({ type: String }) public heading = "";
  @property({ type: String }) public description = "";
  /** Shown beside the heading, when given. */
  @property({ type: Number }) public count: number | undefined = undefined;
  /** Whether there is nothing in it to open. */
  @property({ type: Boolean }) public empty = false;
  /** Whether the heading is shown as something not available. */
  @property({ type: Boolean }) public muted = false;

  public override render(): TemplateResult {
    return html`
      <wa-details
        appearance="outlined"
        class=${this.empty ? "empty" : ""}
        @wa-show=${(event: Event): void => {
          if (this.empty) event.preventDefault();
        }}
      >
        <div slot="summary" class="summary">
          <div class="title wa-stack wa-gap-3xs">
            <h3 class="wa-heading-s ${this.muted ? "muted" : ""}">
              ${this.heading}${this.count === undefined ? nothing : html` <span class="count">(${this.count})</span>`}
            </h3>
            ${this.description === "" ? nothing : html`<span class="quiet wa-caption-s">${this.description}</span>`}
            <slot name="note"></slot>
          </div>
          <div class="action" @click=${stop} @keydown=${stop}><slot name="action"></slot></div>
        </div>
        <slot></slot>
      </wa-details>
    `;
  }
}

/** Keeps a click or key press on the action from opening or closing the card. */
function stop(event: Event): void {
  event.stopPropagation();
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-collapsible-card": CofyCollapsibleCard;
  }
}
