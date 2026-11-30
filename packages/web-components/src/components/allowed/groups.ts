/** A type a system admin restricts, as far as grouping it goes. */
export interface GroupedType {
  group: string;
  type: string;
  integration?: string | null;
}

/** The types belonging to one integration: the integration type itself, if listed, and what it offers. */
export interface IntegrationGroup<T extends GroupedType> {
  integration: string;
  self: T | undefined;
  offered: T[];
}

/** The types, as a group per integration, the other sources, and the module types - each in the order given. */
export function groupTypes<T extends GroupedType>(
  types: readonly T[],
): { integrations: IntegrationGroup<T>[]; others: T[]; modules: T[] } {
  const integrations = new Map<string, IntegrationGroup<T>>();
  const others: T[] = [];
  const modules: T[] = [];
  for (const type of types) {
    if (type.group === "module") modules.push(type);
    else if (typeof type.integration === "string") {
      const group = integrations.get(type.integration) ?? { integration: type.integration, self: undefined, offered: [] };
      if (type.group === "integration") group.self = type;
      else group.offered.push(type);
      integrations.set(type.integration, group);
    } else others.push(type);
  }
  const sorted = [...integrations.values()].sort((a, b) => a.integration.localeCompare(b.integration));
  return { integrations: sorted, others, modules };
}

/** The key of a type, unique among them. */
export function typeKey(id: { group: string; type: string }): string {
  return `${id.group}/${id.type}`;
}
