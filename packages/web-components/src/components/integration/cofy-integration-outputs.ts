import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";
import {
  integrationName,
  type CatalogOutput,
  type ModuleSettings,
  type ProblemError,
  type Referable,
} from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/switch/switch.js";

import { CofyElement } from "../../cofy-element.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "../layout/cofy-heading.js";
import "../allowed/cofy-type-label.js";
import { heldTypesOf } from "../form/schema/held.js";
import { isRecord } from "../form/schema/ref.js";
import { referableOf } from "../form/schema/referable.js";
import { titleCase } from "../form/schema/summary.js";

/**
 * The ready-made modules one integration offers, a switch each: on, the module is created serving the output's
 * source; off, that module is deleted. A switch is on where a module of the output's type and name exists, serving
 * exactly that source.
 */
@customElement("cofy-integration-outputs")
export class CofyIntegrationOutputs extends CofyElement {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
      ul.rows {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
      }
      ul.rows li {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--wa-space-l);
        padding: var(--wa-space-s) 0;
      }
    `,
  ];

  @property({ type: String }) public slug = "";

  /** The name the integration is referred to by. */
  @property({ type: String }) public name = "";

  @state() private error: ProblemError | null = null;
  @state() private busy: ReadonlySet<string> = new Set();

  public override render(): TemplateResult {
    const outputs = this.outputs();
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("integrationOutputs.title")}</span>
          <span slot="description">${this.t("integrationOutputs.description")}</span>
        </cofy-heading>
        ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}
        ${outputs === undefined
          ? html`<div class="wa-stack">${Array.from({ length: 3 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`
          : outputs.length === 0
            ? nothing
            : html`<ul class="rows">${outputs.map((output) => this.row(output))}</ul>`}
      </div>
    `;
  }

  private row(output: CatalogOutput): TemplateResult {
    const active = this.active(output);
    const blocked = this.blocked(output);
    return html`<li data-key=${output.name}>
      <cofy-type-label
        type=${output.name}
        description=${output.description + (blocked === null ? "" : ` ${blocked}`)}
      ></cofy-type-label>
      <wa-switch
        aria-label=${this.t("integrationOutputs.switch", { name: titleCase(output.name) })}
        .checked=${live(active)}
        ?disabled=${blocked !== null || this.busy.has(output.name) || !this.may()}
        @change=${(event: Event): void => {
          void this.toggle(output, (event.target as HTMLElement & { checked: boolean }).checked);
        }}
      ></wa-switch>
    </li>`;
  }

  /** The outputs the integration's type offers, `undefined` while its catalog is loading. */
  private outputs(): CatalogOutput[] | undefined {
    const { cofy, slug, name } = this;
    if (cofy === undefined || slug === "" || name === "") return undefined;
    const integration = cofy.integrations.get(slug, name);
    const entry = cofy.integrationCatalog.all(slug)?.find((candidate) => candidate.type === integration?.type);
    if (integration === undefined || entry === undefined) return undefined;
    return entry.outputs ?? [];
  }

  /** Whether the person logged in may serve or stop serving the modules. */
  private may(): boolean {
    return (
      this.cofy.session.can("create", "modules", this.slug) || this.cofy.session.can("delete", "modules", this.slug)
    );
  }

  /**
   * The source a module of this output serves: the output's own, with the integration this page's one referred to,
   * and every field defaulting to a resource reference linked to the one fitting resource, by name - an empty
   * reference left in would resolve to whatever resource exists by the time the community is built.
   */
  private sourceOf(output: CatalogOutput): Record<string, unknown> {
    const source: Record<string, unknown> = { ...output.source };
    if (output.integration !== null && output.integration !== undefined) {
      const integration = this.cofy.integrations.get(this.slug, this.name);
      if (integration !== undefined) source["integration"] = { type: "integration", name: integrationName(integration) };
    }
    for (const [field, referable] of this.referableFields(output)) {
      const fitting = this.cofy.resources.fitting(this.slug, referable);
      if (fitting.length === 1) source[field] = { type: "resource", name: fitting[0]!.name };
    }
    return source;
  }

  /**
   * Why an output can't be switched on now: a field it needs a resource for has none to pick, or several.
   * `null` when it can.
   */
  private blocked(output: CatalogOutput): string | null {
    for (const [, referable] of this.referableFields(output)) {
      const count = this.cofy.resources.fitting(this.slug, referable).length;
      if (count === 0) return this.t("integrationOutputs.needsResource", { kind: referable.kind });
      if (count > 1) return this.t("integrationOutputs.ambiguous", { kind: referable.kind });
    }
    return null;
  }

  /** The source schema's fields that default to a reference to a resource, as `{field: what it accepts}`. */
  private referableFields(output: CatalogOutput): [string, Referable][] {
    const schema = this.sourceSchema(output);
    const properties = isRecord(schema) ? schema["properties"] : undefined;
    if (!isRecord(properties)) return [];
    return Object.entries(properties).flatMap(([field, property]) => {
      if (!isRecord(property)) return [];
      const referable = referableOf(property);
      const fallback = property["default"];
      // Only a field whose default is the empty resource reference - the one that would otherwise resolve on its own.
      if (referable === undefined || !isRecord(fallback) || fallback["type"] !== "resource") return [];
      return [[field, referable] as [string, Referable]];
    });
  }

  /** The schema of the output's source type, from the source kind's catalog entry. */
  private sourceSchema(output: CatalogOutput): unknown {
    const sourceType = isRecord(output.source) ? output.source["type"] : undefined;
    const kind = this.cofy.resourceCatalog.all(this.slug)?.find((entry) => entry.type === "source");
    if (kind === undefined || typeof sourceType !== "string") return undefined;
    return heldTypesOf(kind).find((held) => held.type === sourceType)?.schema;
  }

  /** Whether a module of the output's type and name exists, serving exactly the output's source. */
  private active(output: CatalogOutput): boolean {
    const modules = this.cofy.modules.all(this.slug) ?? [];
    const expected = canonical(this.sourceOf(output));
    return modules.some(
      (module) =>
        module.type === output.module && module.name === output.name && canonical(module["source"]) === expected,
    );
  }

  private async toggle(output: CatalogOutput, on: boolean): Promise<void> {
    this.error = null;
    this.busy = new Set([...this.busy, output.name]);
    try {
      if (on) {
        const module = { type: output.module, name: output.name, source: this.sourceOf(output) } as ModuleSettings;
        await this.cofy.modules.create(this.slug, module);
      } else {
        await this.cofy.modules.delete(this.slug, { type: output.module, name: output.name });
      }
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.busy = new Set([...this.busy].filter((name) => name !== output.name));
    }
  }
}

/** A value as JSON with its object keys sorted, so two equal values always stringify the same. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (isRecord(value)) {
    return `{${Object.keys(value)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-outputs": CofyIntegrationOutputs;
  }
}
