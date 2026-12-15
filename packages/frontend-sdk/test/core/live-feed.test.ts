import { describe, expect, it, vi } from "vitest";

import { LiveFeed } from "../../src/core/live-feed.js";

/** A stream whose lines a test pushes by hand, as the server's NDJSON would arrive. */
interface ControlledStream {
  response: Response;
  push: (line: string) => void;
  close: () => void;
}

function controlledStream(): ControlledStream {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({
    start(c): void {
      controller = c;
    },
  });
  const encoder = new TextEncoder();
  return {
    response: new Response(stream, { status: 200, headers: { "content-type": "application/x-ndjson" } }),
    push: (line: string): void => controller.enqueue(encoder.encode(`${line}\n`)),
    // Cancelling the reader (what stop does) closes the controller too; closing again is not an error here.
    close: (): void => {
      try {
        controller.close();
      } catch {
        // already closed
      }
    },
  };
}

const sleep = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(condition: () => boolean): Promise<void> {
  for (let attempt = 0; attempt < 200 && !condition(); attempt++) await sleep(5);
  if (!condition()) throw new Error("condition did not become true");
}

describe("LiveFeed", () => {
  it("applies each line as the whole snapshot, replacing what it held", async () => {
    const first = controlledStream();
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => Promise.resolve(first.response),
      parse: (line: string): number[] => JSON.parse(line) as number[],
      backoff: { initial: 1, max: 5 },
    });
    feed.start();
    await waitFor((): boolean => feed.connected);
    first.push("[1,2]");
    await waitFor((): boolean => feed.items?.length === 2);
    first.push("[3]");
    await waitFor((): boolean => feed.items?.length === 1);
    expect(feed.items).toEqual([3]);
    feed.stop();
  });

  it("reconnects after the stream ends, asking open again", async () => {
    const first = controlledStream();
    const second = controlledStream();
    const opens: string[] = [];
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => {
        opens.push("open");
        return Promise.resolve(opens.length === 1 ? first.response : second.response);
      },
      parse: (line: string): number[] => JSON.parse(line) as number[],
      backoff: { initial: 1, max: 5 },
    });
    feed.start();
    await waitFor((): boolean => feed.connected);
    first.push("[1]");
    await waitFor((): boolean => feed.items?.[0] === 1);
    first.close();
    await waitFor((): boolean => opens.length === 2);
    await waitFor((): boolean => feed.connected);
    second.push("[2]");
    await waitFor((): boolean => feed.items?.[0] === 2);
    feed.stop();
    expect(opens.length).toBe(2);
  });

  it("stops on a 401, reports it, and does not retry", async () => {
    const onUnauthenticated = vi.fn();
    const opens: number[] = [];
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => {
        opens.push(1);
        return Promise.resolve(new Response(JSON.stringify({ title: "Unauthorized", status: 401 }), { status: 401 }));
      },
      parse: (line: string): number[] => JSON.parse(line) as number[],
      onUnauthenticated,
      backoff: { initial: 1, max: 5 },
    });
    feed.start();
    await waitFor((): boolean => feed.unauthorized);
    expect(onUnauthenticated).toHaveBeenCalledOnce();
    await sleep(20);
    expect(opens).toHaveLength(1);
    expect(feed.connected).toBe(false);
  });

  it("skips a line that does not parse", async () => {
    const stream = controlledStream();
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => Promise.resolve(stream.response),
      parse: (line: string): number[] => JSON.parse(line) as number[],
      backoff: { initial: 1, max: 5 },
    });
    feed.start();
    await waitFor((): boolean => feed.connected);
    stream.push("not json");
    stream.push("[7]");
    await waitFor((): boolean => feed.items?.[0] === 7);
    expect(feed.items).toEqual([7]);
    feed.stop();
  });

  it("stop ends the loop: no further opens after the current stream closes", async () => {
    const first = controlledStream();
    let opens = 0;
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => {
        opens++;
        return Promise.resolve(first.response);
      },
      parse: (line: string): number[] => JSON.parse(line) as number[],
      backoff: { initial: 1, max: 5 },
    });
    feed.start();
    await waitFor((): boolean => feed.connected);
    feed.stop();
    first.close();
    await sleep(30);
    expect(opens).toBe(1);
    expect(feed.connected).toBe(false);
  });
});

describe("LiveFeed stop/start race", () => {
  it("stop during backoff then start again runs one loop, not two", async () => {
    const streams: { response: Response; close: () => void }[] = [];
    let opens = 0;
    const feed = new LiveFeed<number>({
      open: (): Promise<Response> => {
        opens++;
        const stream = controlledStream();
        streams.push(stream);
        return Promise.resolve(stream.response);
      },
      parse: (line: string): number[] => JSON.parse(line) as number[],
      backoff: { initial: 30, max: 100 },
    });
    feed.start();
    await waitFor((): boolean => feed.connected);
    streams[0]!.close(); // stream ends; the loop now sleeps in backoff
    await sleep(10);
    feed.stop();
    feed.start(); // during the old loop's backoff sleep
    await waitFor((): boolean => opens === 2 && feed.connected);
    await sleep(120); // longer than the backoff: a duplicate loop from before stop() would open again here
    expect(opens).toBe(2);
    feed.stop();
  });
});
