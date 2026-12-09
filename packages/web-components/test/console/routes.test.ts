import { describe, expect, it } from "vitest";

import { matchRoute, type Access } from "../../src/console/router.js";
import { MENU_FOOTER_GROUPS, MENU_GROUPS, routes } from "../../src/console/routes.js";

describe("routes", () => {
  it.each([
    ["/", "home", {}],
    ["/communities", "communities", {}],
    ["/communities/foo", "community", { slug: "foo" }],
    ["/communities/foo/modules", "modules", { slug: "foo" }],
    ["/communities/foo/modules/new/tariff", "newModule", { slug: "foo", type: "tariff" }],
    ["/communities/foo/integrations", "integrations", { slug: "foo" }],
    ["/communities/foo/assets", "assets", { slug: "foo" }],
    ["/communities/foo/assets/new/test_relay", "newAsset", { slug: "foo", type: "test_relay" }],
    ["/communities/foo/assets/pv-depot", "asset", { slug: "foo", name: "pv-depot" }],
    ["/communities/foo/sources", "sources", { slug: "foo" }],
    ["/communities/foo/tokens", "tokens", { slug: "foo" }],
    ["/communities/foo/allowed-types", "allowedTypes", { slug: "foo" }],
    ["/allowed-types", "typeAvailability", {}],
    ["/communities/foo/integrations/new/evo", "newIntegration", { slug: "foo", type: "evo" }],
    ["/communities/foo/integrations/evo", "integration", { slug: "foo", name: "evo" }],
    ["/communities/foo/resources/new/tariff", "newResource", { slug: "foo", kind: "tariff" }],
    ["/communities/foo/resources/new/member_source/demo_members", "newHeldResource", { slug: "foo", kind: "member_source", type: "demo_members" }],
    ["/communities/foo/sources/day_ahead", "source", { slug: "foo", name: "day_ahead" }],
    ["/communities/foo/modules/tariff/spot", "module", { slug: "foo", type: "tariff", name: "spot" }],
  ])("matches %s to the %s page", (path, name, params) => {
    const match = matchRoute(routes, path)!;

    expect(match.name).toBe(name);
    expect(match.params).toEqual(params);
  });

  it.each([
    ["typeAvailability", {}, "read", "allowed_types", null],
    ["modules", { slug: "foo" }, "read", "modules", "foo"],
    ["module", { slug: "foo", type: "tariff", name: "spot" }, "read", "modules", "foo"],
    ["newModule", { slug: "foo", type: "tariff" }, "create", "modules", "foo"],
    ["integrations", { slug: "foo" }, "read", "integrations", "foo"],
    ["integration", { slug: "foo", name: "entsoe" }, "read", "integrations", "foo"],
    ["newIntegration", { slug: "foo", type: "evo" }, "create", "integrations", "foo"],
    ["assets", { slug: "foo" }, "read", "assets", "foo"],
    ["asset", { slug: "foo", name: "pv-depot" }, "read", "assets", "foo"],
    ["newAsset", { slug: "foo", type: "test_relay" }, "create", "assets", "foo"],
    ["sources", { slug: "foo" }, "read", "resources", "foo"],
    ["source", { slug: "foo", name: "day_ahead" }, "read", "resources", "foo"],
    ["newSource", { slug: "foo", type: "evo_forecast" }, "create", "resources", "foo"],
    ["newIntegrationSource", { slug: "foo", integration: "prod", type: "evo_forecast" }, "create", "resources", "foo"],
    ["resource", { slug: "foo", name: "contract" }, "read", "resources", "foo"],
    ["newResource", { slug: "foo", kind: "tariff" }, "create", "resources", "foo"],
    ["newHeldResource", { slug: "foo", kind: "member_source", type: "demo_members" }, "create", "resources", "foo"],
    ["tokens", { slug: "foo" }, "read", "tokens", "foo"],
    ["grants", { slug: "foo" }, "read", "grants", "foo"],
    ["allowedTypes", { slug: "foo" }, "update", "allowed_types", "foo"],
  ] as const)("lets %s be seen by whoever may %s %s", (name, params, action, subject, slug) => {
    const asked: unknown[] = [];
    const access: Access = {
      get: () => undefined,
      can: (...args) => {
        asked.push(args);
        return false;
      },
    };

    expect(routes[name].allows(access, params)).toBe(false);
    expect(asked).toEqual([[action, subject, slug]]);
  });

  it("sends a community to its modules", () => {
    const access: Access = { get: () => undefined, can: () => false };

    expect(routes.community.redirect(access, { slug: "foo" })).toBe("/communities/foo/modules");
  });

  describe("home", () => {
    /** Someone with a role in *slugs*, who may create communities if *creates*. */
    function person(slugs: string[], creates = false): Access {
      const me = {
        email: "ann@example.com",
        name: null,
        system_admin: false,
        permissions: slugs.map((slug) => ({ slug, permissions: [] })),
      };
      return { get: () => me, can: (action, subject, slug) => creates && action === "create" && subject === "community" && slug === null };
    }

    it("is the one community of whoever has only that one, who has no list to pick from", () => {
      expect(routes.home.redirect(person(["demo"]))).toBe("/communities/demo/modules");
      expect(routes.communities.allows(person(["demo"]))).toBe(false);
    });

    it("is the list for whoever has several", () => {
      expect(routes.home.redirect(person(["demo", "evo"]))).toBe("/communities");
      expect(routes.communities.allows(person(["demo", "evo"]))).toBe(true);
    });

    it("is the list for whoever may create a community, with one or none", () => {
      expect(routes.home.redirect(person(["demo"], true))).toBe("/communities");
      expect(routes.home.redirect(person([], true))).toBe("/communities");
      expect(routes.communities.allows(person([], true))).toBe(true);
    });

    it("is itself for whoever has no community at all", () => {
      expect(routes.home.redirect(person([]))).toBeUndefined();
      expect(routes.communities.allows(person([]))).toBe(false);
    });
  });

  it("files every page the menu lists under one of its groups", () => {
    const groups = Object.values(routes).flatMap((route) => ("menu" in route ? [route.menu.group] : []));

    const known: readonly string[] = [...MENU_GROUPS, ...MENU_FOOTER_GROUPS];

    expect(groups.filter((group) => !known.includes(group))).toEqual([]);
  });
});
