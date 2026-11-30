import { css } from "lit";
import type { CSSResultGroup } from "lit";

/**
 * Styles for a `<ul class="rows">` inside a card: a row per item, separated by a line, none above the first as the card
 * already has one. A row with `tabindex` is clickable as a whole.
 */
export const rowListStyles: CSSResultGroup = css`
  ul.rows {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  ul.rows > li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--wa-space-s);
    min-block-size: var(--wa-form-control-height);
    padding-inline: var(--wa-space-xs);
    border-radius: var(--wa-border-radius-s);
  }
  ul.rows > li + li {
    border-block-start: var(--wa-border-width-s) solid var(--wa-color-surface-border);
  }
  ul.rows > li[tabindex] {
    cursor: pointer;
  }
  ul.rows > li[tabindex]:hover {
    background: var(--wa-color-neutral-fill-quiet);
  }
  ul.rows > li[tabindex]:focus-visible {
    outline: var(--wa-focus-ring);
    outline-offset: var(--wa-focus-ring-offset);
  }
`;
