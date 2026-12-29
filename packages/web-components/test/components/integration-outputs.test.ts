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
        name: "measured-volumes",
        module: "timeseries",
        source: { type: "evo_volumes" },
        description: "Measured volumes",
        integration: "evo",
      },
      {
        name: "forecast-volumes",
        module: "timeseries",
        source: { type: "evo_volumes", volumes: { type: "evo_forecast" } },
        description: "Forecast volumes",
        integration: "evo",
      },
    ],
    schema: {
      properties: {
        type: { const: "evo" },
        credentials: { type: "object" },
        setup: { type: "object", description: "The connections and their tariffs" },
      },
    },
  },
];

const integrationsWithSetup = [{ type: "evo", credentials: {}, setup: { versions: [] } }];
const integrationsWithoutSetup = [{ type: "evo", credentials: {} }];

const modules = [
  {
    type: "timeseries",
    name: "measured-volumes",
    source: { type: "resource", name: "measured-volumes" },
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

const viewer = {
  email: "a@b",
  name: null,
  system_admin: false,
  permissions: [{ slug: "test", permissions: [{ action: "read", subject: "modules" }] }],
};

interface Request {
  method: string;
  path: string;
  body?: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** A store whose API answers the catalogs, the integrations, the modules and the session. */
function store(
  requests: Request[],
  integrations: unknown[],
  moduleList: unknown[],
  moduleWrites: { failCreate?: boolean } = {},
  session: unknown = me,
  catalog: CatalogEntry[] = integrationCatalog,
): CofyStore {
  const fetchStub = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { method } = request;
    const path = new URL(request.url).pathname;
    const body = method === "GET" || method === "DELETE" ? undefined : (await request.json() as unknown);
    requests.push({ method, path, body });
    if (path.endsWith("/catalog/integrations")) return json(catalog);
    if (path.endsWith("/integrations")) return json(integrations);
    if (path.endsWith("/auth/me")) return json(session);
    if (path.endsWith("/modules") && method === "GET") return json(moduleList);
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

/** The switches of the output rows, in order. */
function switches(element: CofyIntegrationOutputs): (HTMLElement & { checked: boolean; disabled: boolean })[] {
  return Array.from(
    element.shadowRoot!.querySelectorAll<HTMLElement & { checked: boolean; disabled: boolean }>("ul.rows wa-switch"),
  );
}

/** The switch in the heading, serving everything at once. */
function serveAll(element: CofyIntegrationOutputs): (HTMLElement & { checked: boolean; disabled: boolean }) | null {
  return element.shadowRoot!.querySelector("span[slot=actions] wa-switch");
}

/** The warning shown above the list when the outputs can't be switched on. */
function callout(element: CofyIntegrationOutputs): HTMLElement | null {
  return element.shadowRoot!.querySelector("wa-callout[data-blocked]");
}

/** The tooltips on the disabled switches, rows first, the heading's last. */
function tooltips(element: CofyIntegrationOutputs): HTMLElement[] {
  return Array.from(element.shadowRoot!.querySelectorAll<HTMLElement>("wa-tooltip"));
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

  it("shows no section at all for an integration type offering no outputs", async () => {
    const catalog = [{ ...integrationCatalog[0]!, outputs: [] }];
    const element = await mount(store([], integrationsWithSetup, [], {}, me, catalog));

    expect(element.shadowRoot!.querySelector("cofy-heading")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-switch")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-callout")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-skeleton")).toBeNull();
  });

  it("lists variants of one output together under their declared group", async () => {
    const catalog: CatalogEntry[] = [
      {
        ...integrationCatalog[0]!,
        outputs: integrationCatalog[0]!.outputs!.map((output) => ({
          ...output,
          group: { name: "volumes", description: "What the community exchanges." },
        })),
      },
    ];
    const element = await mount(store([], integrationsWithSetup, modules, {}, me, catalog));

    expect(element.shadowRoot!.querySelector("div.group-title")?.textContent).toBe("Volumes");
    expect(element.shadowRoot!.querySelector("div.group-description")?.textContent).toBe("What the community exchanges.");
    const labels = Array.from(element.shadowRoot!.querySelectorAll("cofy-type-label"), (label) => ({
      type: label.getAttribute("type"),
      description: label.getAttribute("description"),
    }));
    expect(labels).toEqual([
      { type: "measured", description: "" },
      { type: "forecast", description: "" },
    ]);
    // The switches still address the outputs by their own names.
    expect(switches(element).map((toggle) => toggle.closest("li")?.getAttribute("data-key"))).toEqual([
      "measured-volumes",
      "forecast-volumes",
    ]);
  });

  it("shows a switch per output, on where its module serving the offered resource exists", async () => {
    const element = await mount(store([], integrationsWithSetup, modules));

    const rows = Array.from(element.shadowRoot!.querySelectorAll("li[data-key]"), (row) => row.getAttribute("data-key"));
    expect(rows).toEqual(["measured-volumes", "forecast-volumes"]);
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, false]);
    expect(serveAll(element)?.checked).toBe(false);
  });

  it("serves an output by creating its module referencing the offered resource", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrationsWithSetup, modules));

    await flip(element, "forecast-volumes", true);

    const created = requests.find((request) => request.method === "POST");
    expect(created?.path).toBe("/management/communities/test/modules");
    expect(created?.body).toEqual({
      type: "timeseries",
      name: "forecast-volumes",
      source: { type: "resource", name: "forecast-volumes" },
    });
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, true]);
    expect(serveAll(element)?.checked).toBe(true);
  });

  it("stops serving an output by deleting its module", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrationsWithSetup, modules));

    await flip(element, "measured-volumes", false);

    const deleted = requests.find((request) => request.method === "DELETE");
    expect(deleted?.path).toBe("/management/communities/test/modules/timeseries/measured-volumes");
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([false, false]);
  });

  it("serves everything at once with the switch in the heading", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrationsWithSetup, modules));

    const all = serveAll(element)!;
    all.checked = true;
    all.dispatchEvent(new Event("change"));
    await settled(element);

    const created = requests.filter((request) => request.method === "POST");
    expect(created.map((request) => request.body)).toEqual([
      { type: "timeseries", name: "forecast-volumes", source: { type: "resource", name: "forecast-volumes" } },
    ]);
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, true]);
  });

  it("shows why the server refused, and leaves the switch as it was", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrationsWithSetup, modules, { failCreate: true }));

    await flip(element, "forecast-volumes", true);

    expect(element.shadowRoot!.querySelector("cofy-problem-details")).not.toBeNull();
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([true, false]);
  });

  it("scopes the module and resource names to a second integration of the same type", async () => {
    const requests: Request[] = [];
    const second = [{ type: "evo", name: "evo-2", credentials: {}, setup: { versions: [] } }];
    const element = await mount(store(requests, second, []), "evo-2");

    await flip(element, "forecast-volumes", true);

    const created = requests.find((request) => request.method === "POST");
    expect(created?.body).toEqual({
      type: "timeseries",
      name: "evo-2-forecast-volumes",
      source: { type: "resource", name: "evo-2-forecast-volumes" },
    });
    expect(switches(element).map((toggle) => toggle.checked)).toEqual([false, true]);
  });

  it("warns why the outputs are disabled when the person may not serve modules", async () => {
    const element = await mount(store([], integrationsWithSetup, modules, {}, viewer));

    expect(switches(element).map((toggle) => toggle.disabled)).toEqual([true, true]);
    expect(callout(element)?.textContent).toContain("permission");
    expect(tooltips(element).map((tooltip) => tooltip.textContent)).toEqual([
      expect.stringContaining("permission"),
      expect.stringContaining("permission"),
      expect.stringContaining("permission"),
    ]);
    // The row descriptions stay the outputs' own, the warning is not repeated on every row.
    const label = element.shadowRoot!.querySelector("li[data-key=measured-volumes] cofy-type-label")!;
    expect(label.getAttribute("description")).toBe("Measured volumes");
  });

  it("warns while the integration has no setup, instead of serving modules that would fail", async () => {
    const element = await mount(store([], integrationsWithoutSetup, []));

    expect(switches(element).map((toggle) => toggle.disabled)).toEqual([true, true]);
    expect(serveAll(element)?.disabled).toBe(true);
    expect(callout(element)?.textContent).toContain("setup");
    const row = element.shadowRoot!.querySelector("li[data-key=measured-volumes]")!;
    expect(row.querySelector("wa-tooltip")?.getAttribute("for")).toBe("toggle-measured-volumes");
    expect(row.querySelector("wa-tooltip")?.textContent).toContain("setup");
  });
});
