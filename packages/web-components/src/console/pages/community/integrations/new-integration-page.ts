import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** Add an integration of one type to a community. */
@customElement("cofy-new-integration-page")
export class CofyNewIntegrationPage extends CofyCommunityPage {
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
    return this.sectionTrail("integrations", { label: this.t("newIntegration.crumb", { type: this.type }) });
  }

  protected override content(): TemplateResult {
    return html`<section>
      <cofy-integration-create
        .slug=${this.slug}
        .type=${this.type}
        @integration-created=${(event: CustomEvent<{ name: string }>): void =>
          this.routes.navigate("integration", { slug: this.slug, name: event.detail.name })}
        @create-cancelled=${(): void => this.routes.navigate("integrations", { slug: this.slug })}
      ></cofy-integration-create>
    </section>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-new-integration-page": CofyNewIntegrationPage;
  }
}
