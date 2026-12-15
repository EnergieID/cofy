import { State, stateProperty } from "@dodona/lit-state";

import { ProblemError } from "../errors.js";

export interface LiveFeedOptions<Item> {
  /**
   * Open the stream: a GET whose body is newline-delimited JSON, each line one snapshot of the whole
   * collection. Called again after every disconnect, so the token it carries is asked for fresh each time.
   */
  open: () => Promise<Response>;
  /** Read one line of the stream into the items it holds; the snapshot replaces what was held. */
  parse: (line: string) => Item[];
  /** Called when the stream answers 401, before the feed stops. */
  onUnauthenticated?: () => void;
  /** How long to wait before reconnecting, in milliseconds; doubles per failure up to `max`. */
  backoff?: { initial: number; max: number };
  /** Overridable so tests can supply their own clock. */
  sleep?: (ms: number) => Promise<void>;
}

/**
 * A collection that arrives as a stream rather than a single answer: the dispatch module's live twins.
 *
 * {@link start} opens the stream and each line replaces {@link items}; a dropped connection is
 * re-opened with a growing backoff until {@link stop} is called, so a page showing the fleet just
 * keeps following it. A 401 stops the feed and calls `onUnauthenticated` - a token that stopped
 * working is not retried, the login behind it is.
 *
 * A line that fails to parse is skipped: one bad line must not take the feed down.
 */
export class LiveFeed<Item> extends State {
  @stateProperty public items: Item[] | undefined = undefined;
  /** Whether a stream is open and being read right now. */
  @stateProperty public connected = false;
  /** Set when the API refused the token, which ends the feed; cleared by {@link start}. */
  @stateProperty public unauthorized = false;

  private readonly open: () => Promise<Response>;
  private readonly parse: (line: string) => Item[];
  private readonly onUnauthenticated?: () => void;
  private readonly backoff: { initial: number; max: number };
  private readonly sleep: (ms: number) => Promise<void>;

  private running = false;
  private run = 0;
  private failures = 0;
  private reader: ReadableStreamDefaultReader<Uint8Array> | null = null;

  public constructor(options: LiveFeedOptions<Item>) {
    super();
    this.open = options.open;
    this.parse = options.parse;
    this.onUnauthenticated = options.onUnauthenticated;
    this.backoff = options.backoff ?? { initial: 1_000, max: 30_000 };
    this.sleep = options.sleep ?? ((ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms)));
  }

  /** Open the stream and follow it until {@link stop}; safe to call again while running. */
  public start(): void {
    if (this.running) return;
    this.running = true;
    this.unauthorized = false;
    const run = ++this.run;
    void this.loop(run);
  }

  /** Stop following the stream; what was last read stays in {@link items}. */
  public stop(): void {
    this.running = false;
    this.run++; // ends any loop still sleeping in backoff, so stop/start never runs two
    this.reader?.cancel().catch(() => {});
    this.reader = null;
    this.connected = false;
  }

  private async loop(run: number): Promise<void> {
    while (this.running && run === this.run) {
      try {
        await this.follow(run);
        this.failures = 0;
      } catch (error) {
        if (!this.running || run !== this.run) return;
        if (isUnauthorized(error)) {
          this.unauthorized = true;
          this.running = false;
          this.connected = false;
          this.onUnauthenticated?.();
          return;
        }
      }
      if (!this.running || run !== this.run) return;
      const wait = Math.min(this.backoff.initial * 2 ** this.failures++, this.backoff.max);
      await this.sleep(wait);
    }
  }

  /** Read one open stream to its end, applying each line; ends early when its run was stopped or replaced. */
  private async follow(run: number): Promise<void> {
    const response = await this.open();
    if (run !== this.run) {
      // Stopped or replaced while opening; this stream belongs to no run, so do not read it.
      response.body?.cancel().catch(() => {});
      return;
    }
    if (!response.ok) {
      let parsed: unknown = null;
      try {
        parsed = await response.json();
      } catch {
        // Not a problem document; the status alone says what happened.
      }
      throw ProblemError.from(response.status, parsed);
    }
    this.connected = true;
    const body = response.body;
    if (body === null) {
      this.connected = false;
      return;
    }
    const reader = body.getReader();
    this.reader = reader;
    try {
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let newline: number;
        while ((newline = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, newline).trim();
          buffer = buffer.slice(newline + 1);
          if (line !== "") this.apply(line);
        }
      }
    } finally {
      if (run === this.run) this.connected = false;
      if (this.reader === reader) this.reader = null;
    }
  }

  private apply(line: string): void {
    try {
      this.items = this.parse(line);
    } catch {
      // A line that does not parse is skipped, not fatal.
    }
  }
}

function isUnauthorized(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { status?: unknown }).status === 401;
}
