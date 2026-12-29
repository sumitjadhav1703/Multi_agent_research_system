import { TERMINAL_STATUSES } from "../domain/runView";
import type { ArtifactSnapshot, RunEvent } from "./types";
import { fetchEventSource } from "@microsoft/fetch-event-source";
import { streamUrl } from "./client";

export interface StreamHandlers {
  token: string;
  runId: string;
  after: number;
  signal: AbortSignal;
  onOpen: () => void;
  onEvent: (event: RunEvent) => void;
  onSnapshot: (snapshot: ArtifactSnapshot) => void;
  onClosed: (status: string) => void;
  onUnauthorized: () => void;
  onDrop: () => void;
}

export async function consumeRunStream(options: StreamHandlers): Promise<void> {
  let cursor = options.after;
  let failures = 0;
  while (!options.signal.aborted) {
    let finished = false;
    let stop = false;
    // Each attempt owns its signal. The library retains its abort listener until aborted.
    const attempt = new AbortController();
    const abort = () => attempt.abort();
    options.signal.addEventListener("abort", abort, { once: true });
    try {
      await fetchEventSource(streamUrl(options.runId), {
        method: "GET",
        signal: attempt.signal,
        // useRunChannel owns visibility so retries and polling also pause together.
        openWhenHidden: true,
        headers: streamHeaders(options.token, cursor),
        async onopen(response) {
          const type = response.headers.get("content-type") ?? "";
          if (response.ok && type.includes("text/event-stream")) {
            options.onOpen();
            return;
          }
          if (response.status === 401) {
            options.onUnauthorized();
            stop = true;
          } else if (response.status === 404) {
            stop = true;
          }
          throw new Error(`stream ${response.status}`);
        },
        onmessage(message) {
          if (!message.data || message.event === "heartbeat") return;
          let parsed: unknown;
          try {
            parsed = JSON.parse(message.data);
          } catch {
            return;
          }
          if (message.event === "snapshot" && parsed && typeof parsed === "object") {
            options.onSnapshot(parsed as ArtifactSnapshot);
            return;
          }
          if (message.event === "stream.closed") {
            const status = streamCloseStatus(parsed);
            if (status === "review_required" || TERMINAL_STATUSES.has(status)) {
              finished = true;
              options.onClosed(status);
              return;
            }
            throw new Error("stream closed transient");
          }
          if (!parsed || typeof parsed !== "object") return;
          const event = parsed as RunEvent;
          if (typeof event.sequence_id !== "number" || typeof event.type !== "string") return;
          if (event.sequence_id > cursor) failures = 0;
          cursor = Math.max(cursor, event.sequence_id);
          options.onEvent(event);
        },
        onerror(error) {
          // One retry loop owns both dropped connections and transient close frames.
          throw error;
        },
      });
    } catch {
      if (options.signal.aborted || finished || stop) return;
    } finally {
      options.signal.removeEventListener("abort", abort);
      abort();
    }
    if (finished || options.signal.aborted || stop) return;
    options.onDrop();
    const delay = Math.min(30000, 1500 * 2 ** Math.min(failures++, 5));
    await wait(delay * (0.8 + Math.random() * 0.2), options.signal);
  }
}

function streamCloseStatus(parsed: unknown): string {
  if (!parsed || typeof parsed !== "object") return "";
  const status = (parsed as { status?: unknown }).status;
  return typeof status === "string" ? status.trim() : "";
}

function streamHeaders(token: string, cursor: number): Record<string, string> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    Accept: "text/event-stream",
  };
  if (cursor > 0) headers["last-event-id"] = String(cursor);
  return headers;
}

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    function done() {
      signal.removeEventListener("abort", done);
      clearTimeout(timer);
      resolve();
    }
    const timer = setTimeout(done, ms);
    signal.addEventListener("abort", done, { once: true });
  });
}
