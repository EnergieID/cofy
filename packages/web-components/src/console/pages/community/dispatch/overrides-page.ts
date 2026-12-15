import { html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import "../../../../components/dispatch/cofy-override-list.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's dispatch overrides: requested, active, rejected with the dispatcher's reason, cancelled. */
@customElement("cofy-overrides-page")
export class CofyOverridesPage extends CofyCommunityPage {
  protected override crumbs(): Crumb[] {
    return this.sectionTrail("dispatch", { label: this.t("overridesPage.crumb") });
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-override-list .slug=${this.slug}></cofy-override-list>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-overrides-page": CofyOverridesPage;
  }
}
