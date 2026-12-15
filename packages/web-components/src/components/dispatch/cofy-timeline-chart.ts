import { css, html, unsafeCSS } from "lit";
import type { TemplateResult } from "lit";
import { customElement, property } from "lit/decorators.js";
// uPlot reads `matchMedia` at import time, so it is imported only when a chart is actually drawn:
// a library consumer that never shows a chart must not pay an import-time side effect it cannot
// stub (its own test environment may not have one).
import type uPlot from "uplot";
import uPlotCss from "uplot/dist/uPlot.min.css?raw";

import { CofyElement } from "../../cofy-element.js";

/** One line of the chart: its label and its values, aligned with the timestamps; `null` is a gap. */
export interface TimelineSeries {
  label: string;
  values: (number | null)[];
  stroke: string;
}

/**
 * A time series chart of what was asked against what the signals said, drawn with uPlot and themed
 * through COFY's own tokens: the series colours are read from the host's CSS custom properties, so a
 * branded console re-colours the chart without touching this component.
 *
 * *timestamps* are Unix seconds, ascending; each series' values align with them.
 */
@customElement("cofy-timeline-chart")
export class CofyTimelineChart extends CofyElement {
  public static override styles = [
    unsafeCSS(uPlotCss),
    css`
      :host {
        display: block;
      }
      .chart {
        inline-size: 100%;
        block-size: 16rem;
      }
      .u-over {
        /* uPlot's own CSS hides the cursor crosshair until hovered; keep it, but never let it capture clicks. */
        pointer-events: none;
      }
    `,
  ];

  /** Unix seconds, ascending - x axis. */
  @property({ type: Array }) public timestamps: number[] = [];
  /** The lines to draw, each with its values aligned with {@link timestamps}. */
  @property({ type: Array }) public series: TimelineSeries[] = [];

  private chart: uPlot | null = null;
  private resize: ResizeObserver | null = null;

  public override render(): TemplateResult {
    return html`<div class="chart"></div>`;
  }

  public override firstUpdated(): void {
    void this.init();
  }

  /** Create the chart once uPlot has loaded; the data at creation time is what `updated` would set. */
  private async init(): Promise<void> {
    const host = this.shadowRoot!.querySelector(".chart") as HTMLDivElement;
    const { default: uPlot } = await import("uplot");
    if (!this.isConnected) return; // unmounted while uPlot was loading
    const styles = getComputedStyle(this);
    this.chart = new uPlot(
      {
        ...this.options(styles),
        width: host.clientWidth,
        height: host.clientHeight,
      },
      this.data(),
      host,
    );
    this.resize = new ResizeObserver((): void => {
      if (this.chart !== null && host.clientWidth > 0) this.chart.setSize({ width: host.clientWidth, height: host.clientHeight });
    });
    this.resize.observe(host);
  }

  public override disconnectedCallback(): void {
    this.resize?.disconnect();
    this.resize = null;
    this.chart?.destroy();
    this.chart = null;
    super.disconnectedCallback();
  }

  public override updated(): void {
    if (this.chart !== null) this.chart.setData(this.data());
  }

  /** uPlot's options but its size: themed axes and legend, no title or select. */
  private options(styles: CSSStyleDeclaration): Omit<uPlot.Options, "width" | "height"> {
    const muted = styles.getPropertyValue("--wa-color-neutral-60").trim() || "#666";
    const text = styles.getPropertyValue("--wa-color-text-normal").trim() || muted;
    const grid = styles.getPropertyValue("--wa-color-surface-border").trim() || "#ddd";
    return {
      title: "",
      class: "cofy-timeline",
      padding: [8, 8, 0, 0],
      cursor: { show: true, drag: { x: false, y: false } },
      legend: { show: true, live: false },
      axes: [
        {
          stroke: text,
          grid: { stroke: grid, width: 1 },
          ticks: { stroke: grid, width: 1 },
          values: (_self, splits): string[] => splits.map((value) => this.formatTime(value)),
        },
        {
          stroke: text,
          grid: { stroke: grid, width: 1 },
          ticks: { stroke: grid, width: 1 },
          values: (_self, splits): string[] => splits.map((value) => String(value)),
        },
      ],
      series: [{ label: "time" }, ...this.series.map((series) => ({ label: series.label, stroke: series.stroke, width: 2 }))],
    };
  }

  /** The uPlot data matrix: timestamps first, then one column per series. */
  private data(): uPlot.AlignedData {
    return [this.timestamps, ...this.series.map((series) => series.values)] as uPlot.AlignedData;
  }

  /** A Unix-seconds tick as a local HH:mm, or the date when the range spans days. */
  private formatTime(value: number): string {
    const date = new Date(value * 1000);
    const span = this.timestamps.length > 0 ? this.timestamps[this.timestamps.length - 1]! - this.timestamps[0]! : 0;
    if (span > 36 * 3600) return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
    return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  }
}

declare global {
  interface HTMLElementTagNameMap {
    "cofy-timeline-chart": CofyTimelineChart;
  }
}
