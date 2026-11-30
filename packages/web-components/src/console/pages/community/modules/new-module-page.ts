import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** Add a module of one type to a community. */
@customElement("cofy-new-module-page")
export class CofyNewModulePage extends CofyCommunityPage {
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
    return this.sectionTrail("modules", { label: this.t("newModule.crumb", { type: this.type }) });
  }

  protected override content(): TemplateResult {
    const back = (): void => this.routes.navigate("modules", { slug: this.slug });
    return html`<section>
      <cofy-module-create .slug=${this.slug} .type=${this.type} @module-created=${back} @create-cancelled=${back}></cofy-module-create>
    </section>`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-new-module-page": CofyNewModulePage;
  }
}
