import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ResearchRun, UsageSnapshot } from "../api/types";
import { GUEST_TOKEN_KEY } from "../auth/token";
import { AppRoutes } from "../App";
// Load chart dependencies during test collection so the assertion waits only for React.
import "./EvaluationPage";
import { TokenProvider } from "../auth/token";

const sseCalls: { url: string; headers?: Record<string, string>; signal?: AbortSignal }[] = [];

const SNAPSHOT = {
  run_id: "run-1",
  wording: "Evidence assessed against stored passages. This is not an absolute fact-check.",
  report: {
    version: 1,
    markdown: "Stored finding cites ev_sq1_1.\n\n<script>alert(1)</script>",
    approval_state: "awaiting_review",
    created_at: "2026-11-07T00:00:00Z",
  },
  sources: [
    {
      source_id: "src_sq1_1",
      url: "https://example.test/transit",
      canonical_url: "https://example.test/transit",
      domain: "example.test",
      title: "Transit note",
      excerpt: "Excerpt",
      extraction_method: "snippet",
      retrieved_at: null,
      content_hash: "abc",
    },
  ],
  passages: [
    { evidence_id: "ev_sq1_1", source_id: "src_sq1_1", subquestion_id: "sq1", quote: "Quoted sentence." },
  ],
  claims: [
    {
      claim_id: "cl1",
      text: "A claim",
      status: "insufficient",
      verification_reason: "No overlap.",
      evidence_ids: ["ev_sq1_1"],
    },
  ],
  usage: {
    llm_calls: null,
    prompt_tokens: null,
    completion_tokens: null,
    total_tokens: null,
    search_calls: null,
    estimated_cost_usd: null,
  },
};

vi.mock("@microsoft/fetch-event-source", () => ({
  fetchEventSource: (
    url: string,
    options: {
      headers?: Record<string, string>;
      signal?: AbortSignal;
      onopen?: (response: Response) => Promise<void>;
      onmessage?: (message: { event: string; data: string }) => void;
      onerror?: (error: unknown) => void;
    },
  ) =>
    new Promise<void>((resolve) => {
      sseCalls.push({ url, headers: options.headers, signal: options.signal });
      options.signal?.addEventListener("abort", () => resolve(), { once: true });
      if (String(url).includes("reconnect-me")) {
        options.onerror?.(new Error("drop"));
        return;
      }
      void options
        .onopen?.(new Response(null, { status: 200, headers: { "content-type": "text/event-stream" } }))
        .then(() => {
          options.onmessage?.({ event: "snapshot", data: JSON.stringify(snapshot) });
          if (world.run.status === "review_required") {
            options.onmessage?.({ event: "stream.closed", data: JSON.stringify({ status: world.run.status }) });
            resolve();
          }
        });
    }),
}));

const world: { usage: UsageSnapshot; run: ResearchRun } = {
  usage: {
    identity_scope: "guest",
    one_use_consumed: false,
    one_use_refunded: false,
    run_ids: [] as string[],
    global_max_active_runs: 1,
    global_active_runs: 0,
    global_daily_cap: 3,
    global_daily_starts: 0,
    limits: { max_sources: 6, max_parallel_workers: 2, max_wall_clock_seconds: 180 },
    llm_calls: null as number | null,
    prompt_tokens: null as number | null,
    completion_tokens: null as number | null,
    total_tokens: null as number | null,
    search_calls: null as number | null,
    estimated_cost_usd: null,
    note: "One run per issued guest token, not one verified run per person.",
  },
  run: {
    run_id: "run-1",
    status: "cancelled",
    topic: "Public transit reliability",
    approval_status: null,
    stop_reason: "cancelled",
    created_at: "2026-11-07T00:00:00Z",
    started_at: "2026-11-07T00:00:01Z",
    finished_at: "2026-11-07T00:01:00Z",
    attempts: 1,
    cancel_requested: true,
    provider_work_started: true,
    error_code: "cancelled",
    budgets: {},
  },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  function Wrap({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={client}>
        <TokenProvider>
          <MemoryRouter initialEntries={[path]}>{children}</MemoryRouter>
        </TokenProvider>
      </QueryClientProvider>
    );
  }
  return render(<AppRoutes />, { wrapper: Wrap });
}

let snapshot = SNAPSHOT;

