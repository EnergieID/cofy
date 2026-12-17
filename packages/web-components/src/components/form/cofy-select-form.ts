import { html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";

import "@awesome.me/webawesome/dist/components/option/option.js";
import "@awesome.me/webawesome/dist/components/select/select.js";

import { utilityStyles } from "../../theme/utility-styles.js";
import { CofyFormField } from "./form-field.js";
import { selectOptionsOf } from "./schema/select.js";
import { primitiveText } from "./schema/summary.js";

/**
 * A `format: "select"` field: a `wa-select` over the `x-options` the backend provided when it built
 * the schema, `{value, label}` pairs each - what is stored and what is shown can differ. Labelled only
 * for assistive technology, as it sits under its field's own label.
 */
@customElement("cofy-select-form")
export class CofySelectForm extends CofyFormField {
  public static override styles = [utilityStyles];

  public override render(): TemplateResult {
    const options = selectOptionsOf(this.schema) ?? [];

    return html`
      <wa-select
        class="wa-visually-hidden-label"
        label=${this.label}
        placeholder=${this.t("form.choose")}
        .value=${primitiveText(this.value)}
        lang=${this.i18n?.resolvedLanguage ?? "en"}
        ?required=${this.required}
        @change=${(event: Event): void => this.onChange(event)}
      >
        ${repeat(
          options,
          (option) => option.value,
          (option) => html`<wa-option value=${option.value}>${option.label}</wa-option>`,
        )}
      </wa-select>
    `;
  }

  private onChange(event: Event): void {
    const value = (event.target as HTMLElement & { value?: string }).value ?? "";
    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-select-form": CofySelectForm;
  }
}
