import { beforeEach, describe, expect, it } from "vitest";
import { ContextProvider } from "@lit/context";

import { CofyTypeCards } from "../../src/components/cards/cofy-type-cards.js";
import { i18nContext } from "../../src/context.js";
import { testI18n } from "../support/i18n.js";

async function mount(element: CofyTypeCards): Promise<CofyTypeCards> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: i18nContext, initialValue: testI18n() });
  document.body.append(host);
  host.append(element);
  await element.updateComplete;
  return element;
}

/** The collapsible card a type card is drawn in, once drawn. */
async function inner(card: HTMLElement): Promise<HTMLElement> {
  await (card as HTMLElement & { updateComplete: Promise<boolean> }).updateComplete;
  const collapsible = card.shadowRoot!.querySelector<HTMLElement & { updateComplete: Promise<boolean> }>("cofy-collapsible-card")!;
  await collapsible.updateComplete;
  return collapsible;
}

function cards(element: CofyTypeCards): HTMLElement[] {
  return Array.from(element.shadowRoot!.querySelectorAll("cofy-type-card"));
}

describe("cofy-type-cards", () => {
  beforeEach(() => document.body.replaceChildren());

  it("shows a card for every type, those in use first", async () => {
    const element = Object.assign(new CofyTypeCards(), {
      types: [
        { type: "tariff", description: "Prices" },
        { type: "directive", description: "Steps" },
        { type: "production", description: "Production" },
      ],
      items: [{ type: "production", id: "solar", label: "solar" }],
    });
    await mount(element);

    expect(cards(element).map((card) => card.getAttribute("data-type"))).toEqual(["production", "tariff", "directive"]);
    await (cards(element)[0] as HTMLElement & { updateComplete: Promise<boolean> }).updateComplete;
    expect((await inner(cards(element)[0]!)).shadowRoot!.querySelector("h3")!.textContent.replace(/\s+/g, " ").trim()).toBe("Production (1)");
  });

  it("reports adding one of a type, and opening or deleting an item", async () => {
    const element = Object.assign(new CofyTypeCards(), {
      types: [{ type: "tariff", description: "" }],
      items: [{ type: "tariff", id: "spot", label: "Spot" }],
      canCreate: true,
      canDelete: true,
    });
    await mount(element);
    const events: [string, unknown][] = [];
    for (const name of ["type-create", "item-open", "item-delete"]) {
      element.addEventListener(name, (event) => events.push([name, (event as CustomEvent).detail]));
    }
    const card = cards(element)[0]!;
    await (card as HTMLElement & { updateComplete: Promise<boolean> }).updateComplete;
    const open = card.shadowRoot!.querySelector("li")!;
    const remove = card.shadowRoot!.querySelector("li wa-button")!;
    const add = card.shadowRoot!.querySelector("wa-button.add")!;

    for (const button of [add, open, remove]) button.dispatchEvent(new MouseEvent("click"));

    expect(events).toEqual([
      ["type-create", { type: "tariff" }],
      ["item-open", { type: "tariff", id: "spot" }],
      ["item-delete", { type: "tariff", id: "spot" }],
    ]);
  });

  it("opens only a card with items", async () => {
    const element = Object.assign(new CofyTypeCards(), {
      types: [
        { type: "tariff", description: "" },
        { type: "directive", description: "" },
      ],
      items: [{ type: "tariff", id: "spot", label: "Spot" }],
    });
    await mount(element);
    const opens = [];
    for (const card of cards(element)) {
      const show = new CustomEvent("wa-show", { cancelable: true });
      (await inner(card)).shadowRoot!.querySelector("wa-details")!.dispatchEvent(show);
      opens.push(!show.defaultPrevented);
    }

    expect(opens).toEqual([true, false]);
  });

  it("puts last, and offers no Add for, a type nothing can be added of", async () => {
    const element = Object.assign(new CofyTypeCards(), {
      types: [
        { type: "billing", description: "", disabled: true },
        { type: "tariff", description: "" },
      ],
      items: [{ type: "billing", id: "old", label: "Old" }],
      canCreate: true,
    });
    await mount(element);
    const [first, last] = cards(element) as (HTMLElement & { updateComplete: Promise<boolean> })[];
    await last!.updateComplete;

    expect([first, last].map((card) => card!.getAttribute("data-type"))).toEqual(["tariff", "billing"]);
    expect(last!.shadowRoot!.querySelector(".add")).toBeNull();
    expect(last!.shadowRoot!.textContent).toContain("Needs an integration this community doesn't have.");
    expect(last!.shadowRoot!.querySelectorAll("li[data-key]")).toHaveLength(1);
  });

  it("says when nothing can be configured", async () => {
    const element = await mount(new CofyTypeCards());

    expect(element.shadowRoot!.textContent).toContain("Nothing can be configured here");
  });
});
