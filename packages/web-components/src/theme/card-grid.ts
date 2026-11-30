import { css } from "lit";
import type { CSSResultGroup } from "lit";

/** Styles for a `<div class="cards">`: two columns of cards, or one where two would be narrower than 20rem each. */
export const cardGridStyles: CSSResultGroup = css`
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(max(min(100%, 20rem), calc((100% - var(--wa-space-m)) / 2)), 1fr));
    /* An opened card leaves its neighbour as it is. */
    align-items: start;
    gap: var(--wa-space-m);
  }
`;
