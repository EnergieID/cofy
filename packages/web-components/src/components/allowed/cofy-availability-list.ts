import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, state } from "lit/decorators.js";
import type { TypeAvailability } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";

import { CofyElement } from "../../cofy-element.js";
import { cardGridStyles } from "../../theme/card-grid.js";
import { rowListStyles } from "../../theme/row-list.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cards/cofy-collapsible-card.js";
import { titleCase } from "../form/schema/summary.js";
import "../layout/cofy-heading.js";
import "../cofy-problem-details.js";
import "./cofy-availability-dialog.js";
import "./cofy-type-label.js";
import { groupTypes, typeKey } from "./groups.js";

/**
 * Every type, with which communities may use it, each changed in a dialog - for a system admin.
 *
 * A card per integration says where the integration is available, and opens to what it offers; then a card of the other
 * sources, and one of the module types.
 */
@customElement("cofy-availability-list")
export class CofyAvailabilityList extends CofyElement {
  public static override styles = [
    cardGridStyles,
    rowListStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
      .summary {
        color: var(--wa-color-text-quiet);
        white-space: nowrap;
      }
    `,
  ];

  /** The type whose availability is being changed in the dialog. */
  @state() private editing: TypeAvailability | null = null;

  public override render(): TemplateResult | typeof nothing {
    if (this.cofy === undefined) return nothing;

    const types = this.cofy.typeAvailability.all();
    const error = this.cofy.typeAvailability.error();

    if (error != null) return html`<cofy-problem-details .problem=${error}></cofy-problem-details>`;
    if (types === undefined) {
      return html`<div class="wa-stack">${Array.from({ length: 4 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    const { integrations, others, modules } = groupTypes(types);
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("availabilityList.title")}</span>
          <span slot="description">${this.t("availabilityList.description")}</span>
        </cofy-heading>

        <div class="cards">
          ${integrations.map(
            ({ integration, self, offered }) => html`<cofy-collapsible-card
              data-integration=${integration}
              heading=${titleCase(integration)}
              description=${self?.description ?? ""}
              .count=${offered.length}
              ?empty=${offered.length === 0}
            >
              ${self === undefined
                ? nothing
                : html`<wa-button slot="action" appearance="plain" size="small" @click=${(): void => this.edit(self)}>
                    ${this.summary(self)}
                  </wa-button>`}
              ${this.rows(offered)}
            </cofy-collapsible-card>`,
          )}
          ${this.card("others", this.t("availabilityList.others"), others)}
          ${this.card("modules", this.t("availabilityList.modules"), modules)}
        </div>
      </div>

      <cofy-availability-dialog
        .open=${this.editing !== null}
        .availability=${this.editing}
        @dialog-closed=${(): void => {
          this.editing = null;
        }}
        @availability-saved=${(): void => {
          this.editing = null;
        }}
      ></cofy-availability-dialog>
    `;
  }

  private card(key: string, heading: string, types: TypeAvailability[]): TemplateResult | typeof nothing {
    if (types.length === 0) return nothing;
    return html`<cofy-collapsible-card data-group=${key} heading=${heading} .count=${types.length}>
      ${this.rows(types)}
    </cofy-collapsible-card>`;
  }

  private rows(types: TypeAvailability[]): TemplateResult | typeof nothing {
    if (types.length === 0) return nothing;
    return html`<ul class="rows">
      ${types.map(
        (type) => html`<li
          data-key=${typeKey(type)}
          role="button"
          tabindex="0"
          @click=${(): void => this.edit(type)}
          @keydown=${(event: KeyboardEvent): void => this.onKeydown(event, type)}
        >
          <cofy-type-label type=${type.type} description=${type.description}></cofy-type-label>
          <span class="summary wa-caption-s">${this.summary(type)}</span>
        </li>`,
      )}
    </ul>`;
  }

  /** Where a type is available: by default, and how many communities are an exception to that. */
  private summary(type: TypeAvailability): string {
    const count = (type.exceptions ?? []).length;
    return this.t((type.default ?? true) ? "availabilityList.exceptIn" : "availabilityList.onlyIn", { count });
  }

  private onKeydown(event: KeyboardEvent, type: TypeAvailability): void {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    this.edit(type);
  }

  private edit(type: TypeAvailability): void {
    this.editing = type;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-availability-list": CofyAvailabilityList;
  }
}
