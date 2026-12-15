import { html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import "../../../../components/dispatch/cofy-fleet-table.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's fleet: every asset's live twin, worst verdict first, and the way to its overrides. */
@customElement("cofy-dispatch-page")
export class CofyDispatchPage extends CofyCommunityPage {
  protected override crumbs(): Crumb[] {
    return this.sectionTrail("dispatch");
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-fleet-table
        .slug=${this.slug}
        @asset-open=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("dispatchAsset", { slug: this.slug, name: event.detail.name })}
      ></cofy-fleet-table>
      <p>
        <a href=${this.routes.hrefFor("overrides", { slug: this.slug })}>${this.t("dispatchPage.overridesLink")}</a>
      </p>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-dispatch-page": CofyDispatchPage;
  }
}
