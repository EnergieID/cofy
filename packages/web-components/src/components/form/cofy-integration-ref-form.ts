import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";
import { integrationName, type IntegrationRef, type IntegrationSettings } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/option/option.js";
import "@awesome.me/webawesome/dist/components/select/select.js";

import { utilityStyles } from "../../theme/utility-styles.js";
import { CofyFormField } from "./form-field.js";
import { isRecord } from "./schema/ref.js";

/** The type of integration a field referencing one takes, from its schema's `x-integration`. */
export function integrationTypeOf(node: Record<string, unknown>): string | undefined {
  const integration = node["x-integration"];
  return isRecord(integration) && typeof integration["type"] === "string" ? integration["type"] : undefined;
}

/**
 * A field referencing one of the community's integrations of a type (an `x-integration` schema).
 *
 * Left empty, it reads from the integration named after its type, which is the one there usually is; only picking
 * another one names it. Labelled only for assistive technology, as it sits under the field's own label.
 */
@customElement("cofy-integration-ref-form")
export class CofyIntegrationRefForm extends CofyFormField {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  public override render(): TemplateResult {
    const type = integrationTypeOf(this.schema) ?? "";
    const options = this.slug === "" ? [] : (this.cofy?.integrations.ofType(this.slug, type) ?? []);
    // Disabled only when there is nothing else to pick, so a default that doesn't exist can still be changed.
    const chosen = this.chosen(type);
    return html`<wa-select
      class="wa-visually-hidden-label"
      label=${this.label}
      placeholder=${this.t("form.noIntegration", { type })}
      .value=${chosen}
      ?disabled=${options.every((integration) => integrationName(integration) === chosen)}
      lang=${this.i18n?.resolvedLanguage ?? "en"}
      @change=${(event: Event): void => this.emit(type, (event.target as HTMLElement & { value?: string }).value ?? "")}
    >
      ${repeat(
        options,
        (integration) => integrationName(integration),
        (integration) =>
          html`<wa-option value=${integrationName(integration)}>${this.optionLabel(integration)}</wa-option>`,
      )}
    </wa-select>`;
  }

  /** The name of the integration it reads from: the one it names, or the one named after its type. */
  private chosen(type: string): string {
    return isRecord(this.value) && typeof this.value["name"] === "string" ? this.value["name"] : type;
  }

  private optionLabel(integration: IntegrationSettings): string {
    const name = integrationName(integration);
    return integration.description ? `${name} — ${integration.description}` : name;
  }

  private emit(type: string, name: string): void {
    // The one named after its type is the default, which is left out of the settings.
    const value: IntegrationRef = name === type ? {} : { type: "integration", name };
    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-ref-form": CofyIntegrationRefForm;
  }
}
