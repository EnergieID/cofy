import type { Crumb } from "../../../../index.js";

import { CofyCommunityPage } from "../cofy-community-page.js";

/**
 * What the pages of one source share: a source an integration offers, or a calculation belonging to one, is reached
 * through that integration's page, and the others through the calculations.
 */
export abstract class CofySourceTrailPage extends CofyCommunityPage {
  /** The trail to *last* through *integration*, the name of the one the source is on the page of, if any. */
  protected sourceTrail(integration: string | undefined, last: Crumb): Crumb[] {
    if (integration === undefined) return this.sectionTrail("sources", last);
    const href = this.routes.hrefFor("integration", { slug: this.slug, name: integration });
    return this.sectionTrail("integrations", { label: integration, href }, last);
  }

  /** Back to where the source is listed. */
  protected back(integration: string | undefined): void {
    if (integration === undefined) this.routes.navigate("sources", { slug: this.slug });
    else this.routes.navigate("integration", { slug: this.slug, name: integration });
  }
}
