import { describe, expect, it, vi } from "vitest";
import { apiUrl, createRun, getReady, streamUrl } from "./client";

describe("api client", () => {
  it("refuses credentials in the URL", () => {
    expect(() => apiUrl("/api/v1/research-runs?token=secret")).toThrow(/URL/);
    expect(streamUrl("run-1")).not.toMatch(/token|authorization/i);
  });

  it("rejects a not-ready status and handles malformed and interrupted success bodies", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ status: "not_ready" }, { status: 503 }))
      .mockResolvedValueOnce(new Response("invalid json"))
      .mockResolvedValueOnce(new Response(new ReadableStream({
        start(controller) {
          controller.error(new DOMException("body read failed", "AbortError"));
        },
      })));
    vi.stubGlobal("fetch", fetchMock);
    try {
      await expect(getReady()).rejects.toMatchObject({ status: 503, code: "not_ready" });
      await expect(createRun("guest", "Transit", "abc")).rejects.toMatchObject({ code: "invalid_response" });
      await expect(createRun("guest", "Transit", "abc")).rejects.toMatchObject({ code: "network" });
      expect(fetchMock).toHaveBeenCalledTimes(3);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("sends the bearer token and idempotency key as headers", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ run_id: "run-1", status: "queued" }), { status: 202 }));
    vi.stubGlobal("fetch", fetchMock);
    await createRun("guest-token-value", "Transit", "idem-1");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).not.toMatch(/token|authorization|idem/i);
    const headers = new Headers(init.headers);
    expect(headers.get("Authorization")).toBe("Bearer guest-token-value");
    expect(headers.get("Idempotency-Key")).toBe("idem-1");
    vi.unstubAllGlobals();
  });
});
