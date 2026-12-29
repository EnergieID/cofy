import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property, state } from "lit/decorators.js";
import {
  integrationName,
  type IntegrationSettings,
  type ProblemError,
  type ResourceTemplate,
} from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/button/button.js";
import "@awesome.me/webawesome/dist/components/details/details.js";
import "@awesome.me/webawesome/dist/components/skeleton/skeleton.js";

import { CofyElement } from "../../cofy-element.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import "../cofy-problem-details.js";
import "../layout/cofy-heading.js";

/**
 * The resources one integration's type provides as templates, each with a button to add it: stored as a real
 * resource of the community, which then shows up in what the integration offers below. Templates whose resource
 * exists are left out; one button adds all that are left, and the one-by-one adds sit collapsed as advanced.
 */
@customElement("cofy-integration-templates")
export class CofyIntegrationTemplates extends CofyElement {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    css`
      :host {
        display: block;
      }
      ul {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: var(--wa-space-s);
      }
      li {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: var(--wa-space-l);
      }
      span.description {
        color: var(--wa-color-text-quiet);
        font-size: var(--wa-font-size-s);
      }
    `,
  ];

  @property({ type: String }) public slug = "";

  /** The name the integration is referred to by. */
  @property({ type: String }) public name = "";

  @state() private error: ProblemError | null = null;
  @state() private busy = false;

  public override render(): TemplateResult | typeof nothing {
    const loaded = this.load();
    if (loaded === undefined) {
      return html`<div class="wa-stack">${Array.from({ length: 2 }, () => html`<wa-skeleton></wa-skeleton>`)}</div>`;
    }
    const error = loaded.error ?? this.error;
    // A type providing no templates, or all of them added, shows no section at all.
    if (loaded.remaining.length === 0 && error === null) return nothing;
    return html`
      <div class="wa-stack">
        <cofy-heading>
          <span slot="title">${this.t("integrationTemplates.title")}</span>
          <span slot="description">${this.t("integrationTemplates.description")}</span>
          ${loaded.remaining.length === 0
            ? nothing
            : html`<wa-button
                slot="actions"
                variant="brand"
                appearance="plain"
                ?disabled=${this.busy || !this.mayAdd()}
                @click=${(): void => void this.add()}
              >
                ${this.t("integrationTemplates.addAll")}
              </wa-button>`}
        </cofy-heading>
        ${error === null ? nothing : html`<cofy-problem-details .problem=${error}></cofy-problem-details>`}
        ${loaded.remaining.length === 0
          ? nothing
          : html`
              <wa-details>
                <span slot="summary">${this.t("integrationTemplates.advanced")}</span>
                <ul>
                  ${loaded.remaining.map(
                    (template) => html`
                      <li>
                        <span>
                          <div>${template.name}</div>
                          ${template.description === undefined || template.description === null
                            ? nothing
                            : html`<span class="description">${template.description}</span>`}
                        </span>
                        <wa-button
                          appearance="plain"
                          size="small"
                          ?disabled=${this.busy || !this.mayAdd()}
                          @click=${(): void => void this.add(template.name)}
                        >
                          ${this.t("integrationTemplates.add")}
                        </wa-button>
                      </li>
                    `,
                  )}
                </ul>
              </wa-details>
            `}
      </div>
    `;
  }

  /** The templates whose resource doesn't exist yet, or the problem loading them; `undefined` while loading. */
  private load(): { remaining: ResourceTemplate[]; error: ProblemError | null } | undefined {
    const { cofy, slug } = this;
    if (cofy === undefined || slug === "" || this.name === "") return undefined;
    const error = cofy.integrations.error(slug) ?? cofy.integrationCatalog.error(slug) ?? cofy.resources.error(slug);
    if (error !== null) return { remaining: [], error };
    const integration = cofy.integrations.get(slug, this.name);
    const catalog = cofy.integrationCatalog.all(slug);
    const resources = cofy.resources.all(slug);
    if (integration === undefined || catalog === undefined || resources === undefined) return undefined;
    const templates = catalog.find((entry) => entry.type === integration.type)?.templates ?? [];
    const taken = new Set(resources.map((resource) => resource.name));
    return { remaining: templates.filter((template) => !taken.has(scopedName(integration, template))), error: null };
  }

  private mayAdd(): boolean {
    return this.cofy !== undefined && this.cofy.session.can("create", "resources", this.slug);
  }

  private async add(template?: string): Promise<void> {
    if (this.cofy === undefined) return;
    this.busy = true;
    this.error = null;
    try {
      await this.cofy.integrations.addResources(this.slug, this.name, template === undefined ? undefined : [template]);
    } catch (error) {
      this.error = error as ProblemError;
    } finally {
      this.busy = false;
    }
  }
}

/** The name a template's resource has for *integration*: its own for the instance named after its type, prefixed otherwise. */
function scopedName(integration: IntegrationSettings, template: ResourceTemplate): string {
  const name = integrationName(integration);
  return name === integration.type ? template.name : `${name}-${template.name}`;
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-integration-templates": CofyIntegrationTemplates;
  }
}
