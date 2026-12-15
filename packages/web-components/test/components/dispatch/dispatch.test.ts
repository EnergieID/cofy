import { ContextProvider } from "@lit/context";
import { LiveFeed, type CofyStore, type Decision, type Override, type Twin } from "@cofy/frontend-sdk";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { cofyStoreContext, createI18n, i18nContext } from "../../../src/index.js";
import { CofyFleetTable } from "../../../src/components/dispatch/cofy-fleet-table.js";
import { CofyTwinDetail } from "../../../src/components/dispatch/cofy-twin-detail.js";
import { CofyOverrideList } from "../../../src/components/dispatch/cofy-override-list.js";
import { CofyOverrideDialog } from "../../../src/components/dispatch/cofy-override-dialog.js";

const TWIN_CONFORMING: Twin = {
  asset_id: "pv-1",
  desired: { percent: 100 },
  desired_layer: "strategy",
  desired_reason: null,
  desired_at: "2026-12-15T12:00:00Z",
  reported: { percent: 100 },
  reported_at: "2026-12-15T12:00:05Z",
  online: true,
  verdict: "conforming",
  lease_seq: 7,
  lease_until: "2026-12-15T12:15:00Z",
};

const TWIN_OFFLINE: Twin = {
  asset_id: "pv-2",
  desired: { percent: 0 },
  desired_layer: "strategy",
  desired_reason: null,
  desired_at: "2026-12-15T12:00:00Z",
  reported: null,
  reported_at: null,
  online: false,
  verdict: "offline",
  lease_seq: 6,
  lease_until: "2026-12-15T12:15:00Z",
};

/** A stream whose lines a test pushes by hand, as the community API's NDJSON would arrive. */
function controlledStream(): { response: Response; push: (line: string) => void } {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({ start(c): void { controller = c; } });
  return {
    response: new Response(stream, { status: 200, headers: { "content-type": "application/x-ndjson" } }),
    push: (line: string): void => controller.enqueue(new TextEncoder().encode(`${line}\n`)),
  };
}

async function settle(element: HTMLElement & { updateComplete: Promise<boolean> }): Promise<void> {
  await element.updateComplete;
  await new Promise((resolve) => setTimeout(resolve, 10));
  await element.updateComplete;
}

/** The parts of CofyStore the dispatch components read, with *overrides* for what a test controls. */
function fakeCofy(overrides: {
  feed?: LiveFeed<Twin>;
  overrides?: Override[];
  decisions?: Decision[];
  modules?: { type: string; name: string }[];
}): {
  cofy: CofyStore;
  feed: LiveFeed<Twin>;
  spies: {
    overrides: ReturnType<typeof vi.fn<() => Promise<Override[]>>>;
    requestOverride: ReturnType<typeof vi.fn<(slug: string, request: unknown) => Promise<Override>>>;
    cancelOverride: ReturnType<typeof vi.fn<() => Promise<void>>>;
    decisions: ReturnType<typeof vi.fn<() => Promise<Decision[]>>>;
  };
  stream: { response: Response; push: (line: string) => void };
} {
  const stream = controlledStream();
  const feed =
    overrides.feed ??
    new LiveFeed<Twin>({
      open: (): Promise<Response> => Promise.resolve(stream.response),
      parse: (line: string): Twin[] => JSON.parse(line) as Twin[],
      backoff: { initial: 10_000, max: 30_000 },
    });
  const spies = {
    overrides: vi.fn((): Promise<Override[]> => Promise.resolve(overrides.overrides ?? [])),
    requestOverride: vi.fn((_slug: string, request: unknown): Promise<Override> =>
      Promise.resolve({ id: "new", ...(request as object) } as Override)),
    cancelOverride: vi.fn((): Promise<void> => Promise.resolve()),
    decisions: vi.fn((): Promise<Decision[]> => Promise.resolve(overrides.decisions ?? [])),
  };
  const cofy = {
    dispatch: {
      twins: (): LiveFeed<Twin> => feed,
      overrides: spies.overrides,
      requestOverride: spies.requestOverride,
      cancelOverride: spies.cancelOverride,
      decisions: spies.decisions,
    },
    modules: { all: (): { type: string; name: string }[] => overrides.modules ?? [{ type: "dispatch", name: "default" }] },
  } as unknown as CofyStore;
  return { cofy, feed, spies, stream };
}

/** Mount *element* with *cofy* and the console's translations in context. */
async function mount<T extends HTMLElement & { updateComplete: Promise<boolean> }>(element: T, cofy: CofyStore): Promise<T> {
  const host = document.createElement("div");
  new ContextProvider(host, { context: cofyStoreContext, initialValue: cofy });
  new ContextProvider(host, { context: i18nContext, initialValue: createI18n({ language: "en", storage: null }) });
  document.body.append(host);
  host.append(element);
  await element.updateComplete;
  return element;
}

