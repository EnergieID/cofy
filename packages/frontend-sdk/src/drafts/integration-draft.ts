import { stateProperty } from "@dodona/lit-state";

import type { IntegrationStore } from "../stores/integration-store.js";
import { integrationName, type IntegrationSettings } from "../types.js";
import { EditableValue } from "./editable-value.js";

/**
 * An edit in progress of a stored integration, kept apart from it like {@link ResourceDraft}.
 *
 * Its identity is the name it is referred to by, which cannot change. Its secrets are read as the ids of the ones
 * stored, which keep them, and only one given a value replaces the one stored.
 */
export class IntegrationDraft extends EditableValue<IntegrationSettings> {
  @stateProperty public saving = false;

  /** The integration as it was when editing started. */
  public readonly original: IntegrationSettings;

  /** Name to save against - taken from the original, since a rename is a different integration. */
  public readonly name: string;

  public constructor(original: IntegrationSettings) {
    super(structuredClone(original));
    this.original = structuredClone(original);
    this.name = integrationName(original);
  }

  public get dirty(): boolean {
    return JSON.stringify(this.current) !== JSON.stringify(this.original);
  }

  /** Whether saving would change the name it is referred to by, which a replace cannot do. */
  public get renamed(): boolean {
    return integrationName(this.current) !== this.name;
  }

  public reset(): void {
    this.current = structuredClone(this.original);
    this.issues = [];
  }

  /** Write the working copy through *store*. */
  public async save(store: IntegrationStore, slug: string): Promise<IntegrationSettings> {
    this.saving = true;
    try {
      return await store.replace(slug, this.name, this.current);
    } finally {
      this.saving = false;
    }
  }
}
