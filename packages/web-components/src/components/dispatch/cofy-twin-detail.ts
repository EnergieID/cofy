import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { Decision, ProblemError, Twin } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/badge/badge.js";
import "@awesome.me/webawesome/dist/components/format-date/format-date.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/tag/tag.js";

import { CofyElement } from "../../cofy-element.js";
import { communitySlugContext } from "../../context.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "./cofy-timeline-chart.js";
import type { TimelineSeries } from "./cofy-timeline-chart.js";

/** How often the decisions are re-read while the detail is shown. */
const DECISIONS_POLL_MS = 5_000;

/**
 * One asset's twin as the dispatcher holds it - desired with its layer and reason, what the device
 * reported, its lease - beside the timeline of the decisions that commanded it: the signal the
 * strategy saw against the target it gave this asset.
 */
@customElement("cofy-twin-detail")
export class CofyTwinDetail extends CofyElement {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
      }
      dl {
        display: grid;
        grid-template-columns: max-content 1fr;
        gap: var(--wa-space-xs) var(--wa-space-m);
        margin-block: var(--wa-space-m);
      }
      dt {
        color: var(--wa-color-text-quiet);
      }
      dd {
        margin: 0;
        font-family: var(--wa-font-family-code);
        font-size: var(--wa-font-size-s);
        overflow-wrap: anywhere;
      }
    `,
  ];

  @provide({ context: communitySlugContext })
  @property({ type: String })
  public slug = "";

  /** The asset whose twin this shows. */
  @property({ type: String }) public name = "";

  @state() private decisions: Decision[] | undefined = undefined;
  @state() private decisionsError: ProblemError | null = null;

  private timer: number | undefined = undefined;

  public override connectedCallback(): void {
    super.connectedCallback();
    this.cofy?.dispatch.twins(this.slug).start();
    void this.refresh();
    this.timer = window.setInterval((): void => void this.refresh(), DECISIONS_POLL_MS);
  }

  public override disconnectedCallback(): void {
    this.cofy?.dispatch.twins(this.slug).stop();
    window.clearInterval(this.timer);
    this.timer = undefined;
    super.disconnectedCallback();
  }

  /** Re-read the decisions that commanded this asset. */
  private async refresh(): Promise<void> {
    if (this.cofy === undefined || this.slug === "" || this.name === "") return;
    try {
      const decisions = await this.cofy.dispatch.decisions(this.slug, { limit: 500 });
      this.decisions = decisions.filter((decision) => this.name in decision.outputs);
      this.decisionsError = null;
    } catch (error) {
      this.decisionsError = error as ProblemError;
    }
  }

  public override render(): TemplateResult | typeof nothing {
    if (this.cofy === undefined || this.slug === "" || this.name === "") return nothing;
    const twin: Twin | undefined = this.cofy.dispatch.twins(this.slug).items?.find((t) => t.asset_id === this.name);
    if (twin === undefined) {
      return html`<div class="wa-stack">${Array.from({ length: 3 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    return html`
      <div class="wa-stack">
        <div class="wa-cluster wa-gap-m">
          <h2>${twin.asset_id}</h2>
          ${twin.verdict === null
            ? html`<wa-tag variant="neutral">—</wa-tag>`
            : html`<wa-tag variant=${twin.verdict === "conforming" ? "success" : twin.verdict === "offline" ? "warning" : "danger"}>
                ${this.t(`twinDetail.verdicts.${twin.verdict}`)}
              </wa-tag>`}
          <wa-tag variant=${twin.online ? "success" : "danger"}>${twin.online ? this.t("twinDetail.online") : this.t("twinDetail.offline")}</wa-tag>
        </div>

        <dl>
          <dt>${this.t("twinDetail.desired")}</dt>
          <dd>
            ${twin.desired === null ? "—" : JSON.stringify(twin.desired)}
            ${twin.desired_layer === null ? nothing : html`<br /><span class="secondary">${twin.desired_layer}${twin.desired_reason === null ? "" : ` — ${twin.desired_reason}`}</span>`}
            ${twin.desired_at === null ? nothing : html`<br /><wa-format-date date=${twin.desired_at}></wa-format-date>`}
          </dd>
          <dt>${this.t("twinDetail.reported")}</dt>
          <dd>
            ${twin.reported === null ? "—" : JSON.stringify(twin.reported)}
            ${twin.reported_at === null ? nothing : html`<br /><wa-format-date date=${twin.reported_at}></wa-format-date>`}
          </dd>
          <dt>${this.t("twinDetail.lease")}</dt>
          <dd>
            ${twin.lease_seq === null ? "—" : `#${twin.lease_seq}`}
            ${twin.lease_until === null ? nothing : html` · <wa-format-date date=${twin.lease_until}></wa-format-date>`}
          </dd>
        </dl>

        ${this.decisionsError === null ? nothing : html`<cofy-problem-details .problem=${this.decisionsError}></cofy-problem-details>`}
        <h3>${this.t("twinDetail.timeline")}</h3>
        ${this.chart()}
      </div>
    `;
  }

  /** The decisions' signal and target for this asset as chart series. */
  private chart(): TemplateResult {
    const decisions = this.decisions ?? [];
    if (decisions.length === 0) return html`<p class="secondary">${this.t("twinDetail.noDecisions")}</p>`;
    const timestamps = decisions.map((decision) => Date.parse(decision.at) / 1000);
    const signal: (number | null)[] = decisions.map((decision) => firstNumber(decision.inputs));
    const target: (number | null)[] = decisions.map((decision) => firstNumber(decision.outputs[this.name]));
    const styles = getComputedStyle(this);
    const series: TimelineSeries[] = [
      { label: this.t("twinDetail.signal"), values: signal, stroke: styles.getPropertyValue("--wa-color-brand-60").trim() || "#36c" },
      { label: this.t("twinDetail.target"), values: target, stroke: styles.getPropertyValue("--wa-color-warning-60").trim() || "#c80" },
    ];
    return html`<cofy-timeline-chart .timestamps=${timestamps} .series=${series}></cofy-timeline-chart>`;
  }
}

/** The first numeric value in a signal or target, whichever field carries it. */
function firstNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (value !== null && typeof value === "object") {
    for (const member of Object.values(value as Record<string, unknown>)) {
      if (typeof member === "number" && Number.isFinite(member)) return member;
    }
  }
  return null;
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-twin-detail": CofyTwinDetail;
  }
}
