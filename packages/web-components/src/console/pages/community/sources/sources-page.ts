import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's sources, a card per type of source it can configure, and the way to add one. */
@customElement("cofy-sources-page")
export class CofySourcesPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];


  protected override crumbs(): Crumb[] {
    return this.sectionTrail("sources");
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-source-cards
        .slug=${this.slug}
        @source-create=${(event: CustomEvent<{ type: string }>): void =>
          this.routes.navigate("newSource", { slug: this.slug, type: event.detail.type })}
        @source-edit=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("source", { slug: this.slug, name: event.detail.name })}
      ></cofy-source-cards>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-sources-page": CofySourcesPage;
  }
}
