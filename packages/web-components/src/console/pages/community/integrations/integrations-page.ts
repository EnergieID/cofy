import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's integrations, a card per type of integration, and the way to add one. */
@customElement("cofy-integrations-page")
export class CofyIntegrationsPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];


  protected override crumbs(): Crumb[] {
    return this.sectionTrail("integrations");
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-integration-cards
        .slug=${this.slug}
        @integration-create=${(event: CustomEvent<{ type: string }>): void =>
          this.routes.navigate("newIntegration", { slug: this.slug, type: event.detail.type })}
        @integration-edit=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("integration", { slug: this.slug, name: event.detail.name })}
      ></cofy-integration-cards>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integrations-page": CofyIntegrationsPage;
  }
}
