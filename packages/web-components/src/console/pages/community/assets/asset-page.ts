import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** One asset: its settings, and whether it can fall back when COFY stops dispatching it. */
@customElement("cofy-asset-page")
export class CofyAssetPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public name = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("assets", { label: this.name });
  }

  protected override content(): TemplateResult {
    return html`<cofy-asset-editor .slug=${this.slug} .name=${this.name}></cofy-asset-editor>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-asset-page": CofyAssetPage;
  }
}
