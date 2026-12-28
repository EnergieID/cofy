import { beforeEach, describe, expect, it } from "vitest";
import { ApiClient, CofyStore, type AssetSettings } from "@cofy/frontend-sdk";

import { CofyAssetEditor } from "../../../src/components/asset/cofy-asset-editor.js";
import { testI18n } from "../../support/i18n.js";

const stored: AssetSettings = {
  type: "test_relay",
  name: "pv-depot",
  fallback: "nowhere",
  rated_kw: 250,
};

const catalog = [{ type: "test_relay", description: "A test relay", schema: { type: "object" } }];

function stubApi(bodies: unknown[]): ApiClient {
  const fetchStub = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    // A save echoes back what was sent, as the server stores it.
    const body: unknown =
      request.method === "PUT" ? await request.json() : path.endsWith("/catalog/assets") ? catalog : [stored];
    if (request.method === "PUT") bodies.push(body);
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  };
  return new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" });
}

async function mount(bodies: unknown[] = []): Promise<CofyAssetEditor> {
  const api = stubApi(bodies);
  const element = new CofyAssetEditor();
  element.i18n = testI18n();
  element.cofy = new CofyStore(api);
  element.slug = "test";
  element.name = "pv-depot";
  document.body.append(element);
  await element.updateComplete;
  await new Promise((resolve) => setTimeout(resolve, 20));
  await element.updateComplete;
  return element;
}

/** What `cofy-module-form` would report after an edit, however it was made (form or YAML). */
function edit(element: CofyAssetEditor, value: AssetSettings): void {
  element.shadowRoot!
    .querySelector("cofy-module-form")!
    .dispatchEvent(new CustomEvent("module-form-change", { detail: { value }, bubbles: true, composed: true }));
}

function warning(element: CofyAssetEditor): Element | null {
  return element.shadowRoot!.querySelector("wa-callout");
}

describe("cofy-asset-editor", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("warns about an asset whose fallback is nowhere and that has no waiver", async () => {
    const element = await mount();

    expect(warning(element)).not.toBeNull();
  });

  it("drops the warning once a waiver is given", async () => {
    const element = await mount();

    edit(element, { ...stored, fallback_waiver: "the site agent is planned for March" });
    await element.updateComplete;

    expect(warning(element)).toBeNull();
  });

  it("keeps the warning for a blank waiver, which is no waiver", async () => {
    const element = await mount();

    edit(element, { ...stored, fallback_waiver: "   " });
    await element.updateComplete;

    expect(warning(element)).not.toBeNull();
  });

  it("drops the warning once the fallback is something local", async () => {
    const element = await mount();

    edit(element, { ...stored, fallback: "site" });
    await element.updateComplete;

    expect(warning(element)).toBeNull();
  });

  it("saves under the asset's own name, keeping it when the form hands an empty one back", async () => {
    const bodies: unknown[] = [];
    const element = await mount(bodies);
    const updates: unknown[] = [];
    element.addEventListener("asset-updated", (event) => updates.push((event as CustomEvent).detail));

    edit(element, { ...stored, name: "", rated_kw: 300 });
    await element.updateComplete;
    element
      .shadowRoot!.querySelector("footer wa-button")!
      .dispatchEvent(new MouseEvent("click"));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(bodies).toEqual([{ ...stored, name: "pv-depot", rated_kw: 300 }]);
    expect(updates).toEqual([{ slug: "test", name: "pv-depot" }]);
  });
});
