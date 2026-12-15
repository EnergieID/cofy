import { html } from "lit";

import type { Action, Subject } from "@cofy/frontend-sdk";

import { buildPath, type Access, type RouteDefinition, type RouteParams } from "./router.js";
import "./pages/admin/allowed-page.js";
import "./pages/communities-page.js";
import "./pages/community/allowed-types-page.js";
import "./pages/community/dispatch/dispatch-asset-page.js";
import "./pages/community/dispatch/dispatch-page.js";
import "./pages/community/dispatch/overrides-page.js";
import "./pages/community/grants-page.js";
import "./pages/community/integrations/integration-page.js";
import "./pages/community/integrations/integrations-page.js";
import "./pages/community/integrations/new-integration-page.js";
import "./pages/community/modules/module-page.js";
import "./pages/community/modules/modules-page.js";
import "./pages/community/modules/new-module-page.js";
import "./pages/community/resources/new-resource-page.js";
import "./pages/community/resources/resource-page.js";
import "./pages/community/sources/new-source-page.js";
import "./pages/community/sources/source-page.js";
import "./pages/community/sources/sources-page.js";
import "./pages/community/tokens-page.js";
import "./pages/home-page.js";

/**
 * The menu's groups, in order: down the side, then at its foot. The first is the console's top
 * level and goes without a heading; the menu lists a community's pages only inside a community,
 * as their paths need its slug.
 */
export const MENU_GROUPS = ["console", "configuration", "permissions"] as const;
export const MENU_FOOTER_GROUPS = ["administration"] as const;

/**
 * Every page, keyed by the name the rest of the app navigates by.
 *
 * Adding a page means writing its module and adding one entry here: the name, the path it
 * answers, what to render, who may see it and, for a page the menu lists, where. `render`
 * receives only the captured path parameters; everything else - stores, routing, the breadcrumb
 * trail - a page consumes from context.
 *
 * Matching runs in declaration order, so a pattern with a literal segment must come before
 * one whose parameter would also match it.
 */
/** A page for whoever may do *action* to *subject*: in the community it is about, or outside any one without a slug. */
function may(action: Action, subject: Subject): NonNullable<RouteDefinition["allows"]> {
  return (access: Access, { slug }: RouteParams): boolean => access.can(action, subject, slug ?? null);
}

/** The communities someone has a role in. */
function communitiesOf(access: Access): string[] {
  return access.get()?.permissions.flatMap(({ slug }) => (slug === null ? [] : [slug])) ?? [];
}

/** Whether someone has communities to pick from: several of them, or the right to create one. A list of one is not a choice. */
function picks(access: Access): boolean {
  return access.can("create", "community", null) || communitiesOf(access).length > 1;
}

