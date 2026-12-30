import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore, type CatalogEntry } from "@cofy/frontend-sdk";

import { CofyIntegrationTemplates } from "../../src/components/integration/cofy-integration-templates.js";
import { cofyStoreContext, i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

const integrationCatalog: CatalogEntry[] = [
  {
    type: "evo",
    description: "EvO",
    templates: [
      { type: "source", name: "allocation", value: { type: "evo_allocation" }, description: "Measured" },
      { type: "source", name: "forecast", value: { type: "evo_forecast" }, description: "Forecast" },
      {
        type: "source",
        name: "measured-volumes",
        value: { type: "evo_volumes", volumes: { type: "resource", name: "allocation" } },
        description: "Measured volumes",
      },
    ],
    schema: {
      properties: {
        type: { const: "evo" },
        credentials: { type: "object" },
      },
    },
  },
];

const integrations = [{ type: "evo", credentials: {} }];
const secondIntegration = [{ type: "evo", name: "evo-2", credentials: {} }];

const me = {
  email: "a@b",
  name: null,
  system_admin: false,
  permissions: [
    {
      slug: "test",
      permissions: [
        { action: "create", subject: "resources" },
        { action: "delete", subject: "resources" },
      ],
    },
  ],
};

const viewer = {
  email: "a@b",
  name: null,
  system_admin: false,
  permissions: [{ slug: "test", permissions: [{ action: "read", subject: "resources" }] }],
};

interface Request {
  method: string;
  path: string;
  body?: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** A store whose API answers the catalogs, the integrations, the resources and the session. */
function store(
  requests: Request[],
  integrationList: unknown[],
  resourceList: unknown[],
  options: { failAdd?: boolean; session?: unknown; catalog?: CatalogEntry[] } = {},
): CofyStore {
  const resources = [...resourceList];
  const fetchStub = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { method } = request;
    const path = new URL(request.url).pathname;
    const body = method === "GET" || method === "DELETE" ? undefined : ((await request.json()) as unknown);
    requests.push({ method, path, body });
    if (path.endsWith("/catalog/integrations")) return json(options.catalog ?? integrationCatalog);
    if (path.endsWith("/integrations")) return json(integrationList);
    if (path.endsWith("/resources") && method === "GET") return json(resources);
    if (path.includes("/integrations/") && path.endsWith("/resources") && method === "POST") {
      if (options.failAdd === true) return json({ title: "Conflict", status: 409, detail: "cannot add" }, 409);
      const created = (body as { templates?: string[] }).templates ?? ["allocation", "forecast", "measured-volumes"];
      const instance = path.split("/").at(-2);
      const added = created.map((name) => ({ type: "source", name: `${instance}-${name}`, value: { type: "evo_allocation" } }));
      resources.push(...added);
      return json(added, 201);
    }
    if (path.endsWith("/auth/me")) return json(options.session ?? me);
    return json({});
  };
  return new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
}

async function mount(cofy: CofyStore, name = "evo"): Promise<CofyIntegrationTemplates> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: cofyStoreContext, initialValue: cofy });
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);

  const element = new CofyIntegrationTemplates();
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

/** The per-template add buttons, in order. */
function addButtons(element: CofyIntegrationTemplates): (HTMLElement & { disabled: boolean })[] {
  return Array.from(element.shadowRoot!.querySelectorAll<HTMLElement & { disabled: boolean }>("li wa-button"));
}

/** The button in the heading, adding every remaining template at once. */
function addAll(element: CofyIntegrationTemplates): (HTMLElement & { disabled: boolean }) | null {
  return element.shadowRoot!.querySelector("wa-button[slot=actions]");
}

/** The names of the templates still listed, in order. */
function listed(element: CofyIntegrationTemplates): string[] {
  return Array.from(element.shadowRoot!.querySelectorAll("li div"), (div) => div.textContent ?? "");
}

describe("cofy-integration-templates", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("shows no section at all for an integration type providing no templates", async () => {
    const catalog = [{ ...integrationCatalog[0]!, templates: [] }];
    const element = await mount(store([], integrations, [], { catalog }));

    expect(element.shadowRoot!.querySelector("cofy-heading")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-button")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-skeleton")).toBeNull();
  });

  it("shows no section once every template's resource exists", async () => {
    const resources = [
      { type: "source", name: "evo-allocation", value: {} },
      { type: "source", name: "evo-forecast", value: {} },
      { type: "source", name: "evo-measured-volumes", value: {} },
    ];
    const element = await mount(store([], integrations, resources));

    expect(element.shadowRoot!.querySelector("cofy-heading")).toBeNull();
    expect(element.shadowRoot!.querySelector("wa-button")).toBeNull();
  });

  it("lists the templates whose resource doesn't exist yet, one by one under advanced", async () => {
    const resources = [{ type: "source", name: "evo-allocation", value: {} }];
    const element = await mount(store([], integrations, resources));

    expect(listed(element)).toEqual(["forecast", "measured-volumes"]);
    expect(element.shadowRoot!.querySelector("wa-details")).not.toBeNull();
    expect(addAll(element)).not.toBeNull();
  });

  it("adds every remaining template with the button in the heading", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrations, []));

    addAll(element)!.click();
    await settled(element);

    const added = requests.find((request) => request.method === "POST");
    expect(added?.path).toBe("/management/communities/test/integrations/evo/resources");
    expect(added?.body).toEqual({});
    // Every template's resource now exists, so the section is gone.
    expect(element.shadowRoot!.querySelector("cofy-heading")).toBeNull();
  });

  it("adds one template with its own button", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrations, []));

    addButtons(element)[0]!.click();
    await settled(element);

    const added = requests.find((request) => request.method === "POST");
    expect(added?.path).toBe("/management/communities/test/integrations/evo/resources");
    expect(added?.body).toEqual({ templates: ["allocation"] });
    expect(listed(element)).toEqual(["forecast", "measured-volumes"]);
  });

  it("shows why the server refused the add", async () => {
    const requests: Request[] = [];
    const element = await mount(store(requests, integrations, [], { failAdd: true }));

    addAll(element)!.click();
    await settled(element);

    expect(element.shadowRoot!.querySelector("cofy-problem-details")).not.toBeNull();
    expect(listed(element)).toEqual(["allocation", "forecast", "measured-volumes"]);
  });

  it("scopes the names to a second integration of the same type", async () => {
    const resources = [{ type: "source", name: "evo-2-allocation", value: {} }];
    const element = await mount(store([], secondIntegration, resources), "evo-2");

    expect(listed(element)).toEqual(["forecast", "measured-volumes"]);
  });

  it("disables the buttons when the person may not add resources", async () => {
    const element = await mount(store([], integrations, [], { session: viewer }));

    expect(addAll(element)?.disabled).toBe(true);
    expect(addButtons(element).map((button) => button.disabled)).toEqual([true, true, true]);
  });
});