describe("cofy-fleet-table", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("shows the live twins, worst verdict first, and opens a row with asset-open", async () => {
    const { cofy, feed, stream } = fakeCofy({});
    const element = await mount(Object.assign(new CofyFleetTable(), { slug: "foo" }), cofy);
    stream.push(JSON.stringify([TWIN_CONFORMING, TWIN_OFFLINE]));
    await settle(element);

    const rows = [...element.shadowRoot!.querySelectorAll("tbody tr")];
    expect(rows.map((row) => row.querySelector("td")!.textContent)).toEqual(["pv-2", "pv-1"]);
    expect(rows[0]!.querySelector("wa-badge")!.textContent.trim()).toBe("Offline");
    expect(rows[1]!.querySelector("wa-badge")!.textContent.trim()).toBe("Conforming");

    let opened: string | null = null;
    element.addEventListener("asset-open", (event) => {
      opened = (event as CustomEvent<{ name: string }>).detail.name;
    });
    rows[1]!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(opened).toBe("pv-1");
    feed.stop();
  });

  it("says when the community has no dispatch module", async () => {
    const { cofy } = fakeCofy({ modules: [{ type: "timeseries", name: "default" }] });
    const element = await mount(Object.assign(new CofyFleetTable(), { slug: "foo" }), cofy);
    await settle(element);
    expect(element.shadowRoot!.textContent).toContain("no dispatch module");
  });

  it("says when the community API refused the token", async () => {
    const { cofy, feed } = fakeCofy({});
    const element = await mount(Object.assign(new CofyFleetTable(), { slug: "foo" }), cofy);
    feed.unauthorized = true; // as the stream's 401 sets it, after start
    await settle(element);
    expect(element.shadowRoot!.textContent).toContain("refused");
  });
});

describe("cofy-twin-detail", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("shows the twin's fields and the decision timeline", async () => {
    const decision: Decision = {
      id: 3,
      at: "2026-12-15T12:00:00Z",
      group: "pv",
      inputs: { p50: -80 },
      outputs: { "pv-1": { percent: 0 } },
      version: "dispatch-1",
    };
    const { cofy, feed, stream } = fakeCofy({ decisions: [decision] });
    const element = await mount(Object.assign(new CofyTwinDetail(), { slug: "foo", name: "pv-1" }), cofy);
    stream.push(JSON.stringify([TWIN_CONFORMING]));
    await settle(element);
    await settle(element);

    const text = element.shadowRoot!.textContent;
    expect(text).toContain("pv-1");
    expect(text).toContain("Conforming");
    expect(text).toContain('{"percent":100}');
    const chart = element.shadowRoot!.querySelector("cofy-timeline-chart");
    expect(chart).not.toBeNull();
    expect((chart as never as { timestamps: number[] }).timestamps).toEqual([Date.parse("2026-12-15T12:00:00Z") / 1000]);
    feed.stop();
  });
});

describe("cofy-override-list", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  const ACTIVE: Override = {
    id: "o1",
    scope: { kind: "asset", name: "pv-1" },
    layer: "asset_override",
    target: { percent: 0 },
    reason: "Storm coming",
    state: "active",
    requested_by: "ann@example.com",
    requested_at: "2026-12-15T11:00:00Z",
    end_at: "2026-12-15T13:00:00Z",
    decided_at: "2026-12-15T11:00:01Z",
    decided_reason: null,
  };
  const REJECTED: Override = { ...ACTIVE, id: "o2", state: "rejected", decided_reason: "Conflicts with the grid operator's directive" };

  it("lists overrides with their state and the dispatcher's reason, and cancels an active one", async () => {
    const { cofy, spies } = fakeCofy({ overrides: [ACTIVE, REJECTED] });
    const element = await mount(Object.assign(new CofyOverrideList(), { slug: "foo" }), cofy);
    await settle(element);

    const text = element.shadowRoot!.textContent;
    expect(text).toContain("asset:pv-1");
    expect(text).toContain("Active");
    expect(text).toContain("Rejected");
    expect(text).toContain("Conflicts with the grid operator's directive");

    const buttons = [...element.shadowRoot!.querySelectorAll("wa-button")];
    const cancel = buttons.find((button) => button.textContent.trim() === "Cancel")!;
    cancel.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await settle(element);
    expect(spies.cancelOverride).toHaveBeenCalledWith("foo", "o1");
    expect(spies.overrides).toHaveBeenCalledTimes(2); // once on connect, once after cancelling
  });
});

describe("cofy-override-dialog", () => {
  beforeEach(() => {
    document.body.replaceChildren();
  });

  it("requests an override with the scope, parsed target, reason and end time", async () => {
    const { cofy, spies } = fakeCofy({});
    const element = await mount(Object.assign(new CofyOverrideDialog(), { slug: "foo", open: true }), cofy);
    await settle(element);

    // In DOM order: name, reason, end time (the only one with a type).
    const inputs = [...element.shadowRoot!.querySelectorAll("wa-input")] as unknown as HTMLInputElement[];
    const [name, reason] = inputs;
    const set = (input: HTMLInputElement, value: string): void => {
      input.value = value;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    };
    set(name!, "pv-1");
    const textarea = element.shadowRoot!.querySelector("wa-textarea") as unknown as HTMLTextAreaElement;
    textarea.value = '{"percent": 0}';
    textarea.dispatchEvent(new Event("input", { bubbles: true }));
    set(reason!, "Storm coming");

    let saved = false;
    element.addEventListener("override-saved", () => {
      saved = true;
    });
    const buttons = [...element.shadowRoot!.querySelectorAll("wa-button")];
    const request = buttons.find((button) => button.textContent.trim() === "Request")!;
    request.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    await settle(element);

    expect(saved).toBe(true);
    expect(spies.requestOverride).toHaveBeenCalledOnce();
    const [slug, body] = spies.requestOverride.mock.calls[0]! as [string, { scope: unknown; target: unknown; reason: string; end_at: string }];
    expect(slug).toBe("foo");
    expect(body.scope).toEqual({ kind: "asset", name: "pv-1" });
    expect(body.target).toEqual({ percent: 0 });
    expect(body.reason).toBe("Storm coming");
    expect(Date.parse(body.end_at)).toBeGreaterThan(Date.now());
  });
});
