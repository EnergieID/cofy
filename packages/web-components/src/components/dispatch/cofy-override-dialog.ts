import { consume } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import type { OverrideRequest, OverrideScope, ProblemError } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/dialog/dialog.js";
import "@awesome.me/webawesome/dist/components/input/input.js";
import "@awesome.me/webawesome/dist/components/select/select.js";
import "@awesome.me/webawesome/dist/components/option/option.js";
import "@awesome.me/webawesome/dist/components/textarea/textarea.js";
import "../cofy-problem-details.js";

import { CofyElement } from "../../cofy-element.js";
import { communitySlugContext } from "../../context.js";
import { utilityStyles } from "../../theme/utility-styles.js";

const SCOPE_KINDS: OverrideScope["kind"][] = ["asset", "group", "signal", "community"];

/**
 * Asks for an override: what it applies to, the state to hold, why, and until when - an end time is
 * required, the API refuses an open-ended one. The dispatcher then decides it: active, or rejected
 * with a reason, both visible in the list.
 *
 * Opened and closed by its host through `open`; reports `override-saved` once stored and
 * `dialog-closed` when dismissed.
 */
@customElement("cofy-override-dialog")
export class CofyOverrideDialog extends CofyElement {
  public static override styles = [
    utilityStyles,
    css`
      :host {
        display: contents;
      }
    `,
  ];

  @consume({ context: communitySlugContext, subscribe: true })
  @state()
  public slug = "";

  @property({ type: Boolean }) public open = false;

  @state() private kind: OverrideScope["kind"] = "asset";
  @state() private name = "";
  @state() private target = "";
  @state() private reason = "";
  /** The end time as the datetime-local input holds it, `YYYY-MM-DDTHH:mm`. */
  @state() private endAt = "";
  @state() private saving = false;
  @state() private error: ProblemError | null = null;
  /** The target field's own failure: not JSON - a local error, not the API's answer. */
  @state() private targetError = false;

  public override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("open") && this.open) {
      this.kind = "asset";
      this.name = "";
      this.target = "";
      this.reason = "";
      // An hour from now, as the input holds it: the shortest useful override, not a guess at one.
      const soon = new Date(Date.now() + 3_600_000);
      this.endAt = toLocalInput(soon);
      this.saving = false;
      this.error = null;
    }
  }

  public override render(): TemplateResult {
    return html`
      <wa-dialog label=${this.t("overrideDialog.title")} ?open=${this.open} @wa-hide=${(event: Event): void => this.onHide(event)}>
        <div class="wa-stack">
          ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}
          <wa-select
            label=${this.t("overrideDialog.scope")}
            .value=${this.kind}
            @change=${(event: Event): void => {
              this.kind = this.inputValue(event) as OverrideScope["kind"];
            }}
          >
            ${SCOPE_KINDS.map(
              (kind): TemplateResult => html`<wa-option value=${kind}>${this.t(`overrideDialog.kinds.${kind}`)}</wa-option>`,
            )}
          </wa-select>
          <wa-input
            label=${this.t("overrideDialog.name")}
            hint=${this.kind === "community" ? this.t("overrideDialog.nameCommunityHint") : this.t("overrideDialog.nameHint")}
            ?disabled=${this.kind === "community"}
            .value=${this.kind === "community" ? this.slug : this.name}
            @input=${(event: Event): void => {
              this.name = this.inputValue(event);
            }}
          ></wa-input>
          <wa-textarea
            label=${this.t("overrideDialog.target")}
            hint=${this.t("overrideDialog.targetHint")}
            rows="3"
            ?data-invalid=${this.targetError}
            .value=${this.target}
            @input=${(event: Event): void => {
              this.target = this.inputValue(event);
              this.targetError = false;
            }}
          ></wa-textarea>
          ${this.targetError ? html`<p class="wa-color-text-danger">${this.t("overrideDialog.targetNotJson")}</p>` : nothing}
          <wa-input
            label=${this.t("overrideDialog.reason")}
            required
            .value=${this.reason}
            @input=${(event: Event): void => {
              this.reason = this.inputValue(event);
            }}
          ></wa-input>
          <wa-input
            type="datetime-local"
            label=${this.t("overrideDialog.endAt")}
            hint=${this.t("overrideDialog.endAtHint")}
            required
            .value=${this.endAt}
            @input=${(event: Event): void => {
              this.endAt = this.inputValue(event);
            }}
          ></wa-input>
        </div>
        <wa-button slot="footer" appearance="plain" @click=${(): void => this.close()}>
          ${this.t("overrideDialog.cancel")}
        </wa-button>
        <wa-button
          slot="footer"
          variant="brand"
          ?disabled=${this.reason.trim() === "" || this.endAt === "" || this.saving}
          @click=${(): void => void this.save()}
        >
          ${this.saving ? this.t("overrideDialog.saving") : this.t("overrideDialog.request")}
        </wa-button>
      </wa-dialog>
    `;
  }

  private async save(): Promise<void> {
    this.saving = true;
    this.error = null;
    try {
      let parsed: Record<string, unknown> | null = null;
      if (this.target.trim() !== "") {
        let value: unknown;
        try {
          value = JSON.parse(this.target);
        } catch {
          // Not JSON: a local error on the field, not a request to send.
          this.targetError = true;
          this.saving = false;
          return;
        }
        if (value !== null && typeof value === "object" && !Array.isArray(value)) parsed = value as Record<string, unknown>;
        else parsed = { value };
      }
      const request: OverrideRequest = {
        scope: { kind: this.kind, name: this.kind === "community" ? this.slug : this.name },
        target: parsed,
        reason: this.reason.trim(),
        end_at: new Date(this.endAt).toISOString(),
      };
      await this.cofy.dispatch.requestOverride(this.slug, request);
      this.dispatchEvent(new CustomEvent("override-saved", { bubbles: true, composed: true }));
      this.close();
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.saving = false;
    }
  }

  private onHide(event: Event): void {
    event.stopPropagation();
    this.dispatchEvent(new CustomEvent("dialog-closed", { bubbles: true, composed: true }));
  }

  private close(): void {
    this.dispatchEvent(new CustomEvent("dialog-closed", { bubbles: true, composed: true }));
  }

  private inputValue(event: Event): string {
    return (event.target as HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement).value;
  }
}

/** A date as a datetime-local input holds it, in the browser's own timezone. */
function toLocalInput(date: Date): string {
  const pad = (value: number): string => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-override-dialog": CofyOverrideDialog;
  }
}
