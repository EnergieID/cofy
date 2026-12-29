import { beforeEach, describe, expect, it } from "vitest";
import { ApiClient, CofyStore } from "@cofy/frontend-sdk";

import { CofyModuleCreate } from "../../src/components/module/cofy-module-create.js";
import { testI18n } from "../support/i18n.js";

const catalog = [
  {
    type: "billing",
    description: "Billing module",
    schema: {
      type: "object",
      properties: { type: { const: "billing" }, name: { type: "string", default: "default" } },
      required: ["name"],
    },
  },
  {
    type: "tariff",
    description: "Tariff module",
    schema: {
      type: "object",
      properties: {
        type: { const: "tariff", default: "tariff" },
        name: { type: "string", minLength: 1 },
        // recursive: a formula may contain further formulas
        formula: { $ref: "#/$defs/Formula" },
      },
      required: ["name", "formula"],
      $defs: {
        Formula: {
          type: "object",
          properties: {
            kind: { const: "index", default: "index" },
            inner: { anyOf: [{ $ref: "#/$defs/Formula" }, { type: "null" }], default: null },
          },
          required: ["kind"],
        },
      },
    },
  },
];

const directive = {
  type: "directive",
  description: "Directive module",
  schema: {
    type: "object",
    properties: {
      type: { const: "directive", default: "directive" },
      name: { type: "string", minLength: 1 },
      source: {
        oneOf: [
          { type: "object", properties: { type: { const: "demo_tariff", default: "demo_tariff" } }, required: ["type"] },
          { type: "object", properties: { type: { const: "resource" }, name: { type: "string" } } },
        ],
        "x-referable": { kind: "source", types: ["demo_tariff"] },
      },
    },
    required: ["name", "source"],
  },
};

function stubApi(resources: unknown[] = []): ApiClient {
  const fetchStub = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    const body = path.endsWith("/catalog/modules") ? [...catalog, directive] : path.endsWith("/resources") ? resources : [];
    return Promise.resolve(
      new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }),
    );
  };
  return new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" });
}

async function mount(type: string, options: { preload?: boolean; resources?: unknown[] } = {}): Promise<CofyModuleCreate> {
  const cofy = new CofyStore(stubApi(options.resources));
  if (options.preload ?? true) await cofy.moduleCatalog.fetch("test");
  if (options.resources !== undefined) await cofy.resources.fetch("test");

  const element = new CofyModuleCreate();
  element.i18n = testI18n();
  element.cofy = cofy;
  element.slug = "test";
  element.type = type;
  document.body.append(element);
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  return element;
}

function moduleForm(element: CofyModuleCreate): HTMLElement & { value: unknown; locked: boolean; shadowRoot: ShadowRoot } {
  return element.shadowRoot!.querySelector("cofy-module-form") as HTMLElement & {
    value: unknown;
    locked: boolean;
    shadowRoot: ShadowRoot;
  };
}

/** What the form currently holds; the component's own copy is private. */
function seeded(element: CofyModuleCreate): Record<string, unknown> | undefined {
  return moduleForm(element).value as Record<string, unknown> | undefined;
}

describe("cofy-module-create", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("starts from a skeleton of its type, which can't be changed", async () => {
    const element = await mount("billing");

    expect(seeded(element)).toEqual({ type: "billing", name: "" });
    expect(moduleForm(element).locked).toBe(true);
  });

  it("starts once the catalog arrives after the first render", async () => {
    const element = await mount("billing", { preload: false });

    expect(seeded(element)).toEqual({ type: "billing", name: "" });
  });

  it("seeds a recursive type without expanding it forever, leaving optional parts out", async () => {
    const element = await mount("tariff");

    expect(seeded(element)).toEqual({ type: "tariff", name: "", formula: { kind: "index", inner: null } });
  });

  it("names its type in its heading", async () => {
    const element = await mount("tariff");

    expect(element.shadowRoot!.querySelector("cofy-heading")!.textContent).toContain("Add a tariff module");
  });

  it("starts a source by picking one of the community's fitting sources, where there is one", async () => {
    const withSource = await mount("directive", {
      resources: [{ type: "source", name: "prices", value: { type: "demo_tariff" } }],
    });
    expect(seeded(withSource)!["source"]).toEqual({ type: "resource", name: "prices" });

    document.body.replaceChildren();
    const without = await mount("directive", { resources: [] });
    expect(seeded(without)!["source"]).toEqual({ type: "demo_tariff" });
  });

  it("shows validation issues as a plain badge, not a clickable list", async () => {
    const element = await mount("tariff");

    expect(element.shadowRoot!.querySelector("wa-badge")!.textContent).toContain("Saving blocked by errors");
    expect(element.shadowRoot!.querySelector(".issues a, .issues button")).toBeNull();
  });
});
