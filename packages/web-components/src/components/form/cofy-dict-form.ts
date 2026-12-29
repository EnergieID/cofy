import { consume } from "@lit/context";
import { css, html, nothing } from "lit";
import type { TemplateResult } from "lit";
import { customElement, state } from "lit/decorators.js";

import "@awesome.me/webawesome/dist/components/accordion/accordion.js";
import "@awesome.me/webawesome/dist/components/accordion-item/accordion-item.js";
import "@awesome.me/webawesome/dist/components/icon/icon.js";
import "@awesome.me/webawesome/dist/components/input/input.js";
import "./cofy-any-form.js";
import "../../icons.js";
import "../layout/cofy-link-button.js";

import { fieldRegistryContext } from "../../context.js";
import { nativeStyles } from "../../theme/native-styles.js";
import { panelStyles } from "../../theme/panel-styles.js";
import { utilityStyles } from "../../theme/utility-styles.js";
import type { FieldRegistry } from "./field-registry.js";
import { defaultFieldRegistry } from "./field-registry.js";
import { CofyFormField } from "./form-field.js";
import { seedFromSchema } from "./schema/defaults.js";
import { sizeLimits } from "./schema/collection.js";
import { pointerFor } from "./schema/pointer.js";
import { deref, isRecord } from "./schema/ref.js";

/**
 * A `dict[K, X]` schema's own entries (`additionalProperties`, or `patternProperties` when the keys
 * carry a `pattern`; no fixed `properties`), each a collapsible `wa-accordion-item` labelled
 * `key: value summary` with a delete link - the same shape `cofy-list-form` uses for an array, keyed by
 * string instead of position. An entry's own body renders its key first, editable in place (renaming
 * rewrites the entry, since no `cofy-any-form` of its own could otherwise address a property name),
 * then the value - a bare `cofy-any-form` for the value schema its key matches (a dict whose keys
 * carry several patterns has one per pattern), since the accordion item is already its own visual
 * boundary.
 *
 * As in `cofy-list-form`, the schema's `minProperties`/`maxProperties` decide what can be removed and added.
 *
 * The last item is not a real one, exactly as in `cofy-list-form`: the "Add" affordance, same
 * trigger and a `+` instead of the expand chevron, wired to append a fresh entry under a
 * generated unique key instead of expanding - see {@link onExpand}.
 *
 * Which entries are open is tracked by key, not position (`expandedKeys`): unlike an array index,
 * a key survives a sibling being removed, so there is no shifting to do - only a rename needs to
 * carry its entry's open state over to the new key.
 */
@customElement("cofy-dict-form")
export class CofyDictForm extends CofyFormField {
  public static override styles = [
    nativeStyles,
    utilityStyles,
    panelStyles,
    css`
      :host {
        display: block;
      }

      .key-error {
        color: var(--wa-color-danger-on-quiet);
        font-size: var(--wa-font-size-s);
        margin: 0;
      }
    `,
  ];

  @consume({ context: fieldRegistryContext, subscribe: true })
  public fieldRegistry: FieldRegistry = defaultFieldRegistry;

  @state() private expandedKeys: ReadonlySet<string> = new Set();

  /** A key pick that collided with another entry's key: the entry it was picked for, and the pick.
   * The value is left unchanged - two entries can't share a key - but the pick stays on screen with
   * an error, so it is clear the current selection is invalid rather than silently snapped back. */
  @state() private keyError: { key: string; picked: string } | null = null;

  /** The schema of the dict's keys (`propertyNames`), when it has one beyond a bare string, resolved past its
   * own `$ref` - pydantic puts a str-enum key's enum in `$defs` and references it here. */
  private get keySchema(): Record<string, unknown> | undefined {
    const names = this.schema["propertyNames"];
    return isRecord(names) ? deref(names, this.root) : undefined;
  }

  /**
   * The schema of one entry's value, chosen by its key: the schema of the first `patternProperties`
   * pattern the key matches - pydantic emits those when the keys carry a `pattern`, and a dict can
   * have several, each with its own value schema - else `additionalProperties`, else `{}`. JSON
   * Schema would have a value satisfy every matching pattern; a form renders one, so the first
   * match wins. `additionalProperties` covers the keys no pattern matches.
   */
  private valueSchemaFor(key: string): Record<string, unknown> {
    const patterns = this.schema["patternProperties"];
    if (isRecord(patterns)) {
      for (const [pattern, schema] of Object.entries(patterns)) {
        if (isRecord(schema) && new RegExp(pattern).test(key)) return schema;
      }
    }
    const additional = this.schema["additionalProperties"];
    return isRecord(additional) ? additional : {};
  }

  public override render(): TemplateResult {
    const entries = isRecord(this.value) ? this.value : {};
    const count = Object.keys(entries).length;
    const limits = sizeLimits(this.schema, "properties");

    return html`
      <wa-accordion
        appearance="outlined"
        @wa-expand=${(event: CustomEvent<{ item: Element }>): void => this.onExpand(event)}
        @wa-collapse=${(event: CustomEvent<{ item: Element }>): void => this.onCollapse(event)}
      >
        ${Object.entries(entries).map(([key, value]) => this.renderEntry(key, value, count > limits.min))}
        ${count < limits.max
          ? html`<wa-accordion-item class="cofy-dict-add" label=${this.t("form.add")}>
              <wa-icon slot="icon" name="plus" library="cofy"></wa-icon>
            </wa-accordion-item>`
          : ""}
      </wa-accordion>
    `;
  }

