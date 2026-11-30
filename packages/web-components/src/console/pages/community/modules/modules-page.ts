import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import "../../../components/cofy-community-header.js";
import { CofyCommunityPage } from "../cofy-community-page.js";

/** A community's modules, a card per module type, and the way to add one. */
@customElement("cofy-modules-page")
export class CofyModulesPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];


  protected override crumbs(): Crumb[] {
    return this.sectionTrail("modules");
  }

  protected override content(): TemplateResult {
    return html`
      <cofy-community-header .slug=${this.slug}></cofy-community-header>
      <cofy-module-cards
        .slug=${this.slug}
        @module-create=${(event: CustomEvent<{ type: string }>): void =>
          this.routes.navigate("newModule", { slug: this.slug, type: event.detail.type })}
        @module-edit=${(event: CustomEvent<{ id: { type: string; name: string } }>): void =>
          this.routes.navigate("module", { slug: this.slug, type: event.detail.id.type, name: event.detail.id.name })}
      ></cofy-module-cards>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-modules-page": CofyModulesPage;
  }
}
