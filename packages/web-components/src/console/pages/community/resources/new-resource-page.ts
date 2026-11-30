import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** Add community data of one kind - and, for a kind holding several types, one type - to a community. */
@customElement("cofy-new-resource-page")
export class CofyNewResourcePage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public kind = "";
  @property({ type: String }) public type = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("integrations", { label: this.t("newResource.crumb", { type: this.type || this.kind }) });
  }

  protected override content(): TemplateResult {
    const back = (): void => this.routes.navigate("integrations", { slug: this.slug });
    return html`<section>
      <cofy-resource-create
        .slug=${this.slug}
        .kind=${this.kind}
        .held=${this.type}
        @resource-created=${back}
        @create-cancelled=${back}
      ></cofy-resource-create>
    </section>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-new-resource-page": CofyNewResourcePage;
  }
}