export const routes = {
  /** Where the brand leads: the communities to pick from, the one community someone has, or - with none - a page saying so. */
  home: {
    path: "/",
    render: () => html`<cofy-home-page></cofy-home-page>`,
    redirect: (access): string | undefined => {
      if (picks(access)) return routes.communities.path;
      const [only] = communitiesOf(access);
      return only === undefined ? undefined : buildPath(routes.modules.path, { slug: only });
    },
  },
  communities: {
    path: "/communities",
    render: () => html`<cofy-communities-page></cofy-communities-page>`,
    allows: picks,
    menu: { group: "console", icon: "people-group" },
  },
  typeAvailability: {
    path: "/allowed-types",
    render: () => html`<cofy-allowed-page></cofy-allowed-page>`,
    allows: may("read", "allowed_types"),
    menu: { group: "administration", icon: "sliders" },
  },
  /** A community leads to its modules. */
  community: {
    path: "/communities/:slug",
    redirect: (_access, { slug }): string => buildPath(routes.modules.path, { slug: slug! }),
  },
  integrations: {
    path: "/communities/:slug/integrations",
    render: ({ slug }) => html`<cofy-integrations-page .slug=${slug}></cofy-integrations-page>`,
    allows: may("read", "integrations"),
    menu: { group: "configuration", icon: "plug" },
  },
  assets: {
    path: "/communities/:slug/assets",
    render: ({ slug }) => html`<cofy-assets-page .slug=${slug}></cofy-assets-page>`,
    allows: may("read", "assets"),
    menu: { group: "configuration", icon: "bolt" },
  },
  sources: {
    path: "/communities/:slug/sources",
    render: ({ slug }) => html`<cofy-sources-page .slug=${slug}></cofy-sources-page>`,
    allows: may("read", "resources"),
    menu: { group: "configuration", icon: "chart-line" },
  },
  modules: {
    path: "/communities/:slug/modules",
    render: ({ slug }) => html`<cofy-modules-page .slug=${slug}></cofy-modules-page>`,
    allows: may("read", "modules"),
    menu: { group: "configuration", icon: "cubes" },
  },
  /** The fleet of assets the community's dispatch loop commands, live. */
  dispatch: {
    path: "/communities/:slug/dispatch",
    render: ({ slug }) => html`<cofy-dispatch-page .slug=${slug}></cofy-dispatch-page>`,
    allows: may("read", "modules"),
    menu: { group: "console", icon: "tower-broadcast" },
  },
  dispatchAsset: {
    path: "/communities/:slug/dispatch/assets/:name",
    render: ({ slug, name }) => html`<cofy-dispatch-asset-page .slug=${slug} .name=${name}></cofy-dispatch-asset-page>`,
    allows: may("read", "modules"),
  },
  overrides: {
    path: "/communities/:slug/dispatch/overrides",
    render: ({ slug }) => html`<cofy-overrides-page .slug=${slug}></cofy-overrides-page>`,
    allows: may("read", "modules"),
  },
  tokens: {
    path: "/communities/:slug/tokens",
    render: ({ slug }) => html`<cofy-tokens-page .slug=${slug}></cofy-tokens-page>`,
    allows: may("read", "tokens"),
    menu: { group: "permissions", icon: "key" },
  },
  grants: {
    path: "/communities/:slug/grants",
    render: ({ slug }) => html`<cofy-grants-page .slug=${slug}></cofy-grants-page>`,
    allows: may("read", "grants"),
    menu: { group: "permissions", icon: "user-shield" },
  },
  allowedTypes: {
    path: "/communities/:slug/allowed-types",
    render: ({ slug }) => html`<cofy-community-allowed-page .slug=${slug}></cofy-community-allowed-page>`,
    allows: may("update", "allowed_types"),
    menu: { group: "permissions", icon: "list-check" },
  },
  newModule: {
    path: "/communities/:slug/modules/new/:type",
    render: ({ slug, type }) => html`<cofy-new-module-page .slug=${slug} .type=${type}></cofy-new-module-page>`,
    allows: may("create", "modules"),
  },
  module: {
    path: "/communities/:slug/modules/:type/:name",
    render: ({ slug, type, name }) =>
      html`<cofy-module-page .slug=${slug} .moduleId=${{ type, name }}></cofy-module-page>`,
    allows: may("read", "modules"),
  },
  newIntegration: {
    path: "/communities/:slug/integrations/new/:type",
    render: ({ slug, type }) => html`<cofy-new-integration-page .slug=${slug} .type=${type}></cofy-new-integration-page>`,
    allows: may("create", "integrations"),
  },
  integration: {
    path: "/communities/:slug/integrations/:name",
    render: ({ slug, name }) => html`<cofy-integration-page .slug=${slug} .name=${name}></cofy-integration-page>`,
    allows: may("read", "integrations"),
  },
  newAsset: {
    path: "/communities/:slug/assets/new/:type",
    render: ({ slug, type }) => html`<cofy-new-asset-page .slug=${slug} .type=${type}></cofy-new-asset-page>`,
    allows: may("create", "assets"),
  },
  asset: {
    path: "/communities/:slug/assets/:name",
    render: ({ slug, name }) => html`<cofy-asset-page .slug=${slug} .name=${name}></cofy-asset-page>`,
    allows: may("read", "assets"),
  },
  newSource: {
    path: "/communities/:slug/sources/new/:type",
    render: ({ slug, type }) => html`<cofy-new-source-page .slug=${slug} .type=${type}></cofy-new-source-page>`,
    allows: may("create", "resources"),
  },
  /** A source added from the page of the integration it reads from. */
  newIntegrationSource: {
    path: "/communities/:slug/integrations/:integration/sources/new/:type",
    render: ({ slug, integration, type }) =>
      html`<cofy-new-source-page .slug=${slug} .integration=${integration} .type=${type}></cofy-new-source-page>`,
    allows: may("create", "resources"),
  },
  source: {
    path: "/communities/:slug/sources/:name",
    render: ({ slug, name }) => html`<cofy-source-page .slug=${slug} .name=${name}></cofy-source-page>`,
    allows: may("read", "resources"),
  },
  newHeldResource: {
    path: "/communities/:slug/resources/new/:kind/:type",
    render: ({ slug, kind, type }) =>
      html`<cofy-new-resource-page .slug=${slug} .kind=${kind} .type=${type}></cofy-new-resource-page>`,
    allows: may("create", "resources"),
  },
  newResource: {
    path: "/communities/:slug/resources/new/:kind",
    render: ({ slug, kind }) => html`<cofy-new-resource-page .slug=${slug} .kind=${kind}></cofy-new-resource-page>`,
    allows: may("create", "resources"),
  },
  resource: {
    path: "/communities/:slug/resources/:name",
    render: ({ slug, name }) => html`<cofy-resource-page .slug=${slug} .name=${name}></cofy-resource-page>`,
    allows: may("read", "resources"),
  },
} as const satisfies Record<string, RouteDefinition>;

/** The name of a page, for navigating and linking. */
export type RouteName = keyof typeof routes;
