import { stateProperty } from "@dodona/lit-state";

import type { AssetStore } from "../stores/asset-store.js";
import type { AssetSettings } from "../types.js";
import { EditableValue } from "./editable-value.js";

/**
 * An edit in progress of a stored asset, kept apart from it like {@link IntegrationDraft}.
 *
 * Its identity is its name, which cannot change. Its credentials are read as the ids of the ones
 * stored, which keep them, and only one given a value replaces the one stored.
 */
export class AssetDraft extends EditableValue<AssetSettings> {
  @stateProperty public saving = false;

  /** The asset as it was when editing started. */
  public readonly original: AssetSettings;

  /** Name to save against - taken from the original, since a rename is a different asset. */
  public readonly name: string;

  public constructor(original: AssetSettings) {
    super(structuredClone(original));
    this.original = structuredClone(original);
    this.name = original.name;
  }

  public get dirty(): boolean {
    return JSON.stringify(this.current) !== JSON.stringify(this.original);
  }

  /** Whether saving would change its name, which a replace cannot do. */
  public get renamed(): boolean {
    return this.current.name !== this.name;
  }

  public reset(): void {
    this.current = structuredClone(this.original);
    this.issues = [];
  }

  /** Write the working copy through *store*. */
  public async save(store: AssetStore, slug: string): Promise<AssetSettings> {
    this.saving = true;
    try {
      return await store.replace(slug, this.name, this.current);
    } finally {
      this.saving = false;
    }
  }
}
