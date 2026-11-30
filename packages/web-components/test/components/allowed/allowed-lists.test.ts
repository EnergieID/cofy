import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";
import { ApiClient, CofyStore, type TypeAvailability } from "@cofy/frontend-sdk";

import { CofyAllowedTypeList } from "../../../src/components/allowed/cofy-allowed-type-list.js";
import type { CofyAvailabilityDialog } from "../../../src/components/allowed/cofy-availability-dialog.js";
import { CofyAvailabilityList } from "../../../src/components/allowed/cofy-availability-list.js";
import { cofyStoreContext, i18nContext } from "../../../src/context.js";
import { testI18n } from "../../support/i18n.js";

interface Server {
  availability: TypeAvailability[];
  /** Every write sent, as method, path and body. */
  writes: { method: string; path: string; body: unknown }[];
}

function server(): Server {
  return {
    availability: [
      { group: "integration", type: "entsoe", description: "ENTSO-E", integration: "entsoe", default: true, exceptions: [] },
      { group: "source", type: "entsoe_day_ahead", description: "", integration: "entsoe", default: true, exceptions: [] },
      {
        group: "resource",
        type: "tariff",
        description: "An energy cost tariff.",
        integration: "energy_cost",
        default: false,
        exceptions: ["test"],
      },
      { group: "source", type: "directive", description: "Steps", integration: null, default: true, exceptions: [] },
      { group: "module", type: "billing", description: "Bills", integration: null, default: true, exceptions: [] },
    ],
    writes: [],
  };
}

/** Answers as the API would, with what *state* holds. */
function stubApi(state: Server): ApiClient {
  const fetchStub = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    const respond = (body: unknown): Response =>
      new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });

    if (path === "/management/communities") {
      return respond([
        { slug: "test", title: "Test" },
        { slug: "other", title: "Other" },
      ]);
    }
    if (path === "/management/allowed-types") return respond(state.availability);
    if (path === "/management/communities/test/allowed-types") {
      return respond(
        state.availability.map(({ group, type, description, integration, default: isDefault, exceptions }) => ({
          group,
          type,
          description,
          integration,
          allowed: isDefault !== exceptions!.includes("test"),
        })),
      );
    }
    const body = (await request.json()) as object;
    state.writes.push({ method: request.method, path, body });
    const [group, type] = path.split("/").slice(-2);
    // A write answers with the type as written: its availability, or whether the community may use it.
    const { group: g, type: t, description } = state.availability.find(
      (candidate) => candidate.group === group && candidate.type === type,
    )!;
    return respond({ group: g, type: t, description, ...body });
  };
  return new ApiClient({ fetch: fetchStub, baseUrl: "http://localhost" });
}

async function settle(element: HTMLElement & { updateComplete: Promise<unknown> }): Promise<void> {
  await element.updateComplete;
  await new Promise((resolve) => setTimeout(resolve, 10));
  await element.updateComplete;
}

async function mount<T extends HTMLElement & { updateComplete: Promise<unknown> }>(element: T, state: Server): Promise<T> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: cofyStoreContext, initialValue: new CofyStore(stubApi(state)) });
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);
  host.append(element);
  await settle(element);
  return element;
}

function row(element: HTMLElement, type: string): HTMLElement {
  return element.shadowRoot!.querySelector<HTMLElement>(`li[data-key="${type}"]`)!;
}

function toggle(control: Element, checked: boolean): void {
  (control as HTMLElement & { checked: boolean }).checked = checked;
  control.dispatchEvent(new Event("change"));
}

