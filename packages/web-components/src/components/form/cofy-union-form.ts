import { consume } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement } from "lit/decorators.js";
import { repeat } from "lit/directives/repeat.js";
import type { JsonSchema } from "@cofy/frontend-sdk";

import "@awesome.me/webawesome/dist/components/details/details.js";
import "@awesome.me/webawesome/dist/components/option/option.js";
import "@awesome.me/webawesome/dist/components/select/select.js";
import "./cofy-any-form.js";

import { fieldRegistryContext } from "../../context.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { panelStyles } from "../../theme/panel-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import type { FieldRegistry } from "./field-registry.js";
import { defaultFieldRegistry } from "./field-registry.js";
import { CofyFormField } from "./form-field.js";
import { isNever } from "./schema/never.js";
import { deref, isRecord } from "./schema/ref.js";
import { fittingResourceExists, seedFromSchema } from "./schema/defaults.js";
import {
  constTagsOf,
  discriminatorOf,
  matchBranch,
  schemaTypeName,
  unionBranches,
  type Discriminator,
} from "./schema/resolve.js";
import { fieldDescription, titleCase } from "./schema/summary.js";

/**
 * A `oneOf`/multi-branch `anyOf` field: its own details, a branch picker inside it,
 * then the chosen branch's own fields, also inside - a union is always grouped in one collapsible
 * details, whatever it resolves to. When that branch is itself an object (the common case), it
 * renders without a details of its own (`bare`): this one already is its visual boundary.
 *
 * `bare` also suppresses this union's *own* details, the same way `cofy-object-form` treats
 * it - needed when a list/union mounts this as one of ITS OWN elements (a list of a union type,
 * say): the accordion item/outer details is already that element's boundary, so a second one here
 * would double up.
 *
 * The discriminator case (pydantic's `Field(discriminator=...)`) drives the picker from the
 * value's own tag property. The no-discriminator case - `energy_cost.Formula`, tagged by a
 * callable discriminator pydantic cannot express as `discriminator.mapping` - falls back to a
 * plain branch picker with a best-effort guess at which branch an existing value matches;
 * `validate()` stays the source of truth for correctness, this only decides what the picker
 * shows pre-selected.
 *
 * A union with exactly one branch left to offer - a family with one type installed, or all but one
 * switched off for this community - shows no picker at all: there is nothing to choose, so the sole
 * branch is taken as chosen, even for a value that doesn't carry its tag yet. A value that does carry
 * a tag mapping to another branch keeps its own resolution, so a type switched off shows as
 * unavailable rather than as the sole branch's fields.
 */
