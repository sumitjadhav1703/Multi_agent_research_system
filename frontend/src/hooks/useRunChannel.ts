import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useSyncExternalStore } from "react";
import type { ResearchRun } from "../api/types";
import { ApiError, getEvents, getRun } from "../api/client";
import { consumeRunStream } from "../api/sse";
import { useToken } from "../auth/token";
import { maxSequence, TERMINAL_STATUSES } from "../domain/runView";
import { runStore } from "../state/runStore";

function subscribeVisibility(onChange: () => void) {
  document.addEventListener("visibilitychange", onChange);
  return () => document.removeEventListener("visibilitychange", onChange);
}

function isVisible() {
  return !document.hidden;
}

export function useRunChannel(runId: string | undefined) {
  const { token, clearToken } = useToken();
  const queryClient = useQueryClient();
  const visible = useSyncExternalStore(subscribeVisibility, isVisible);
  const version = useSyncExternalStore(runStore.subscribe, runStore.getVersion, runStore.getVersion);
  const entry = runId ? runStore.get(runId) : undefined;
  void version;

  const runQuery = useQuery({
    queryKey: ["run", runId],
    enabled: visible && Boolean(token && runId),
    queryFn: () => getRun(token as string, runId as string),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (!status || status === "review_required" || TERMINAL_STATUSES.has(status)) return false;
      // The lease now emits run.running. Poll only while the stream is unavailable.
      return entry?.connection === "live" ? false : 15000;
    },
  });

  const eventsQuery = useQuery({
    queryKey: ["events", runId, "seed"],
    enabled: visible && Boolean(token && runId),
    staleTime: Infinity,
    queryFn: () => getEvents(token as string, runId as string, 0),
  });

  useEffect(() => {
    if (!runId || !eventsQuery.data) return;
    runStore.merge(runId, eventsQuery.data.events);
  }, [runId, eventsQuery.data]);

  useEffect(() => {
    if (runQuery.error instanceof ApiError && runQuery.error.status === 401) clearToken();
    if (eventsQuery.error instanceof ApiError && eventsQuery.error.status === 401) clearToken();
  }, [runQuery.error, eventsQuery.error, clearToken]);

  // A fresh visit still needs the snapshot. After a server close, wait for an
  // action or a focus refresh to change the status before opening another stream.
  const status = runQuery.data?.status;
  const settled = entry?.connection === "closed" && (!status || entry.closedStatus === status);
  const streamEnabled = visible && !eventsQuery.isLoading && !settled;
  useEffect(() => {
    if (!runId || !token || !streamEnabled) return;
    const controller = new AbortController();
    const after = maxSequence(runStore.get(runId)?.events ?? []);
    // Only surface "Reconnecting" after a live drop — never on first connect or tab remount.
    const prior = runStore.get(runId)?.connection ?? "idle";
    if (prior === "live" || prior === "reconnecting") {
      runStore.setConnection(runId, "reconnecting");
    }
    void consumeRunStream({
      token,
      runId,
      after,
      signal: controller.signal,
      onOpen: () => runStore.setConnection(runId, "live"),
      onEvent: (event) => {
        runStore.merge(runId, [event]);
        // Fetch the current status on lifecycle transitions, including older replay logs.
        if (/^(run|review)\./.test(event.type) && event.type !== "run.accepted") {
          void queryClient.invalidateQueries({ queryKey: ["run", runId] }, { cancelRefetch: false });
        }
      },
      onSnapshot: (snapshot) => runStore.setSnapshot(runId, snapshot),
      onClosed: (status) => {
        queryClient.setQueryData<ResearchRun>(["run", runId], (run) => run && { ...run, status });
        runStore.setConnection(runId, "closed", status);
        void queryClient.invalidateQueries({ queryKey: ["run", runId] });
        void queryClient.invalidateQueries({ queryKey: ["usage"] });
      },
      onUnauthorized: () => clearToken(),
      onDrop: () => {
        runStore.setConnection(runId, "reconnecting");
      },
    });
    return () => {
      controller.abort();
      const current = runStore.get(runId)?.connection;
      // Avoid a stale "live" that would flash Reconnecting the next time this run mounts.
      if (current === "live" || current === "reconnecting") {
        runStore.setConnection(runId, "idle");
      }
    };
  }, [runId, token, streamEnabled, clearToken, queryClient]);

  return {
    runQuery,
    eventsQuery,
    events: entry?.events ?? [],
    snapshot: entry?.snapshot ?? null,
    connection: entry?.connection ?? "idle",
  };
}