describe("cofy-allowed-type-list", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  async function list(state: Server): Promise<CofyAllowedTypeList> {
    const element = new CofyAllowedTypeList();
    element.slug = "test";
    return mount(element, state);
  }

  function checked(element: CofyAllowedTypeList, type: string): boolean {
    return row(element, type).querySelector<HTMLElement & { checked: boolean }>("wa-switch")!.checked;
  }

  it("has a card per integration, then one of the other sources and one of the module types", async () => {
    const element = await list(server());

    const cards = Array.from(
      element.shadowRoot!.querySelectorAll("cofy-collapsible-card"),
      (card) => card.getAttribute("data-integration") ?? card.getAttribute("data-group"),
    );
    const contents = (card: string): string[] =>
      Array.from(
        element.shadowRoot!.querySelectorAll(`[data-integration="${card}"] li, [data-group="${card}"] li`),
        (item) => item.getAttribute("data-key") ?? "",
      );

    expect(cards).toEqual(["energy_cost", "entsoe", "others", "modules"]);
    expect(contents("entsoe")).toEqual(["source/entsoe_day_ahead"]);
    expect(contents("energy_cost")).toEqual(["resource/tariff"]);
    expect(contents("others")).toEqual(["source/directive"]);
    expect(contents("modules")).toEqual(["module/billing"]);
  });

  it("switches on each type the community may use, and the integration itself on its card", async () => {
    const element = await list(server());
    const integration = element.shadowRoot!.querySelector('[data-integration="entsoe"] > [slot="action"] wa-switch')!;

    expect((integration as HTMLElement & { checked: boolean }).checked).toBe(true);
    expect(checked(element, "source/entsoe_day_ahead")).toBe(true);
    expect(checked(element, "resource/tariff")).toBe(true);
    expect(row(element, "resource/tariff").querySelector("cofy-type-label")!.shadowRoot!.textContent).toContain(
      "An energy cost tariff.",
    );
  });

  it("switches what an integration offers only while the integration is allowed", async () => {
    const state = server();
    state.availability[0]!.exceptions = ["test"];
    const element = await list(state);

    expect(row(element, "source/entsoe_day_ahead").querySelector("wa-switch")!.hasAttribute("disabled")).toBe(true);
    expect(row(element, "source/directive").querySelector("wa-switch")!.hasAttribute("disabled")).toBe(false);
  });

  it("allows and disallows a type to the community", async () => {
    const state = server();
    const element = await list(state);

    toggle(row(element, "source/entsoe_day_ahead").querySelector("wa-switch")!, false);
    await settle(element);
    toggle(row(element, "resource/tariff").querySelector("wa-switch")!, false);
    await settle(element);

    expect(state.writes).toEqual([
      {
        method: "PUT",
        path: "/management/communities/test/allowed-types/source/entsoe_day_ahead",
        body: { allowed: false },
      },
      { method: "PUT", path: "/management/communities/test/allowed-types/resource/tariff", body: { allowed: false } },
    ]);
  });
});

describe("cofy-availability-list", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  async function list(state: Server): Promise<CofyAvailabilityList> {
    const element = new CofyAvailabilityList();
    return mount(element, state);
  }

  function dialog(element: CofyAvailabilityList): CofyAvailabilityDialog {
    return element.shadowRoot!.querySelector("cofy-availability-dialog")!;
  }

  it("says where each type is available, and each integration on its card", async () => {
    const element = await list(server());

    expect(element.shadowRoot!.querySelector('[data-integration="entsoe"] > wa-button[slot="action"]')!.textContent).toContain(
      "Everywhere",
    );
    expect(row(element, "source/entsoe_day_ahead").textContent).toContain("Everywhere");
    expect(row(element, "resource/tariff").textContent).toContain("Only in 1 community");
  });

  it("changes a type's availability in a dialog", async () => {
    const state = server();
    const element = await list(state);

    row(element, "resource/tariff").click();
    await settle(element);
    await settle(dialog(element));
    const form = dialog(element).shadowRoot!;
    expect(form.querySelector<HTMLElement & { value: string[] }>("wa-select")!.value).toEqual(["test"]);
    expect(form.querySelector<HTMLElement & { label: string }>("wa-select")!.label).toBe("Only in");

    toggle(form.querySelector("wa-switch")!, true);
    const select = form.querySelector<HTMLElement & { value: string[] }>("wa-select")!;
    select.value = ["other"];
    select.dispatchEvent(new Event("change"));
    await settle(dialog(element));
    form.querySelector<HTMLElement>('wa-button[variant="brand"]')!.click();
    await settle(element);

    expect(state.writes).toEqual([
      { method: "PUT", path: "/management/allowed-types/resource/tariff", body: { default: true, exceptions: ["other"] } },
    ]);
    expect(dialog(element).open).toBe(false);
    expect(row(element, "resource/tariff").textContent).toContain("Everywhere but 1 community");
  });
});
