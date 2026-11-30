import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** One piece of community data, edited in place, reached from the integration it belongs to. */
@customElement("cofy-resource-page")
export class CofyResourcePage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public name = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("integrations", { label: this.name });
  }

  protected override content(): TemplateResult {
    return html`<cofy-resource-editor
      .slug=${this.slug}
      .name=${this.name}
      @resource-updated=${(): void => this.routes.navigate("integrations", { slug: this.slug })}
    ></cofy-resource-editor>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-resource-page": CofyResourcePage;
  }
}
