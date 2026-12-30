import { beforeEach, describe, expect, it, vi } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore } from "@cofy/frontend-sdk";

import { CofyIntegrationCards } from "../../src/components/integration/cofy-integration-cards.js";
import { cofyStoreContext, i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

const integrationCatalog = [{ type: "evo", description: "EvO", schema: {} }];

const me = {
  email: "a@b",
  name: null,
  system_admin: false,
  permissions: [{ slug: "test", permissions: [{ action: "delete", subject: "integrations" }] }],
};

interface Request {
  method: string;
  path: string;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** A store whose API answers the catalog, the integrations and the session, and can refuse a delete as in use. */
function store(requests: Request[], options: { refuseDelete?: boolean } = {}): CofyStore {
  const integrations = [{ type: "evo", credentials: {} }];
  const fetchStub = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { method } = request;
    const path = new URL(request.url).pathname;
    requests.push({ method, path });
    let response: Response;
    if (path.endsWith("/catalog/integrations")) response = json(integrationCatalog);
    else if (path.endsWith("/integrations") && method === "GET") response = json(integrations);
    else if (path.endsWith("/auth/me")) response = json(me);
    else if (path.includes("/integrations/") && method === "DELETE") {
      if (options.refuseDelete === true) {
        response = json({ title: "Conflict", status: 409, detail: "Still read by the resource 'measured'." }, 409);
      } else {
        integrations.length = 0;
        response = new Response(null, { status: 204 });
      }
    } else response = json({});
    return Promise.resolve(response);
  };
  return new CofyStore(new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" }));
}

async function mount(cofy: CofyStore): Promise<CofyIntegrationCards> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: cofyStoreContext, initialValue: cofy });
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);

  const element = new CofyIntegrationCards();
  element.slug = "test";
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

/** Ask the card list to delete the integration, as its cards' delete button does. */
async function deleteIntegration(element: CofyIntegrationCards): Promise<void> {
  const cards = element.shadowRoot!.querySelector("cofy-type-cards")!;
  cards.dispatchEvent(new CustomEvent("item-delete", { detail: { type: "evo", id: "evo" } }));
  await settled(element);
}

describe("cofy-integration-cards", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("deletes an integration after asking", async () => {
    const requests: Request[] = [];
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const element = await mount(store(requests));

    await deleteIntegration(element);

    expect(requests.filter((request) => request.method === "DELETE").map((request) => request.path)).toEqual([
      "/management/communities/test/integrations/evo",
    ]);
    expect(element.shadowRoot!.querySelector("cofy-problem-details")).toBeNull();
  });

  it("shows why the server refused a delete, with no way to force it", async () => {
    const requests: Request[] = [];
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const element = await mount(store(requests, { refuseDelete: true }));

    await deleteIntegration(element);

    expect(element.shadowRoot!.querySelector("cofy-problem-details")).not.toBeNull();
    expect(element.shadowRoot!.querySelector("wa-button")).toBeNull();
    expect(requests.filter((request) => request.method === "DELETE")).toHaveLength(1);
  });
});