beforeEach(() => {
  snapshot = SNAPSHOT;
  sseCalls.length = 0;
  sessionStorage.clear();
  sessionStorage.removeItem("researchmind.dismissedNotices");
  world.usage.one_use_consumed = false;
  world.usage.run_ids = [];
  world.usage.llm_calls = null;
  world.usage.prompt_tokens = null;
  world.usage.completion_tokens = null;
  world.usage.total_tokens = null;
  world.usage.search_calls = null;
  world.usage.estimated_cost_usd = null;
  world.run.status = "cancelled";
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("token=") || url.includes("authorization=")) return json({ code: "unauthorized", message: "no" }, 401);
    if (url.includes("/health/ready")) {
      return json({ status: "ready", database: "ok", use_mock_provider: true, roles: [], allowlist_size: 1 });
    }
    if (url.includes("/me/usage")) return json(world.usage);
    if (url.includes("/events")) return json({ run_id: "run-1", events: [{ sequence_id: 4, type: "worker.failed", payload: { subquestion_id: "sq1" }, created_at: "2026-11-07T00:00:02Z" }] });
    if (url.endsWith("/research-runs") && init?.method === "POST") {
      const headers = new Headers(init.headers);
      if (!headers.get("Authorization")?.startsWith("Bearer ")) return json({ code: "unauthorized", message: "Guest token is missing or invalid." }, 401);
      return json({ ...world.run, status: "queued", run_id: "run-1", reused: false }, 202);
    }
    if (url.endsWith("/approve")) world.run.status = "queued";
    if (url.includes("/research-runs/")) return json(world.run);
    return json({ code: "not_found", message: "missing" }, 404);
  }));
});

