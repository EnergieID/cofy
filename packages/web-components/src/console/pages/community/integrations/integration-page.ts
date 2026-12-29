import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { Crumb } from "../../../../index.js";

import { nativeStyles } from "../../../../index.js";
import "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/** One integration: its settings, whether it works, the resources its type provides as templates, and what it offers. */
@customElement("cofy-integration-page")
export class CofyIntegrationPage extends CofyCommunityPage {
  public static override styles = [
    nativeStyles,
    css`
      :host {
        display: block;
      }
      .stack {
        display: flex;
        flex-direction: column;
        gap: var(--wa-space-2xl);
      }
    `,
  ];

  @property({ type: String }) public name = "";

  protected override crumbs(): Crumb[] {
    return this.sectionTrail("integrations", { label: this.name });
  }

  protected override content(): TemplateResult {
    return html`<div class="stack">
      <cofy-integration-editor .slug=${this.slug} .name=${this.name}></cofy-integration-editor>
      <cofy-integration-templates .slug=${this.slug} .name=${this.name}></cofy-integration-templates>
      <cofy-integration-offers
        .slug=${this.slug}
        .name=${this.name}
        @resource-create=${(event: CustomEvent<{ kind: string; type: string }>): void => this.createResource(event.detail)}
        @resource-edit=${(event: CustomEvent<{ kind: string; name: string }>): void => this.openResource(event.detail)}
      ></cofy-integration-offers>
    </div>`;
  }

  private openResource({ kind, name }: { kind: string; name: string }): void {
    if (kind === "source") this.routes.navigate("source", { slug: this.slug, name });
    else this.routes.navigate("resource", { slug: this.slug, name });
  }

  private createResource({ kind, type }: { kind: string; type: string }): void {
    if (kind === "source") this.routes.navigate("newIntegrationSource", { slug: this.slug, integration: this.name, type });
    else if (type === "") this.routes.navigate("newResource", { slug: this.slug, kind });
    else this.routes.navigate("newHeldResource", { slug: this.slug, kind, type });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-page": CofyIntegrationPage;
  }
}
