import { beforeEach, describe, expect, it } from "vitest";

import { CofyModulesPage } from "../../../src/console/pages/community/modules/modules-page.js";
import { CofyIntegrationsPage } from "../../../src/console/pages/community/integrations/integrations-page.js";
import { CofyNewIntegrationPage } from "../../../src/console/pages/community/integrations/new-integration-page.js";
import { ANN, mount } from "../support/mount.js";

/** Once the community's name has loaded and the trail is published. */
async function settled(element: HTMLElement & { updateComplete: Promise<boolean> }): Promise<void> {
  await element.updateComplete;
  await new Promise((resolve) => setTimeout(resolve, 10));
  await element.updateComplete;
}

function page<T extends HTMLElement & { slug: string }>(element: T): T {
  element.slug = "foo";
  return element;
}

describe("a community's pages", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("trail from the community to their section", async () => {
    const { element, crumbs } = await mount(page(new CofyIntegrationsPage()), ANN, "/communities/foo/integrations");
    await settled(element);

    expect(crumbs.crumbs).toEqual([{ label: "Klimaan", href: "/communities/foo" }, { label: "Integrations" }]);
  });

  it("lead from the community to its modules", async () => {
    const { element, crumbs } = await mount(page(new CofyModulesPage()), ANN, "/communities/foo/modules");
    await settled(element);

    expect(crumbs.crumbs).toEqual([{ label: "Klimaan", href: "/communities/foo" }, { label: "Modules" }]);
  });

  it("head each section with the community's header", async () => {
    const { element } = await mount(page(new CofyIntegrationsPage()), ANN, "/communities/foo/integrations");

    expect(element.shadowRoot!.querySelector("cofy-community-header")).not.toBeNull();
  });

  it("trail through the section to a page inside it, which goes without the header", async () => {
    const newIntegration = Object.assign(new CofyNewIntegrationPage(), { type: "evo" });
    const { element, crumbs } = await mount(page(newIntegration), ANN, "/communities/foo/integrations/new/evo");
    await settled(element);

    expect(crumbs.crumbs).toEqual([
      { label: "Klimaan", href: "/communities/foo" },
      { label: "Integrations", href: "/communities/foo/integrations" },
      { label: "New evo integration" },
    ]);
    expect(element.shadowRoot!.querySelector("cofy-community-header")).toBeNull();
  });
});
