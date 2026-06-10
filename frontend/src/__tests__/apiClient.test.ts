import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiError } from "../apiClient";

function jsonResponse(body: unknown, init: ResponseInit = {}) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
    ...init
  });
}

describe("ApiClient", () => {
  it("binds the default global fetch correctly in browser environments", async () => {
    const originalFetch = globalThis.fetch;
    const fetcher = vi.fn(function (this: typeof globalThis) {
      if (this !== globalThis) {
        throw new TypeError("'fetch' called on an object that does not implement interface Window.");
      }
      return Promise.resolve(
        jsonResponse({
          status: "ok",
          mock_mode: false,
          unifi_reachable: true
        })
      );
    });
    vi.stubGlobal("fetch", fetcher);

    try {
      const client = new ApiClient();
      await expect(client.getHealth()).resolves.toMatchObject({ status: "ok" });
    } finally {
      vi.stubGlobal("fetch", originalFetch);
    }
  });

  it("fetches health from the configured base URL", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        status: "ok",
        mock_mode: true,
        unifi_reachable: true
      })
    );
    const client = new ApiClient({ baseUrl: "http://localhost:8080/", fetcher });

    const result = await client.getHealth();

    expect(fetcher).toHaveBeenCalledWith("http://localhost:8080/health", {
      headers: { Accept: "application/json" }
    });
    expect(result).toEqual({
      status: "ok",
      mock_mode: true,
      unifi_reachable: true
    });
  });

  it("fetches optimizer recommendations", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        analyzed_at: "2026-06-09T10:00:00Z",
        source: "mock",
        recommendations: [],
        rules_evaluated: ["ap_offline"]
      })
    );
    const client = new ApiClient({ fetcher });

    const result = await client.analyze();

    expect(fetcher).toHaveBeenCalledWith("/optimizer/analyze", {
      headers: { Accept: "application/json" }
    });
    expect(result.source).toBe("mock");
    expect(result.rules_evaluated).toEqual(["ap_offline"]);
  });

  it("lists controllers", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse([
        {
          id: "default",
          name: "Default UniFi Controller",
          base_url: "https://controller:8443",
          site: "default",
          verify_ssl: false,
          mock_mode: false,
          enabled: true,
          created_at: "2026-06-09T10:00:00Z",
          updated_at: "2026-06-09T10:00:00Z"
        }
      ])
    );
    const client = new ApiClient({ fetcher });

    const result = await client.listControllers();

    expect(fetcher).toHaveBeenCalledWith("/controllers", {
      headers: { Accept: "application/json" }
    });
    expect(result[0].id).toBe("default");
  });

  it("adds a controller without exposing credentials in response", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse(
        {
          id: "branch",
          name: "Branch",
          base_url: "https://branch:8443",
          site: "default",
          verify_ssl: false,
          mock_mode: false,
          enabled: true,
          created_at: "2026-06-09T10:00:00Z",
          updated_at: "2026-06-09T10:00:00Z"
        },
        { status: 201 }
      )
    );
    const client = new ApiClient({ fetcher });

    const result = await client.addController({
      name: "Branch",
      base_url: "https://branch:8443",
      username: "admin",
      password: "secret",
      site: "default",
      verify_ssl: false,
      mock_mode: false,
      enabled: true
    });

    expect(fetcher).toHaveBeenCalledWith("/controllers", {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: expect.stringContaining('"password":"secret"')
    });
    expect(result).not.toHaveProperty("password");
  });

  it("updates a controller without requiring password in payload", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        id: "branch",
        name: "Updated Branch",
        base_url: "https://updated:8443",
        site: "default",
        verify_ssl: false,
        mock_mode: false,
        enabled: true,
        created_at: "2026-06-09T10:00:00Z",
        updated_at: "2026-06-09T11:00:00Z"
      })
    );
    const client = new ApiClient({ fetcher });

    const result = await client.updateController("branch", {
      name: "Updated Branch",
      base_url: "https://updated:8443",
      site: "default",
      verify_ssl: false,
      mock_mode: false,
      enabled: true
    });

    expect(fetcher).toHaveBeenCalledWith("/controllers/branch", {
      method: "PUT",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({
        name: "Updated Branch",
        base_url: "https://updated:8443",
        site: "default",
        verify_ssl: false,
        mock_mode: false,
        enabled: true
      })
    });
    expect(result.name).toBe("Updated Branch");
  });

  it("deletes a controller", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    const client = new ApiClient({ fetcher });

    await client.deleteController("branch");

    expect(fetcher).toHaveBeenCalledWith("/controllers/branch", {
      method: "DELETE",
      headers: { Accept: "application/json" }
    });
  });

  it("requests an AI explanation for a recommendation", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        recommendation_id: "rec-1",
        provider: "ollama",
        model: "qwen2.5:0.5b-instruct",
        explanation: "AI guidance"
      })
    );
    const client = new ApiClient({ fetcher });

    const result = await client.explainRecommendation("rec-1");

    expect(fetcher).toHaveBeenCalledWith("/ai/explain", {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ recommendation_id: "rec-1" })
    });
    expect(result.explanation).toBe("AI guidance");
  });

  it("fetches controller monitoring metrics", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        status: {
          enabled: true,
          interval_seconds: 60,
          max_samples: 120,
          last_poll_at: "2026-06-09T10:00:00Z",
          next_poll_at: "2026-06-09T10:01:00Z",
          controllers_tracked: 1
        },
        latest: {
          controller_id: "default",
          controller_name: "Default UniFi Controller",
          collected_at: "2026-06-09T10:00:00Z",
          total_clients: 5,
          connected_aps: 2,
          offline_aps: 0,
          total_aps: 2,
          avg_channel_util_pct: 40,
          max_channel_util_pct: 55,
          access_points: []
        },
        history: []
      })
    );
    const client = new ApiClient({ fetcher });

    const result = await client.getControllerMonitoring("default", 30);

    expect(fetcher).toHaveBeenCalledWith("/monitoring/controllers/default?limit=30", {
      headers: { Accept: "application/json" }
    });
    expect(result.latest?.total_clients).toBe(5);
  });

  it("triggers a monitoring poll", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({
        status: {
          enabled: true,
          interval_seconds: 60,
          max_samples: 120,
          last_poll_at: "2026-06-09T10:00:00Z",
          next_poll_at: "2026-06-09T10:01:00Z",
          controllers_tracked: 1
        },
        snapshots: []
      })
    );
    const client = new ApiClient({ fetcher });

    await client.pollMonitoring();

    expect(fetcher).toHaveBeenCalledWith("/monitoring/poll", {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: "{}"
    });
  });

  it("throws ApiError with parsed response body for HTTP errors", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      jsonResponse({ detail: "Write actions are disabled" }, { status: 403 })
    );
    const client = new ApiClient({ fetcher });

    await expect(client.getHealth()).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      body: { detail: "Write actions are disabled" }
    });
  });

  it("propagates network failures", async () => {
    const fetcher = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    const client = new ApiClient({ fetcher });

    await expect(client.getHealth()).rejects.toThrow("Failed to fetch");
  });

  it("propagates invalid JSON from a successful response", async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response("not-json", { status: 200 }));
    const client = new ApiClient({ fetcher });

    await expect(client.getHealth()).rejects.toThrow();
  });
});
