import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { Override, OverrideState, ProblemError } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/badge/badge.js";
import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/format-date/format-date.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/scroller/scroller.js";

import { CofyElement } from "../../cofy-element.js";
import { communitySlugContext } from "../../context.js";
import { tableStyles } from "../../theme/table.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../layout/cofy-heading.js";
import "../cofy-problem-details.js";
import "./cofy-override-dialog.js";

/** The badge variant per override state: the dispatcher's decision is what an operator reads first. */
const STATE_VARIANT: Record<OverrideState, "neutral" | "success" | "warning" | "danger"> = {
  requested: "neutral",
  active: "success",
  rejected: "danger",
  cancelled: "neutral",
};

/** Whether an override in this state can still be cancelled. */
const CANCELLABLE: ReadonlySet<OverrideState> = new Set(["requested", "active"]);

/**
 * A community's overrides: what was requested, what the dispatcher decided (active, or rejected with
 * its reason), and what was cancelled. New ones are asked for through the dialog; requested or
 * active ones can be cancelled here.
 */
@customElement("cofy-override-list")
export class CofyOverrideList extends CofyElement {
  public static override styles = [
    tableStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
      th.actions,
      td.actions {
        inline-size: 1%;
        white-space: nowrap;
        text-align: end;
      }
    `,
  ];

  // Provided, so the dialog requests for this community.
  @provide({ context: communitySlugContext })
  @property({ type: String })
  public slug = "";

  @state() private overrides: Override[] | undefined = undefined;
  @state() private error: ProblemError | null = null;
  @state() private dialogOpen = false;
  @state() private cancelling: string | null = null;

  public override connectedCallback(): void {
    super.connectedCallback();
    void this.refresh();
  }

  /** Re-read the overrides from the community's API. */
  public async refresh(): Promise<void> {
    if (this.cofy === undefined || this.slug === "") return;
    try {
      this.overrides = await this.cofy.dispatch.overrides(this.slug);
      this.error = null;
    } catch (error) {
      this.error = error as ProblemError;
    }
  }

  public override render(): TemplateResult | typeof nothing {
    if (this.cofy === undefined || this.slug === "") return nothing;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("overrideList.title")}</span>
          <span slot="description">${this.t("overrideList.description")}</span>
          <wa-button slot="actions" variant="brand" @click=${(): void => { this.dialogOpen = true; }}>
            ${this.t("overrideList.add")}
          </wa-button>
        </cofy-heading>

        ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}

        ${this.overrides === undefined
          ? html`<div class="wa-stack">
              ${Array.from({ length: 3 }, () => html`<wa-skeleton></wa-skeleton>`)}
            </div>`
          : html`<wa-scroller>
              <table>
                <thead>
                  <tr>
                    <th scope="col">${this.t("overrideList.columns.scope")}</th>
                    <th scope="col">${this.t("overrideList.columns.layer")}</th>
                    <th scope="col">${this.t("overrideList.columns.state")}</th>
                    <th scope="col">${this.t("overrideList.columns.reason")}</th>
                    <th scope="col">${this.t("overrideList.columns.requested")}</th>
                    <th scope="col">${this.t("overrideList.columns.ends")}</th>
                    <th scope="col" class="actions"><span class="wa-visually-hidden">${this.t("overrideList.columns.actions")}</span></th>
                  </tr>
                </thead>
                <tbody>
                  ${this.overrides.length === 0
                    ? html`<tr class="empty">
                        <td class="secondary" colspan="7">${this.t("overrideList.empty")}</td>
                      </tr>`
                    : this.overrides.map((override): TemplateResult => this.row(override))}
                </tbody>
              </table>
            </wa-scroller>`}
      </div>

      <cofy-override-dialog
        ?open=${this.dialogOpen}
        @override-saved=${(): void => {
          this.dialogOpen = false;
          void this.refresh();
        }}
        @dialog-closed=${(): void => {
          this.dialogOpen = false;
        }}
      ></cofy-override-dialog>
    `;
  }

  private row(override: Override): TemplateResult {
    return html`
      <tr>
        <td>${override.scope.kind}:${override.scope.name}</td>
        <td>${override.layer}</td>
        <td>
          <wa-badge variant=${STATE_VARIANT[override.state]}>${this.t(`overrideList.states.${override.state}`)}</wa-badge>
          ${override.decided_reason === null
            ? nothing
            : html`<br /><span class="secondary">${override.decided_reason}</span>`}
        </td>
        <td>${override.reason}</td>
        <td>
          ${override.requested_by ?? "—"}<br />
          <wa-format-date date=${override.requested_at}></wa-format-date>
        </td>
        <td><wa-format-date date=${override.end_at}></wa-format-date></td>
        <td class="actions">
          ${CANCELLABLE.has(override.state)
            ? html`<wa-button
                appearance="plain"
                ?disabled=${this.cancelling === override.id}
                @click=${(): void => void this.cancel(override)}
              >
                ${this.t("overrideList.cancel")}
              </wa-button>`
            : nothing}
        </td>
      </tr>
    `;
  }

  private async cancel(override: Override): Promise<void> {
    this.cancelling = override.id;
    try {
      await this.cofy.dispatch.cancelOverride(this.slug, override.id);
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.cancelling = null;
      await this.refresh();
    }
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-override-list": CofyOverrideList;
  }
}
