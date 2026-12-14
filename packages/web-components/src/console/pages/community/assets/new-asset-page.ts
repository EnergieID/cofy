import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** Add an asset of one type to a community. */
@customElement("cofy-new-asset-page")
export class CofyNewAssetPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public type = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("assets", { label: this.t("newAsset.crumb", { type: this.type }) });
  }

  protected override content(): TemplateResult {
    return html`<section>
      <cofy-asset-create
        .slug=${this.slug}
        .type=${this.type}
        @asset-created=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("asset", { slug: this.slug, name: event.detail.name })}
        @create-cancelled=${(): void => this.routes.navigate("assets", { slug: this.slug })}
      ></cofy-asset-create>
    </section>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-new-asset-page": CofyNewAssetPage;
  }
}
