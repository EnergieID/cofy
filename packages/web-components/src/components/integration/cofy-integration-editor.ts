import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { IntegrationDraft, type CatalogEntry, type IntegrationSettings, type ProblemError } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/badge/badge.js";
import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";

import { CofyElement } from "../../cofy-element.js";
import { communitySlugContext } from "../../context.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "../layout/cofy-heading.js";
import "../module/cofy-module-form.js";
import "./cofy-integration-status.js";

/**
 * Edits one integration, with whether it works beside its title. A secret is read as the id of the one stored, which
 * keeps it, so changing one is typing its new value.
 *
 * Reports `integration-updated` once a save is stored.
 */
@customElement("cofy-integration-editor")
export class CofyIntegrationEditor extends CofyElement {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @provide({ context: communitySlugContext })
  @property({ type: String })
  public slug = "";

  @property({ type: String }) public name = "";

  @state() private draft: IntegrationDraft | null = null;
  @state() private saveError: ProblemError | null = null;
  @state() private saved = false;

  public override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("slug") || changed.has("name") || changed.has("cofy")) this.close();
    // Rendering without a draft reads what it waits for, so its arrival comes back here.
    if (this.draft === null) this.open();
  }

  public override render(): TemplateResult {
    const { draft } = this;
    if (draft === null) {
      const error = this.cofy?.integrations.error(this.slug) ?? this.cofy?.integrationCatalog.error(this.slug) ?? null;
      return error !== null
        ? html`<cofy-problem-details .problem=${error}></cofy-problem-details>`
        : html`<div class="wa-stack">${Array.from({ length: 5 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    const entry = this.entry(draft.original.type);
    const blocked = !draft.valid || draft.renamed;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.name}</span>
          <span slot="description">${entry?.description ?? ""}</span>
          <cofy-integration-status slot="actions" .slug=${this.slug} .name=${this.name}></cofy-integration-status>
        </cofy-heading>

        ${this.saveError === null ? nothing : html`<cofy-problem-details .problem=${this.saveError}></cofy-problem-details>`}

        <cofy-module-form
          .catalog=${entry === undefined ? [] : [entry]}
          .value=${draft.current}
          .issues=${draft.issues}
          typeLabel=${this.t("form.integrationType")}
          locked
          @module-form-change=${(e: CustomEvent<{ value: IntegrationSettings }>): void => this.onFormChange(e)}
        ></cofy-module-form>

        <footer class="wa-split">
          <div class="wa-cluster">
            <wa-button variant="brand" ?disabled=${blocked || !draft.dirty || draft.saving} @click=${(): void => void this.save()}>
              ${draft.saving ? this.t("editor.saving") : this.t("editor.save")}
            </wa-button>
            <wa-button appearance="outlined" ?disabled=${!draft.dirty} @click=${(): void => this.reset()}>
              ${this.t("editor.discard")}
            </wa-button>
          </div>
          <div class="wa-cluster">
            <span class="wa-caption-s">
              ${draft.dirty ? this.t("editor.unsaved") : this.saved ? this.t("editor.saved") : this.t("editor.unchanged")}
            </span>
            ${draft.renamed ? html`<wa-badge variant="danger">${this.t("integrationEditor.renamed")}</wa-badge>` : nothing}
          </div>
        </footer>
      </div>
    `;
  }

  private entry(type: string): CatalogEntry | undefined {
    return this.cofy?.integrationCatalog.all(this.slug)?.find((entry) => entry.type === type);
  }

  private open(): void {
    const { slug, name, cofy } = this;
    if (slug === "" || name === "" || cofy === undefined) return;
    const stored = cofy.integrations.get(slug, name);
    if (stored === undefined || cofy.integrationCatalog.all(slug) === undefined) return;
    const draft = new IntegrationDraft(stored);
    this.check(draft);
    this.draft = draft;
  }

  private close(): void {
    this.draft = null;
    this.saveError = null;
    this.saved = false;
  }

  private check(draft: IntegrationDraft): void {
    const schema = this.entry(draft.original.type)?.schema;
    if (schema !== undefined) draft.check(schema);
  }

  private onFormChange(event: CustomEvent<{ value: IntegrationSettings }>): void {
    const { draft } = this;
    if (draft === null) return;
    // An integration without a name of its own keeps none: it is named after its type.
    const { name, ...rest } = event.detail.value;
    draft.set(name === "" || name === undefined || name === null ? rest : { ...rest, name });
    this.check(draft);
    this.saved = false;
  }

  private async save(): Promise<void> {
    const { draft, cofy } = this;
    if (draft === null || cofy === undefined) return;
    this.saveError = null;
    try {
      const saved = await draft.save(cofy.integrations, this.slug);
      this.draft = new IntegrationDraft(saved);
      this.check(this.draft);
      this.saved = true;
      this.dispatchEvent(new CustomEvent("integration-updated", { detail: { slug: this.slug, name: this.name }, bubbles: true, composed: true }));
    } catch (error) {
      this.saveError = error as ProblemError;
    }
  }

  private reset(): void {
    const { draft } = this;
    if (draft === null) return;
    draft.reset();
    this.check(draft);
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-editor": CofyIntegrationEditor;
  }
}
