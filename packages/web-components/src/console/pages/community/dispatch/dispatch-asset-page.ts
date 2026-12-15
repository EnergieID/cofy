import { html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import "../../../../index.js";

import "../../../../components/dispatch/cofy-twin-detail.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** One asset's twin and the timeline of the decisions that commanded it. */
@customElement("cofy-dispatch-asset-page")
export class CofyDispatchAssetPage extends CofyCommunityPage {
  @property({ type: String }) public name = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("dispatch", { label: this.name });
  }

  protected override content(): TemplateResult {
    return html`<cofy-twin-detail .slug=${this.slug} .name=${this.name}></cofy-twin-detail>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-dispatch-asset-page": CofyDispatchAssetPage;
  }
}
