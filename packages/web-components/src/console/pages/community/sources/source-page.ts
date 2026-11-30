import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { heldType, nativeStyles, sourceIntegration } from "../../../../index.js";
import "../../../../index.js";

import { CofySourceTrailPage } from "./source-trail-page.js";

/** One source, edited in place. */
@customElement("cofy-source-page")
export class CofySourcePage extends CofySourceTrailPage {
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
    return this.sourceTrail(this.integration(), { label: this.name });
  }

  protected override content(): TemplateResult {
    return html`<cofy-resource-editor
      .slug=${this.slug}
      .name=${this.name}
      @resource-updated=${(): void => this.back(this.integration())}
    ></cofy-resource-editor>`;
  }

  private integration(): string | undefined {
    const value = this.cofy?.resources.get(this.slug, this.name)?.value;
    return sourceIntegration(this.cofy, this.slug, heldType(value), value);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-source-page": CofySourcePage;
  }
}