@customElement("cofy-union-form")
export class CofyUnionForm extends CofyFormField {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    panelStyles,
    css`
      :host {
        display: block;
      }
    `,
  ];

  @consume({ context: fieldRegistryContext, subscribe: true })
  public fieldRegistry: FieldRegistry = defaultFieldRegistry;

  public override render(): TemplateResult {
    const branches = unionBranches(this.schema, this.root);
    if (branches === undefined) return html``;

    const discriminator = discriminatorOf(this.schema);
    const sole = this.soleBranch(discriminator, branches);
    // The sole branch counts as chosen only while the value doesn't contradict it: a value carrying a
    // tag that maps to another branch resolves to that branch instead (a switched-off type shows as
    // unavailable), and the picker stays to choose another.
    const taken = sole !== undefined && this.soleApplies(discriminator, sole) ? sole : undefined;
    const picker =
      taken !== undefined ? nothing : discriminator ? this.renderDiscriminated(discriminator) : this.renderBareChoice(branches);
    const branch = taken ?? this.resolveChosenBranch(discriminator, branches);

    const body = html`
      <div class="wa-stack">
        ${picker}
        ${branch === undefined
          ? nothing
          : html`<cofy-any-form
              .schema=${branch}
              .root=${this.root}
              .pointer=${this.pointer}
              .value=${this.value}
              ?required=${this.required}
              .issues=${this.issues}
              .hide=${discriminator ? [discriminator.propertyName] : constTagsOf(branches, this.root)}
              bare
            ></cofy-any-form>`}
      </div>
    `;

    return this.bare ? body : this.renderDetails(body);
  }

  private renderDetails(body: TemplateResult): TemplateResult {
    const summary = this.fieldRegistry.getSummary(this.schema, this.root, this.value);

    return html`
      <wa-details appearance="outlined" open>
        <span slot="summary">${summary ?? ""}</span>
        ${body}
      </wa-details>
    `;
  }

  private renderDiscriminated(discriminator: Discriminator): TemplateResult {
    const tag = isRecord(this.value) ? this.value[discriminator.propertyName] : undefined;
    // A tag whose branch nothing is valid against is not one to offer.
    const options = Object.entries(discriminator.mapping).filter(([, ref]) => !isNever({ $ref: ref }, this.root));

    return html`
      <wa-select
        label=${this.t("form.type")}
        placeholder=${this.t("form.choose")}
        .value=${typeof tag === "string" ? tag : ""}
        lang=${this.i18n?.resolvedLanguage ?? "en"}
        ?required=${this.required}
        @change=${(event: Event): void => this.chooseTag(event, discriminator)}
      >
        ${repeat(
          options,
          ([option]) => option,
          ([option, ref]) =>
            html`<wa-option value=${option}>${this.optionLabel(titleCase(option), { $ref: ref })}</wa-option>`,
        )}
      </wa-select>
    `;
  }

  /** An option's *name*, followed by what its *branch* says it is, as the module type picker shows a type. */
  private optionLabel(name: string, branch: JsonSchema): string {
    const description = fieldDescription(deref(branch, this.root));
    return description === "" ? name : `${name} — ${description}`;
  }
  
  /**
   * The only branch this union offers, when exactly one is left - a family with one type installed,
   * or all but one switched off for this community. With nothing to choose, no picker is shown and
   * this branch counts as chosen, even for a value that doesn't carry its tag yet.
   */
  private soleBranch(discriminator: Discriminator | undefined, branches: readonly JsonSchema[]): JsonSchema | undefined {
    if (discriminator !== undefined) {
      // A tag whose branch nothing is valid against is not one to offer.
      const options = Object.entries(discriminator.mapping).filter(([, ref]) => !isNever({ $ref: ref }, this.root));
      const [sole] = options;
      return options.length === 1 && sole !== undefined ? { $ref: sole[1] } : undefined;
    }
    return branches.length === 1 ? branches[0] : undefined;
  }

  /**
   * Whether the sole branch may count as chosen for the current value: always without a discriminator,
   * and with one only while the value carries no tag, or one mapping to this branch's own ref.
   */
  private soleApplies(discriminator: Discriminator | undefined, sole: JsonSchema): boolean {
    if (discriminator === undefined) return true;
    const tag = isRecord(this.value) ? this.value[discriminator.propertyName] : undefined;
    if (typeof tag !== "string") return true;
    return discriminator.mapping[tag] === (sole as { $ref?: string }).$ref;
  }

  private optionValue(branch: JsonSchema, index: number): string {
    return schemaTypeName(branch) ?? String(index);
  }

  private renderBareChoice(branches: readonly JsonSchema[]): TemplateResult {
    const selectedIndex =
      this.value === undefined || this.value === null ? undefined : matchBranch(this.value, branches, this.root);
    const options = branches.map((branch, index) => this.optionValue(branch, index));
    const selected = selectedIndex === undefined ? undefined : options[selectedIndex];

    return html`
      <wa-select
        label=${this.t("form.type")}
        placeholder=${this.t("form.choose")}
        .value=${selected ?? ""}
        lang=${this.i18n?.resolvedLanguage ?? "en"}
        ?required=${this.required}
        @change=${(event: Event): void => this.chooseBranch(event, branches)}
      >
        ${repeat(
          branches,
          (branch, index) => this.optionValue(branch, index),
          (branch, index) => html`<wa-option value=${this.optionValue(branch, index)}
            >${this.optionLabel(titleCase(schemaTypeName(branch) ?? String(index + 1)), branch)}</wa-option
          >`,
        )}
      </wa-select>
    `;
  }

  /** The schema to hand to the child `cofy-any-form`, or `undefined` while nothing is chosen yet. */
  private resolveChosenBranch(discriminator: Discriminator | undefined, branches: readonly JsonSchema[]): JsonSchema | undefined {
    if (discriminator) {
      const tag = isRecord(this.value) ? this.value[discriminator.propertyName] : undefined;
      const ref = typeof tag === "string" ? discriminator.mapping[tag] : undefined;
      return ref === undefined ? undefined : { $ref: ref };
    }
    if (this.value === undefined || this.value === null) return undefined;
    return branches[matchBranch(this.value, branches, this.root)];
  }

  private chooseTag(event: Event, discriminator: Discriminator): void {
    const tag = (event.target as HTMLElement & { value?: string }).value ?? "";
    const ref = discriminator.mapping[tag];
    if (ref === undefined) return;
    this.emit(seedFromSchema({ $ref: ref }, this.root, fittingResourceExists(this.cofy, this.slug)));
  }

  private chooseBranch(event: Event, branches: readonly JsonSchema[]): void {
    const value = (event.target as HTMLElement & { value?: string }).value ?? "";
    const branch = branches.find((candidate, index) => this.optionValue(candidate, index) === value);
    if (branch === undefined) return;
    this.emit(seedFromSchema(branch, this.root, fittingResourceExists(this.cofy, this.slug)));
  }

  private emit(value: unknown): void {
    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-union-form": CofyUnionForm;
  }
}
