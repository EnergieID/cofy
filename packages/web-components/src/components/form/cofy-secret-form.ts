import { css, html } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import type { SecretValue } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/input/input.js";

import { utilityStyles } from "../../theme/utility-styles.js";
import { CofyFormField } from "./form-field.js";
import { isRecord } from "./schema/ref.js";

/**
 * A credential (an `x-secret` schema), written only: what is typed replaces the stored one, and nothing typed keeps it.
 *
 * A stored secret is only reported by its id, so the input starts out empty and says it keeps the secret; the id is
 * passed on with what is typed, which replaces it. Labelled only for assistive technology, as it sits under the field's
 * own label.
 */
@customElement("cofy-secret-form")
export class CofySecretForm extends CofyFormField {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  public override render(): TemplateResult {
    const typed = isRecord(this.value) && typeof this.value["value"] === "string" ? this.value["value"] : "";
    return html`<wa-input
      class="wa-visually-hidden-label"
      type="password"
      password-toggle
      autocomplete="off"
      label=${this.label}
      placeholder=${this.stored() === undefined ? this.t("form.secretNew") : this.t("form.secretKept")}
      .value=${typed}
      @input=${(event: Event): void => this.emit((event.target as HTMLElement & { value?: string }).value ?? "")}
    ></wa-input>`;
  }

  /** The id of the stored secret it keeps, if there is one. */
  private stored(): string | undefined {
    return isRecord(this.value) && typeof this.value["stored"] === "string" ? this.value["stored"] : undefined;
  }

  private emit(typed: string): void {
    const stored = this.stored();
    const value: SecretValue = { ...(stored === undefined ? {} : { stored }), ...(typed === "" ? {} : { value: typed }) };
    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-secret-form": CofySecretForm;
  }
}
