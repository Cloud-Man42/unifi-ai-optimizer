import { useEffect, useState } from "react";

import type { HealthStatus } from "../types";

interface HealthCardProps {
  loadHealth: () => Promise<HealthStatus>;
}

export function HealthCard({ loadHealth }: HealthCardProps) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  async function refresh() {
    setIsLoading(true);
    setError(null);
    try {
      setHealth(await loadHealth());
    } catch (err) {
      setHealth(null);
      setError(err instanceof Error ? err.message : "Unable to load health");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  if (isLoading) {
    return <section aria-label="Application health" className="card">Loading health...</section>;
  }

  if (error) {
    return (
      <section aria-label="Application health" className="card">
        <h2>Health check failed</h2>
        <p role="alert">{error}</p>
        <button type="button" onClick={() => void refresh()}>
          Retry
        </button>
      </section>
    );
  }

  const reachable = health?.unifi_reachable ?? false;

  return (
    <section aria-label="Application health" className="card">
      <h2>Health</h2>
      <p>Status: {health?.status}</p>
      <p>Mode: {health?.mock_mode ? "Mock" : "Live"}</p>
      <p>UniFi: {reachable ? "Reachable" : "Unavailable"}</p>
    </section>
  );
}