  private renderEntry(key: string, value: unknown, removable: boolean): TemplateResult {
    const valueSchema = this.valueSchemaFor(key);
    const summary = this.fieldRegistry.getSummary(valueSchema, this.root, value);

    return html`
      <wa-accordion-item data-segment=${key} ?expanded=${this.expandedKeys.has(key)}>
        <div slot="label" class="wa-split">
          <span>${key}${summary ? html`: ${summary}` : ""}</span>
          ${removable
            ? html`<cofy-link-button @click=${(): void => this.removeKey(key)}>${this.t("form.remove")}</cofy-link-button>`
            : ""}
        </div>
        <div class="wa-stack">
          ${this.renderKeyEditor(key)}
          ${this.renderKeyError(key)}
          <cofy-any-form
            .schema=${valueSchema}
            .root=${this.root}
            .pointer=${pointerFor(this.pointer, key)}
            .value=${value}
            .issues=${this.issues}
            bare
          ></cofy-any-form>
        </div>
      </wa-accordion-item>
    `;
  }

  /** The "Add" item is a fake: cancel its own expand and append a fresh entry instead. */
  private onExpand(event: CustomEvent<{ item: Element }>): void {
    event.stopPropagation();
    if (event.detail.item.classList.contains("cofy-dict-add")) {
      event.preventDefault();
      this.add();
      return;
    }
    this.setExpanded(event.detail.item, true);
  }

  private onCollapse(event: CustomEvent<{ item: Element }>): void {
    event.stopPropagation();
    this.setExpanded(event.detail.item, false);
  }

  private setExpanded(target: Element, expanded: boolean): void {
    const key = (target as HTMLElement).dataset["segment"];
    if (key === undefined) return;

    const next = new Set(this.expandedKeys);
    if (expanded) next.add(key);
    else next.delete(key);
    this.expandedKeys = next;
  }

  private add(): void {
    const entries = isRecord(this.value) ? this.value : {};
    const key = this.nextKey(entries);
    this.expandedKeys = new Set([...this.expandedKeys, key]);
    const value = { ...entries, [key]: seedFromSchema(this.valueSchemaFor(key), this.root) };
    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }

  private removeKey(key: string): void {
    const entries = isRecord(this.value) ? this.value : {};
    const value = Object.fromEntries(Object.entries(entries).filter(([k]) => k !== key));

    const next = new Set(this.expandedKeys);
    next.delete(key);
    this.expandedKeys = next;
    if (this.keyError?.key === key) this.keyError = null;

    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }

  /**
   * The editor for an entry's key: through the field registry when the dict's `propertyNames` schema
   * says more about keys than a bare string - an enum of allowed keys, say - and a plain input otherwise.
   */
  private renderKeyEditor(key: string): TemplateResult {
    const keySchema = this.keySchema;
    if (keySchema === undefined) {
      return html`<wa-input
        label=${this.t("form.key")}
        .value=${key}
        @input=${(event: Event): void => this.renameKeyTo(key, (event.target as HTMLElement & { value?: string }).value ?? "")}
      ></wa-input>`;
    }
    return html`<cofy-any-form
      .schema=${keySchema}
      .root=${this.root}
      .pointer=${pointerFor(this.pointer, key)}
      .value=${key}
      .issues=${this.issues}
      .label=${this.t("form.key")}
      bare
      @field-change=${(event: CustomEvent<{ pointer: string; value: unknown }>): void => {
        // Renaming is the dict's own change, re-dispatched below at its pointer; the key editor's
        // own event must not also bubble to the form's parent as a change at the entry's pointer.
        event.stopPropagation();
        this.renameKeyTo(key, event.detail.value);
      }}
    ></cofy-any-form>`;
  }

  /** The error for a key pick that collided with another entry's key, under that entry's key editor. */
  private renderKeyError(key: string): TemplateResult | typeof nothing {
    if (this.keyError?.key !== key) return nothing;
    return html`<p class="key-error">${this.t("form.keyInUse", { key: this.keyError.picked })}</p>`;
  }

  private renameKeyTo(oldKey: string, newValue: unknown): void {
    if (typeof newValue !== "string") return;
    const newKey = newValue;
    if (newKey === oldKey) {
      this.keyError = null;
      return;
    }

    const entries = isRecord(this.value) ? this.value : {};
    // Never silently merge two entries into one - leave the rename unapplied, but keep the pick on
    // screen with an error, so it is clear the current selection is invalid rather than silently
    // snapped back. `in` would also match an inherited property name (`toString`, `constructor`, ...)
    // that no entry here actually has, wrongly refusing a rename to any of them - `hasOwnProperty`
    // only sees this object's own keys.
    if (Object.hasOwn(entries, newKey)) {
      this.keyError = { key: oldKey, picked: newKey };
      return;
    }
    this.keyError = null;

    const value = Object.fromEntries(Object.entries(entries).map(([k, v]) => [k === oldKey ? newKey : k, v]));

    const next = new Set(this.expandedKeys);
    if (next.has(oldKey)) {
      next.delete(oldKey);
      next.add(newKey);
    }
    this.expandedKeys = next;

    this.dispatchEvent(
      new CustomEvent("field-change", { bubbles: true, composed: true, detail: { pointer: this.pointer, value } }),
    );
  }

  /**
   * The next generated key not already in *entries*: the first of the key schema's `enum` that is free
   * when it has one, else `"key"`, then `"key1"`, `"key2"`, ...
   */
  private nextKey(entries: Record<string, unknown>): string {
    const enumValues = this.keySchema?.["enum"];
    if (Array.isArray(enumValues)) {
      const free = enumValues.find((value): value is string => typeof value === "string" && !Object.hasOwn(entries, value));
      if (free !== undefined) return free;
    }
    if (!("key" in entries)) return "key";
    let n = 1;
    while (`key${n}` in entries) n += 1;
    return `key${n}`;
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-dict-form": CofyDictForm;
  }
}
