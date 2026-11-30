import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";

import { CofyElement } from "../../cofy-element.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import { titleCase } from "../form/schema/summary.js";

/** A type a system admin restricts: its name, and what it is for. */
@customElement("cofy-type-label")
export class CofyTypeLabel extends CofyElement {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
      }
      .description {
        color: var(--wa-color-text-quiet);
      }
    `,
  ];

  @property({ type: String }) public type = "";
  /** What the type is for; nothing is shown when it doesn't say. */
  @property({ type: String }) public description = "";

  public override render(): TemplateResult {
    return html`
      <div class="name">${titleCase(this.type)}</div>
      ${this.description === "" ? nothing : html`<div class="description wa-caption-s">${this.description}</div>`}
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-type-label": CofyTypeLabel;
  }
}
