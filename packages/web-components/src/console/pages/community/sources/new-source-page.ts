import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles, sourceIntegration } from "../../../../index.js";
import "../../../../index.js";

import { CofySourceTrailPage } from "./source-trail-page.js";

/** Add a source of one type to a community. */
@customElement("cofy-new-source-page")
export class CofyNewSourcePage extends CofySourceTrailPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public type = "";
  /** The integration whose page it was opened from, which it reads from; empty when opened from the calculations. */
  @property({ type: String }) public integration = "";

  protected override crumbs(): Crumb[] {
    return this.sourceTrail(this.trailIntegration(), { label: this.t("newSource.crumb", { type: this.type }) });
  }

  protected override content(): TemplateResult {
    const back = (): void => this.back(this.trailIntegration());
    return html`<section>
      <cofy-resource-create
        .slug=${this.slug}
        kind="source"
        .held=${this.type}
        .integration=${this.integration}
        @resource-created=${back}
        @create-cancelled=${back}
      ></cofy-resource-create>
    </section>`;
  }

  private trailIntegration(): string | undefined {
    return this.integration || sourceIntegration(this.cofy, this.slug, this.type);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-new-source-page": CofyNewSourcePage;
  }
}
