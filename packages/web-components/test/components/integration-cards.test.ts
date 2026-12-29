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

/** A store whose API answers the catalog, the integrations and the session, and refuses a plain delete. */
function store(requests: Request[], options: { refusePlainDelete?: boolean } = {}): CofyStore {
  const integrations = [{ type: "evo", credentials: {} }];
  const fetchStub = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { method } = request;
    const url = new URL(request.url);
    const path = url.pathname;
    requests.push({ method, path: path + url.search });
    let response: Response;
    if (path.endsWith("/catalog/integrations")) response = json(integrationCatalog);
    else if (path.endsWith("/integrations") && method === "GET") response = json(integrations);
    else if (path.endsWith("/auth/me")) response = json(me);
    else if (path.includes("/integrations/") && method === "DELETE") {
      if (options.refusePlainDelete === true && !url.search.includes("cascade")) {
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

/** The second button, retrying a refused delete with its cascading effects. */
function cascadeButton(element: CofyIntegrationCards): HTMLElement | null {
  return element.shadowRoot!.querySelector("wa-button[variant=danger]");
}

describe("cofy-integration-cards", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("deletes an integration after asking, with no second button when it succeeds", async () => {
    const requests: Request[] = [];
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const element = await mount(store(requests));

    await deleteIntegration(element);

    expect(requests.filter((request) => request.method === "DELETE").map((request) => request.path)).toEqual([
      "/management/communities/test/integrations/evo",
    ]);
    expect(element.shadowRoot!.querySelector("cofy-problem-details")).toBeNull();
    expect(cascadeButton(element)).toBeNull();
  });

  it("offers deleting anyway when the integration is still in use, and cascades on the second click", async () => {
    const requests: Request[] = [];
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const element = await mount(store(requests, { refusePlainDelete: true }));

    await deleteIntegration(element);

    // The plain delete was refused: the problem is shown, with a second button to accept the cascading effects.
    expect(element.shadowRoot!.querySelector("cofy-problem-details")).not.toBeNull();
    const retry = cascadeButton(element);
    expect(retry).not.toBeNull();
    expect(retry!.textContent).toContain("Delete anyway");

    retry!.click();
    await settled(element);

    expect(requests.filter((request) => request.method === "DELETE").map((request) => request.path)).toEqual([
      "/management/communities/test/integrations/evo",
      "/management/communities/test/integrations/evo?cascade=true",
    ]);
    expect(element.shadowRoot!.querySelector("cofy-problem-details")).toBeNull();
    expect(cascadeButton(element)).toBeNull();
  });
});