describe("research console screens", () => {
  it("asks for verification before a guest token exists", async () => {
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "Enter demo" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Verification token" })).toBeInTheDocument();
  });

  it("does not poll while waiting for review and resumes on approval", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.run.status = "review_required";
    vi.useFakeTimers();
    const view = renderAt("/runs/run-1/report");
    try {
      await act(() => vi.advanceTimersByTimeAsync(100));
      await act(() => vi.advanceTimersByTimeAsync(100));
      expect(sseCalls).toHaveLength(1);
      expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
      const requests = vi.mocked(fetch).mock.calls.length;
      await act(() => vi.advanceTimersByTimeAsync(120000));
      expect(vi.mocked(fetch).mock.calls).toHaveLength(requests);
      expect(sseCalls).toHaveLength(1);
      await act(async () => screen.getByRole("button", { name: "Approve" }).click());
      await act(() => vi.advanceTimersByTimeAsync(100));
      expect(sseCalls).toHaveLength(2);
      expect(sseCalls[1].headers?.["last-event-id"]).toBe("4");
    } finally {
      view.unmount();
      vi.useRealTimers();
    }
  });

  it("avoids parallel status polling while the active stream is healthy", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.run.status = "running";
    vi.useFakeTimers();
    const view = renderAt("/runs/run-1");
    try {
      await act(() => vi.advanceTimersByTimeAsync(100));
      await act(() => vi.advanceTimersByTimeAsync(100));
      expect(sseCalls).toHaveLength(1);
      const requests = vi.mocked(fetch).mock.calls.length;
      await act(() => vi.advanceTimersByTimeAsync(60000));
      expect(vi.mocked(fetch).mock.calls).toHaveLength(requests);
    } finally {
      view.unmount();
      vi.useRealTimers();
    }
  });

  it("pauses the stream when hidden and resumes from its cursor", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.run.status = "running";
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    try {
      renderAt("/runs/run-1");
      await waitFor(() => expect(sseCalls).toHaveLength(1));
      hidden.mockReturnValue(true);
      act(() => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(sseCalls[0].signal?.aborted).toBe(true);
      hidden.mockReturnValue(false);
      act(() => { document.dispatchEvent(new Event("visibilitychange")); });
      await waitFor(() => expect(sseCalls).toHaveLength(2));
      expect(sseCalls[1].headers?.["last-event-id"]).toBe("4");
    } finally {
      hidden.mockRestore();
    }
  });

  it("opens the passage linked to a claim and respects source filters", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    snapshot = {
      ...SNAPSHOT,
      sources: [...SNAPSHOT.sources, { ...SNAPSHOT.sources[0], source_id: "src_b", title: "Other", domain: "second.test" }],
      passages: [...SNAPSHOT.passages, { ...SNAPSHOT.passages[0], evidence_id: "ev_b", source_id: "src_b", quote: "Second quote" }],
      claims: [...SNAPSHOT.claims, { ...SNAPSHOT.claims[0], claim_id: "cl2", text: "Claim two", evidence_ids: ["ev_b"] }],
    };
    renderAt("/runs/run-1/evidence?claim=cl2");
    expect((await screen.findByText("Second quote")).closest("article")).toHaveClass("highlight");
    expect(screen.getByRole("button", { name: /Claim two/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.selectOptions(screen.getByLabelText("Domain"), "example.test");
    expect(screen.queryByText("Second quote")).toBeNull();
    expect(screen.getByText("Quoted sentence.")).toBeInTheDocument();
  });

  it("blocks a second start and offers the saved run", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.usage.one_use_consumed = true;
    world.usage.run_ids = ["run-1"];
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "Your demo run is used" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start research" })).toBeDisabled();
    expect(screen.getByRole("link", { name: "Open run" })).toHaveAttribute("href", "/runs/run-1");
  });

  it("shows a cancelled run from the saved status while the channel connects", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    renderAt("/runs/run-1");
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Process" })).toBeInTheDocument();
    expect(screen.getByText("Cancelled", { selector: ".pill" })).toBeInTheDocument();
    expect(screen.getByText("Partial result")).toBeInTheDocument();
    expect(screen.getByText("Insufficient evidence")).toBeInTheDocument();
    expect(screen.getByLabelText("Run notices")).toBeInTheDocument();
    expect(await screen.findByText(/live updates|saved on server/i)).toBeInTheDocument();
    expect(sseCalls.at(-1)?.url).not.toMatch(/token|authorization/i);
    expect(sseCalls.at(-1)?.headers?.Authorization).toMatch(/^Bearer /);
  });

  it("keeps dismissed run notices closed across Live and Report", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    const user = userEvent.setup();
    const { unmount } = renderAt("/runs/run-1");
    expect(await screen.findByText("Insufficient evidence")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Dismiss Insufficient evidence" }));
    expect(screen.queryByText("Insufficient evidence")).toBeNull();
    unmount();
    renderAt("/runs/run-1/report");
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(screen.queryByText("Insufficient evidence")).toBeNull();
  });

  it("does not flash a Reconnecting notice when opening a saved run", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    renderAt("/runs/run-1");
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(screen.queryByText("Reconnecting")).toBeNull();
  });

  it("keeps the saved status visible when the channel drops", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.run = { ...world.run, status: "queued", stop_reason: null, finished_at: null, cancel_requested: false };
    renderAt("/runs/reconnect-me");
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Process" })).toBeInTheDocument();
    expect(screen.getByText("Queued", { selector: ".pill" })).toBeInTheDocument();
  });

  it("sanitizes the stored report and shows unknown cost on the usage screen", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.run = { ...world.run, status: "review_required" };
    renderAt("/runs/run-1/report");
    expect(await screen.findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(await screen.findByText(/Stored finding cites/)).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByRole("link", { name: "ev_sq1_1" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Critics" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export Markdown" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Print / save as PDF" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export Markdown" }).closest(".no-print")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Critics" }).closest(".no-print")).toBeTruthy();
  });

  it("shows list-price cost estimate when ledger totals exist", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    world.usage.run_ids = ["run-1"];
    world.usage.llm_calls = 4;
    world.usage.prompt_tokens = 1200;
    world.usage.completion_tokens = 350;
    world.usage.total_tokens = 1550;
    world.usage.search_calls = 3;
    world.usage.estimated_cost_usd = "0.015260";
    renderAt("/usage");
    expect(await screen.findByRole("heading", { name: "Account usage" })).toBeInTheDocument();
    const account = screen.getByRole("heading", { name: "Account usage" }).closest("section");
    expect(account).toBeTruthy();
    const metric = (label: string) =>
      Array.from(account!.querySelectorAll("dt"))
        .find((node) => node.textContent === label)
        ?.parentElement?.querySelector("dd")?.textContent;
    expect(metric("Model calls")).toBe("4");
    expect(metric("Prompt tokens")).toBe("1200");
    expect(metric("Total tokens")).toBe("1550");
    expect(metric("Search calls")).toBe("3");
    expect(metric("Estimated cost (USD)")).toBe("$0.015260");
    expect(screen.getByText(/blended list-price token rate/i)).toBeInTheDocument();
  });

  it("does not offer a guest benchmark or invent an accuracy figure", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    renderAt("/evaluation");
    expect(
      await screen.findByRole("heading", { name: /Offline harness results|Offline evaluation snapshot/i }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /benchmark/i })).toBeNull();
    expect(screen.queryByText(/%/)).toBeNull();
    expect(screen.getByText(/20\/20 matched expectations|matched expectations/i)).toBeInTheDocument();
    // Bundled publish may include Muse means; skipped/trace metrics stay non-numeric labels.
    expect(screen.getAllByText(/skipped/i).length).toBeGreaterThan(0);
  });

  it("starts a run with headers rather than a query token", async () => {
    sessionStorage.setItem(GUEST_TOKEN_KEY, "g".repeat(24));
    const user = userEvent.setup();
    renderAt("/");
    const box = await screen.findByRole("textbox", { name: "Research question" });
    await user.type(box, "Public transit reliability");
    await user.click(screen.getByRole("button", { name: "Start research" }));
    const fetchMock = vi.mocked(fetch);
    const post = fetchMock.mock.calls.find((call) => {
      const init = call[1] as RequestInit | undefined;
      return init?.method === "POST" && String(call[0]).includes("/research-runs");
    });
    expect(post).toBeTruthy();
    expect(String(post?.[0])).not.toMatch(/token|authorization/i);
    const headers = new Headers((post?.[1] as RequestInit).headers);
    expect(headers.get("Authorization")).toMatch(/^Bearer /);
    expect(headers.get("Idempotency-Key")).toBeTruthy();
  });
});
