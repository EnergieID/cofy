import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { EditableValue, type AssetSettings, type CatalogEntry, type ProblemError } from "@cofy/frontend-sdk";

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
import type { ModuleFormMode } from "../module/cofy-module-form.js";
import { seedFromSchema } from "../form/schema/defaults.js";

/** Creates an asset of one type, with its credentials given for the first time. */
@customElement("cofy-asset-create")
export class CofyAssetCreate extends CofyElement {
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

  /** The type of asset it creates. */
  @property({ type: String }) public type = "";

  @state() private draft: EditableValue<AssetSettings> | null = null;
  @state() private saving = false;
  @state() private error: ProblemError | null = null;
  @state() private mode: ModuleFormMode = "form";

  public override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("slug") || changed.has("type")) this.draft = null;
    // Rendering without a draft reads the catalog it waits for, so its arrival comes back here.
    if (this.draft === null) this.start();
  }

  public override render(): TemplateResult {
    const entry = this.entry();
    const { draft } = this;
    if (entry === undefined || draft === null) {
      const error = this.cofy?.assetCatalog.error(this.slug) ?? null;
      return error !== null
        ? html`<cofy-problem-details .problem=${error}></cofy-problem-details>`
        : html`<div class="wa-stack">${Array.from({ length: 4 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    const blocked = !draft.valid || this.saving;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("assetCreate.title", { type: this.type })}</span>
          <span slot="description">${entry.description}</span>
        </cofy-heading>

        ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}

        <cofy-module-form
          .catalog=${[entry]}
          .value=${draft.current}
          .issues=${draft.issues}
          .mode=${this.mode}
          typeLabel=${this.t("form.assetType")}
          locked
          @module-form-change=${(e: CustomEvent<{ value: AssetSettings }>): void => this.onFormChange(e)}
        ></cofy-module-form>

        <footer class="wa-split">
          <div class="wa-cluster">
            <wa-button variant="brand" ?disabled=${blocked} @click=${(): void => void this.create()}>
              ${this.saving ? this.t("assetCreate.creating") : this.t("assetCreate.submit")}
            </wa-button>
            <wa-button appearance="plain" @click=${(): void => this.cancel()}>${this.t("assetCreate.cancel")}</wa-button>
          </div>
          ${draft.issues.length === 0 ? nothing : html`<wa-badge variant="danger">${this.t("form.savingBlocked")}</wa-badge>`}
        </footer>
      </div>
    `;
  }

  private entry(): CatalogEntry | undefined {
    return this.slug === "" ? undefined : this.cofy?.assetCatalog.all(this.slug)?.find((entry) => entry.type === this.type);
  }

  private start(): void {
    const entry = this.entry();
    if (entry === undefined) return;
    const seeded = seedFromSchema(entry.schema) as Record<string, unknown>;
    const draft = new EditableValue<AssetSettings>({ ...seeded, type: this.type, name: "" });
    draft.check(entry.schema);
    this.draft = draft;
  }

  private onFormChange(event: CustomEvent<{ value: AssetSettings }>): void {
    const { draft } = this;
    const entry = this.entry();
    if (draft === null || entry === undefined) return;
    this.error = null;
    const { name, ...rest } = event.detail.value;
    // An asset is named at create time; nothing may drop the name the form asks for.
    draft.set({ ...rest, name });
    draft.check(entry.schema);
  }

  private async create(): Promise<void> {
    const { draft, cofy } = this;
    if (draft === null || cofy === undefined) return;

    this.saving = true;
    this.error = null;
    try {
      const created = await cofy.assets.create(this.slug, draft.current);
      this.dispatchEvent(
        new CustomEvent("asset-created", {
          detail: { slug: this.slug, name: created.name },
          bubbles: true,
          composed: true,
        }),
      );
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.saving = false;
    }
  }

  private cancel(): void {
    this.dispatchEvent(new CustomEvent("create-cancelled", { bubbles: true, composed: true }));
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-asset-create": CofyAssetCreate;
  }
}
