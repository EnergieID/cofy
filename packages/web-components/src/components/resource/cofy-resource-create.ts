import { provide } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { EditableValue, type CatalogEntry, type IntegrationRef, type ProblemError, type ResourceSettings } from "@cofy/frontend-sdk";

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
import { fittingResourceExists, seedFromSchema } from "../form/schema/defaults.js";
import { heldTypesOf } from "../form/schema/held.js";

/**
 * Creates a resource of one kind - and, for a kind holding several types, such as a source, holding one type - starting
 * from a skeleton derived from its schema, like `cofy-module-create`.
 */
@customElement("cofy-resource-create")
export class CofyResourceCreate extends CofyElement {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  // Provided, so the reference fields in the form list this community's resources.
  @provide({ context: communitySlugContext })
  @property({ type: String })
  public slug = "";

  /** The kind of resource it creates. */
  @property({ type: String }) public kind = "";
  /** For a kind holding several types, the type it holds. */
  @property({ type: String }) public held = "";
  /** The integration what it holds reads from; empty for the one named after its type. */
  @property({ type: String }) public integration = "";

  @state() private draft: EditableValue<ResourceSettings> | null = null;
  @state() private saving = false;
  @state() private error: ProblemError | null = null;
  @state() private mode: ModuleFormMode = "form";

  public override willUpdate(changed: Map<string, unknown>): void {
    if (changed.has("slug") || changed.has("kind") || changed.has("held") || changed.has("integration")) this.draft = null;
    // Rendering without a draft reads the catalog it waits for, so its arrival comes back here.
    if (this.draft === null) this.start();
  }

  public override render(): TemplateResult {
    const entry = this.entry();
    const { draft } = this;
    if (entry === undefined || draft === null) {
      const error = this.cofy?.resourceCatalog.error(this.slug) ?? null;
      return error !== null
        ? html`<cofy-problem-details .problem=${error}></cofy-problem-details>`
        : html`<div class="wa-stack">${Array.from({ length: 4 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }

    const blocked = !draft.valid || this.saving;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("resourceCreate.title", { type: this.held || this.kind })}</span>
          <wa-button slot="actions" appearance="plain" @click=${(): void => this.toggleMode()}>
            ${this.mode === "form" ? this.t("form.viewAsYaml") : this.t("form.viewAsForm")}
          </wa-button>
        </cofy-heading>

        ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}

        <cofy-module-form
          .catalog=${[entry]}
          .value=${draft.current}
          .issues=${draft.issues}
          .mode=${this.mode}
          typeLabel=${this.t("form.resourceKind")}
          locked
          @module-form-change=${(e: CustomEvent<{ value: ResourceSettings }>): void => this.onFormChange(e)}
        ></cofy-module-form>

        <footer class="wa-split">
          <div class="wa-cluster">
            <wa-button variant="brand" ?disabled=${blocked} @click=${(): void => void this.create()}>
              ${this.saving ? this.t("resourceCreate.creating") : this.t("resourceCreate.submit")}
            </wa-button>
            <wa-button appearance="plain" @click=${(): void => this.cancel()}>${this.t("resourceCreate.cancel")}</wa-button>
          </div>
          ${draft.issues.length === 0 ? nothing : html`<wa-badge variant="danger">${this.t("form.savingBlocked")}</wa-badge>`}
        </footer>
      </div>
    `;
  }

  private entry(): CatalogEntry | undefined {
    return this.slug === "" ? undefined : this.cofy?.resourceCatalog.all(this.slug)?.find((entry) => entry.type === this.kind);
  }

  /** Start from a skeleton of the kind, holding the chosen type, once the community's catalog is loaded. */
  private start(): void {
    const entry = this.entry();
    if (entry === undefined) return;
    const uses = fittingResourceExists(this.cofy, this.slug);
    const seeded = seedFromSchema(entry.schema, entry.schema, uses) as Record<string, unknown>;
    const held = heldTypesOf(entry).find((type) => type.type === this.held);
    const value =
      held === undefined
        ? seeded["value"]
        : { ...(seedFromSchema(held.schema, held.schema, uses) as object), type: held.type, ...this.integrationRef(held.integration) };
    const draft = new EditableValue<ResourceSettings>({ ...seeded, type: this.kind, name: "", value });
    draft.check(entry.schema);
    this.draft = draft;
  }

  /** The reference to the integration it was asked to read from, left out for the default, named after its type. */
  private integrationRef(type: string | undefined): { integration?: IntegrationRef } {
    return type === undefined || this.integration === "" || this.integration === type
      ? {}
      : { integration: { type: "integration", name: this.integration } };
  }

  private onFormChange(event: CustomEvent<{ value: ResourceSettings }>): void {
    const { draft } = this;
    const entry = this.entry();
    if (draft === null || entry === undefined) return;
    this.error = null;
    draft.set(event.detail.value);
    draft.check(entry.schema);
  }

  private async create(): Promise<void> {
    const { draft, cofy } = this;
    if (draft === null || cofy === undefined) return;

    this.saving = true;
    this.error = null;
    try {
      const created = await cofy.resources.create(this.slug, draft.current);
      this.dispatchEvent(
        new CustomEvent("resource-created", { detail: { slug: this.slug, name: created.name }, bubbles: true, composed: true }),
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

  private toggleMode(): void {
    this.mode = this.mode === "form" ? "yaml" : "form";
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-resource-create": CofyResourceCreate;
  }
}
