import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { CommunityTypeAvailability, ProblemError, TypeId } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/switch/switch.js";

import { CofyElement } from "../../cofy-element.js";
import { cardGridStyles } from "../../theme/card-grid.js";
import { rowListStyles } from "../../theme/row-list.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cards/cofy-collapsible-card.js";
import { titleCase } from "../form/schema/summary.js";
import "../layout/cofy-heading.js";
import "../cofy-problem-details.js";
import "./cofy-type-label.js";
import { groupTypes, typeKey } from "./groups.js";

/**
 * Every type, each with a switch allowing it to a community or not - for a system admin.
 *
 * A card per integration switches the integration on or off, and opens to what it offers, each switched on its own; then
 * a card of the other sources, and one of the module types.
 */
@customElement("cofy-allowed-type-list")
export class CofyAllowedTypeList extends CofyElement {
  public static override styles = [
    cardGridStyles,
    rowListStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @property({ type: String }) public slug = "";

  /** The types whose change is under way, by group and type, so their switches can't be changed again before it is done. */
  @state() private changing: ReadonlySet<string> = new Set();
  @state() private changeError: ProblemError | null = null;

  public override render(): TemplateResult | typeof nothing {
    if (this.cofy === undefined || this.slug === "") return nothing;

    const types = this.cofy.communityTypeAvailability.all(this.slug);
    const error = this.changeError ?? this.cofy.communityTypeAvailability.error(this.slug);

    if (error != null) return html`<cofy-problem-details .problem=${error}></cofy-problem-details>`;
    if (types === undefined) {
      return html`<div class="wa-stack">${Array.from({ length: 4 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    const { integrations, others, modules } = groupTypes(types);
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("allowedTypeList.title")}</span>
          <span slot="description">${this.t("allowedTypeList.description")}</span>
        </cofy-heading>

        <div class="cards">
          ${integrations.map(
            ({ integration, self, offered }) => html`<cofy-collapsible-card
              data-integration=${integration}
              heading=${titleCase(integration)}
              description=${self?.description ?? ""}
              .count=${offered.length}
              ?empty=${offered.length === 0}
              ?muted=${self !== undefined && !self.allowed}
            >
              ${self === undefined ? nothing : html`<span slot="action">${this.switch(self)}</span>`}
              ${this.rows(offered, self === undefined || self.allowed)}
            </cofy-collapsible-card>`,
          )}
          ${this.card("others", this.t("allowedTypeList.others"), others)}
          ${this.card("modules", this.t("allowedTypeList.modules"), modules)}
        </div>
      </div>
    `;
  }

  private card(key: string, heading: string, types: CommunityTypeAvailability[]): TemplateResult | typeof nothing {
    if (types.length === 0) return nothing;
    return html`<cofy-collapsible-card data-group=${key} heading=${heading} .count=${types.length}>
      ${this.rows(types, true)}
    </cofy-collapsible-card>`;
  }

  /** A row per type, switched on its own while *switchable*: while the integration it belongs to is allowed. */
  private rows(types: CommunityTypeAvailability[], switchable: boolean): TemplateResult | typeof nothing {
    if (types.length === 0) return nothing;
    return html`<ul class="rows">
      ${types.map(
        (type) => html`<li data-key=${typeKey(type)}>
          <cofy-type-label type=${type.type} description=${type.description}></cofy-type-label>
          ${this.switch(type, !switchable)}
        </li>`,
      )}
    </ul>`;
  }

  private switch(type: CommunityTypeAvailability, disabled = false): TemplateResult {
    return html`<wa-switch
      aria-label=${this.t("allowedTypeList.allow", { type: titleCase(type.type) })}
      .checked=${type.allowed}
      ?disabled=${disabled || this.changing.has(typeKey(type))}
      @change=${(event: Event): void => {
        void this.change(type, (event.target as HTMLElement & { checked: boolean }).checked);
      }}
    ></wa-switch>`;
  }

  private async change(id: TypeId, allowed: boolean): Promise<void> {
    this.changing = new Set([...this.changing, typeKey(id)]);
    this.changeError = null;
    try {
      await this.cofy.communityTypeAvailability.setAllowed(this.slug, { group: id.group, type: id.type }, allowed);
    } catch (error) {
      this.changeError = error as ProblemError;
    } finally {
      this.changing = new Set([...this.changing].filter((changing) => changing !== typeKey(id)));
    }
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-allowed-type-list": CofyAllowedTypeList;
  }
}
