import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import { live } from "lit/directives/live.js";
import {
  integrationName,
  type CatalogOutput,
  type ModuleSettings,
  type ProblemError,
} from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/callout/callout.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";
import "@awesome.me/webawesome/dist/components/switch/switch.js";
import "@awesome.me/webawesome/dist/components/tooltip/tooltip.js";

import { CofyElement } from "../../cofy-element.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "../layout/cofy-heading.js";
import "../allowed/cofy-type-label.js";
import { isRecord } from "../form/schema/ref.js";
import { titleCase } from "../form/schema/summary.js";

/**
 * The ready-made modules one integration offers, a switch each: on, a module of the output's type and name exists,
 * serving the resource the integration offers under that name; off, it doesn't. The switch in the heading serves
 * or stops serving all of them at once.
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
      span.serve-all {
        display: flex;
        align-items: center;
        gap: var(--wa-space-s);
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
    const blocked = this.blockedNote();
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("integrationOutputs.title")}</span>
          <span slot="description">${this.t("integrationOutputs.description")}</span>
          ${outputs === undefined || outputs.length === 0
            ? nothing
            : html`<span slot="actions" class="serve-all">
                <span class="wa-body-s wa-color-text-quiet">${this.t("integrationOutputs.serveAll")}</span>
                <wa-switch
                  id="serve-all"
                  aria-label=${this.t("integrationOutputs.serveAll")}
                  .checked=${live(outputs.length > 0 && outputs.every((output) => this.active(output)))}
                  ?disabled=${blocked !== null || this.busy.size > 0}
                  @change=${(event: Event): void => {
                    void this.toggleAll((event.target as HTMLElement & { checked: boolean }).checked);
                  }}
                ></wa-switch>
                ${blocked === null ? nothing : html`<wa-tooltip for="serve-all">${blocked}</wa-tooltip>`}
              </span>`}
        </cofy-heading>
        ${this.error === null ? nothing : html`<cofy-problem-details .problem=${this.error}></cofy-problem-details>`}
        ${blocked === null ? nothing : html`<wa-callout variant="warning" data-blocked>${blocked}</wa-callout>`}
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
    const blocked = this.blockedNote();
    const toggleId = `toggle-${output.name}`;
    return html`<li data-key=${output.name}>
      <cofy-type-label type=${output.name} description=${output.description ?? ""}></cofy-type-label>
      <wa-switch
        id=${toggleId}
        aria-label=${this.t("integrationOutputs.switch", { name: titleCase(output.name) })}
        .checked=${live(active)}
        ?disabled=${blocked !== null || this.busy.has(output.name)}
        @change=${(event: Event): void => {
          void this.toggle(output, (event.target as HTMLElement & { checked: boolean }).checked);
        }}
      ></wa-switch>
      ${blocked === null ? nothing : html`<wa-tooltip for=${toggleId}>${blocked}</wa-tooltip>`}
    </li>`;
  }

  /** Why the outputs can't be switched on now, in a warning above the list and on hovering the switches; `null` when they can. */
  private blockedNote(): string | null {
    if (this.needsSetup()) return this.t("integrationOutputs.needsSetup");
    if (!this.may()) return this.t("integrationOutputs.noPermission");
    return null;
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
   * Whether the integration has no `setup` yet: its type's schema has one, but this integration doesn't. Its
   * outputs read the setup through the offered resources, so there is nothing to serve until it is configured.
   */
  private needsSetup(): boolean {
    const { cofy, slug, name } = this;
    if (cofy === undefined || slug === "" || name === "") return false;
    const integration = cofy.integrations.get(slug, name);
    const entry = cofy.integrationCatalog.all(slug)?.find((candidate) => candidate.type === integration?.type);
    const properties = isRecord(entry?.schema) ? entry.schema["properties"] : undefined;
    if (integration === undefined || !isRecord(properties) || !("setup" in properties)) return false;
    return !isRecord(integration["setup"]);
  }

  /**
   * The name the integration offers the output's resource under in this community: the output's own for the
   * integration named after its type, prefixed with the integration's name for any other - the backend scopes
   * offered names the same way, so several instances of one type don't collide.
   */
  private resourceName(output: CatalogOutput): string {
    const integration = this.cofy.integrations.get(this.slug, this.name);
    if (integration === undefined) return output.name;
    const name = integrationName(integration);
    return name === integration.type ? output.name : `${name}-${output.name}`;
  }

  /** Whether a module of the output's type and name exists, serving the resource the integration offers by that name. */
  private active(output: CatalogOutput): boolean {
    const modules = this.cofy.modules.all(this.slug) ?? [];
    const name = this.resourceName(output);
    return modules.some(
      (module) =>
        module.type === output.module &&
        module.name === name &&
        canonical(module["source"]) === canonical({ type: "resource", name }),
    );
  }

  /** Serve or stop serving one output: create its module referencing the offered resource, or delete it. */
  private async toggle(output: CatalogOutput, on: boolean): Promise<void> {
    this.error = null;
    const name = this.resourceName(output);
    this.busy = new Set([...this.busy, output.name]);
    try {
      if (on) {
        const module = {
          type: output.module,
          name,
          source: { type: "resource", name },
        } as ModuleSettings;
        await this.cofy.modules.create(this.slug, module);
      } else {
        await this.cofy.modules.delete(this.slug, { type: output.module, name });
      }
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.busy = new Set([...this.busy].filter((name) => name !== output.name));
    }
  }

  /** Serve or stop serving every output at once. */
  private async toggleAll(on: boolean): Promise<void> {
    const outputs = this.outputs() ?? [];
    this.busy = new Set(outputs.map((output) => output.name));
    try {
      for (const output of outputs) {
        if (this.active(output) !== on) await this.toggle(output, on);
      }
    } finally {
      this.busy = new Set();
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
