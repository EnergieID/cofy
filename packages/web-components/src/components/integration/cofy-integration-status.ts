import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import type { IntegrationStatus } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/badge/badge.js";
import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/tooltip/tooltip.js";

import { CofyElement } from "../../cofy-element.js";

const VARIANTS: Record<IntegrationStatus["state"], string> = {
  connected: "success",
  unchecked: "neutral",
  failing: "danger",
};

/**
 * Whether an integration works with its settings, as a badge explained by its tooltip, and a button to check again.
 *
 * Showing it checks the integration against its outside system; a failing one says why in its tooltip.
 */
@customElement("cofy-integration-status")
export class CofyIntegrationStatus extends CofyElement {
  public static override styles = css`
    :host {
      display: inline-flex;
      align-items: center;
      gap: var(--wa-space-xs);
    }
  `;

  @property({ type: String }) public slug = "";
  @property({ type: String }) public name = "";

  public override render(): TemplateResult | typeof nothing {
    const { cofy, slug, name } = this;
    if (cofy === undefined || slug === "" || name === "") return nothing;
    // Reading it starts the check; while it runs, there is nothing to show yet.
    const status = cofy.integrationStatus.error(slug, name) === null ? cofy.integrationStatus.get(slug, name) : undefined;

    return html`
      ${status === undefined
        ? html`<wa-badge variant="neutral" appearance="outlined" pill>${this.t("integrationStatus.checking")}</wa-badge>`
        : html`
            <wa-badge id="badge" variant=${VARIANTS[status.state]} pill>
              ${this.t(`integrationStatus.${status.state}.label`)}
            </wa-badge>
            <wa-tooltip for="badge">${status.detail ?? this.t(`integrationStatus.${status.state}.description`)}</wa-tooltip>
          `}
      <wa-button
        appearance="plain"
        size="small"
        ?disabled=${status === undefined}
        @click=${(): void => cofy.integrationStatus.invalidate(slug, name)}
      >
        ${this.t("integrationStatus.check")}
      </wa-button>
    `;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-status": CofyIntegrationStatus;
  }
}
