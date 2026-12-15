import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
import { VERDICT_WORST_FIRST, type LiveFeed, type Twin, type Verdict } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/badge/badge.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/scroller/scroller.js";

import { CofyElement } from "../../cofy-element.js";
import { communitySlugContext } from "../../context.js";
import { tableStyles } from "../../theme/table.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../layout/cofy-heading.js";
import "../cofy-problem-details.js";

/** The Web Awesome badge variant per verdict; `null` (nothing decided yet) reads as neutral. */
const VERDICT_VARIANT: Record<Verdict, "success" | "warning" | "danger" | "neutral"> = {
  conforming: "success",
  awaiting_confirmation: "neutral",
  no_feedback: "danger",
  offline: "warning",
  reports_something_else: "danger",
};

/**
 * The fleet: every asset's twin as the dispatcher last recorded it, worst verdict first, live over
 * the community API's stream. A row is opened with an `asset-open` event carrying the asset's name.
 */
@customElement("cofy-fleet-table")
export class CofyFleetTable extends CofyElement {
  public static override styles = [
    tableStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
      td.state {
        font-family: var(--wa-font-family-code);
        font-size: var(--wa-font-size-xs);
      }
    `,
  ];

  // Provided, so anything inside works on this community.
  @provide({ context: communitySlugContext })
  @property({ type: String })
  public slug = "";

  public override connectedCallback(): void {
    super.connectedCallback();
    this.cofy?.dispatch.twins(this.slug).start();
  }

  public override disconnectedCallback(): void {
    this.cofy?.dispatch.twins(this.slug).stop();
    super.disconnectedCallback();
  }

  /** The live twins of this community's dispatch module; stable per slug for the store's lifetime. */
  private get feed(): LiveFeed<Twin> {
    return this.cofy.dispatch.twins(this.slug);
  }

  public override render(): TemplateResult | typeof nothing {
    if (this.cofy === undefined || this.slug === "") return nothing;

    const modules = this.cofy.modules.all(this.slug);
    if (modules !== undefined && !modules.some((module) => module.type === "dispatch")) {
      return html`<p class="secondary">${this.t("fleetTable.noModule")}</p>`;
    }
    if (this.feed.unauthorized) {
      return html`<p class="secondary">${this.t("fleetTable.unauthorized")}</p>`;
    }

    const twins = this.feed.items;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("fleetTable.title")}</span>
          <span slot="description">${this.t("fleetTable.description")}</span>
          <span slot="actions" class="wa-cluster">
            <wa-badge variant=${this.feed.connected ? "success" : "neutral"}>
              ${this.feed.connected ? this.t("fleetTable.live") : this.t("fleetTable.reconnecting")}
            </wa-badge>
          </span>
        </cofy-heading>

        ${twins === undefined
          ? html`<div class="wa-stack">
              ${Array.from({ length: 3 }, () => html`<wa-skeleton></wa-skeleton>`)}
            </div>`
          : html`<wa-scroller>
              <table>
                <thead>
                  <tr>
                    <th scope="col">${this.t("fleetTable.columns.asset")}</th>
                    <th scope="col">${this.t("fleetTable.columns.verdict")}</th>
                    <th scope="col">${this.t("fleetTable.columns.desired")}</th>
                    <th scope="col">${this.t("fleetTable.columns.reported")}</th>
                    <th scope="col">${this.t("fleetTable.columns.lease")}</th>
                  </tr>
                </thead>
                <tbody>
                  ${twins.length === 0
                    ? html`<tr class="empty">
                        <td class="secondary" colspan="5">${this.t("fleetTable.empty")}</td>
                      </tr>`
                    : sorted(twins).map((twin): TemplateResult => this.row(twin))}
                </tbody>
              </table>
            </wa-scroller>`}
      </div>
    `;
  }

  private row(twin: Twin): TemplateResult {
    return html`
      <tr class="clickable" @click=${(): void => this.open(twin)} @keydown=${(event: KeyboardEvent): void => {
        if (event.key === "Enter") this.open(twin);
      }} tabindex="0">
        <td>${twin.asset_id}</td>
        <td>${this.verdict(twin)}</td>
        <td class="state">${show(twin.desired)}${twin.desired_layer === null ? "" : ` (${twin.desired_layer})`}</td>
        <td class="state">${show(twin.reported)}</td>
        <td class="state">${twin.lease_until === null ? "—" : new Date(twin.lease_until).toLocaleTimeString()}</td>
      </tr>
    `;
  }

  private verdict(twin: Twin): TemplateResult {
    if (twin.verdict === null) return html`<wa-badge variant="neutral">—</wa-badge>`;
    return html`<wa-badge variant=${VERDICT_VARIANT[twin.verdict]}>${this.t(`fleetTable.verdicts.${twin.verdict}`)}</wa-badge>`;
  }

  private open(twin: Twin): void {
    this.dispatchEvent(new CustomEvent<{ name: string }>("asset-open", { detail: { name: twin.asset_id }, bubbles: true, composed: true }));
  }
}

/** Worst verdict first, then by asset name. */
function sorted(twins: Twin[]): Twin[] {
  const rank = (verdict: Verdict | null): number => {
    const index = verdict === null ? -1 : VERDICT_WORST_FIRST.indexOf(verdict);
    return index === -1 ? VERDICT_WORST_FIRST.length : index;
  };
  return [...twins].sort((a, b) => rank(a.verdict) - rank(b.verdict) || a.asset_id.localeCompare(b.asset_id));
}

/** A desired or reported state as one short line. */
function show(state: Record<string, unknown> | null): string {
  if (state === null) return "—";
  const text = JSON.stringify(state);
  return text.length > 60 ? `${text.slice(0, 57)}…` : text;
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-fleet-table": CofyFleetTable;
  }
}
