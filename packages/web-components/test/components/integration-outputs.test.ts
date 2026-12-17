import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore, type CatalogEntry } from "@cofy/frontend-sdk";

import { CofyIntegrationOutputs } from "../../src/components/integration/cofy-integration-outputs.js";
import { cofyStoreContext, i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

const integrationCatalog: CatalogEntry[] = [
  {
    type: "evo",
    description: "EvO",
    outputs: [
      {
        name: "measured",
        module: "timeseries",
        source: { type: "evo_volumes" },
        description: "Measured volumes",
        integration: "evo",
      },
      {
        name: "forecast",
        module: "timeseries",
        source: { type: "evo_volumes", volumes: { type: "evo_forecast" } },
        description: "Forecast volumes",
        integration: "evo",
      },
    ],
    schema: {},
  },
];

const integrations = [{ type: "evo", credentials: {} }];

const modules = [
  {
    type: "timeseries",
    name: "measured",
    source: { type: "evo_volumes", integration: { type: "integration", name: "evo" } },
  },
];

const me = {
  email: "a@b",
  name: null,
  system_admin: false,
  permissions: [
    {
      slug: "test",
      permissions: [
        { action: "create", subject: "modules" },
        { action: "delete", subject: "modules" },
      ],
    },
  ],
};

interface Request {
  method: string;
  path: string;
  body?: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** A store whose API answers the catalogs, the integration, the modules and the session, recording module writes. */
function store(requests: Request[], moduleWrites: { failCreate?: boolean } = {}): CofyStore {
  const fetchStub = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { method } = request;
    const path = new URL(request.url).pathname;
    const body = method === "GET" || method === "DELETE" ? undefined : (await request.json() as unknown);
    requests.push({ method, path, body });
    if (path.endsWith("/catalog/integrations")) return json(integrationCatalog);
    if (path.endsWith("/integrations")) return json(integrations);
    if (path.endsWith("/auth/me")) return json(me);
    if (path.endsWith("/modules") && method === "GET") return json(modules);
    if (path.endsWith("/modules") && method === "POST") {
      if (moduleWrites.failCreate) return json({ title: "Conflict", status: 409, detail: "already exists" }, 409);
      return json(body, 201);
    }
    if (path.includes("/modules/") && method === "DELETE") return new Response(null, { status: 204 });
    return json({});
  };
  return new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
}

async function mount(cofy: CofyStore, name = "evo"): Promise<CofyIntegrationOutputs> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: cofyStoreContext, initialValue: cofy });
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);

  const element = new CofyIntegrationOutputs();
  element.slug = "test";
  element.name = name;
  host.append(element);
  await settled(element);
  return element;
}

async function settled(element: HTMLElement & { updateComplete: Promise<boolean> }): Promise<void> {
  for (let i = 0; i < 3; i++) {
    await element.updateComplete;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

function switches(element: CofyIntegrationOutputs): (HTMLElement & { checked: boolean })[] {
  return Array.from(element.shadowRoot!.querySelectorAll<HTMLElement & { checked: boolean }>("wa-switch"));
}

/** Flip the switch of the output *name*. */
async function flip(element: CofyIntegrationOutputs, name: string, checked: boolean): Promise<void> {
  const row = element.shadowRoot!.querySelector(`li[data-key=${name}]`)!;
  const toggle = row.querySelector<HTMLElement & { checked: boolean }>("wa-switch")!;
  toggle.checked = checked;
  toggle.dispatchEvent(new Event("change"));
  await settled(element);
}

describe("cofy-integration-outputs", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("shows a switch per output, on where its module exists", async () => {
    const element = await mount(store([]));

    const rows = Array.from(element.shadowRoot!.querySelectorAll("li[data-key]"), (row) => row.getAttribute("data-key"));
    expect(rows).toEqual(["measured", "forecast"]);
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, false]);
  });

  it("serves an output by creating its module, with the integration referred to", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests));

    await flip(element, "forecast", true);

    const created = requests.find((request) => request.method === "POST");
    expect(created?.path).toBe("/management/communities/test/modules");
    expect(created?.body).toEqual({
      type: "timeseries",
      name: "forecast",
      source: {
        type: "evo_volumes",
        volumes: { type: "evo_forecast" },
        integration: { type: "integration", name: "evo" },
      },
    });
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, true]);
  });

  it("stops serving an output by deleting its module", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests));

    await flip(element, "measured", false);

    const deleted = requests.find((request) => request.method === "DELETE");
    expect(deleted?.path).toBe("/management/communities/test/modules/timeseries/measured");
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([false, false]);
  });

  it("shows why the server refused, and leaves the switch as it was", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, { failCreate: true }));

    await flip(element, "forecast", true);

    expect(element.shadowRoot!.querySelector("cofy-problem-details")).not.toBeNull();
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, false]);
  });
});
