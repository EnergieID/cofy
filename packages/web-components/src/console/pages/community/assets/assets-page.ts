import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's assets, a card per type of asset, and the way to add one. */
@customElement("cofy-assets-page")
export class CofyAssetsPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("assets");
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-asset-cards
        .slug=${this.slug}
        @asset-create=${(event: CustomEvent<{ type: string }>): void =>
          this.routes.navigate("newAsset", { slug: this.slug, type: event.detail.type })}
        @asset-edit=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("asset", { slug: this.slug, name: event.detail.name })}
      ></cofy-asset-cards>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-assets-page": CofyAssetsPage;
  }
}
