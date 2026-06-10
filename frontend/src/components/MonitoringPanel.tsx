import type { ControllerMonitoringResponse } from "../types";

interface MonitoringPanelProps {
  monitoring: ControllerMonitoringResponse | null;
  text: MonitoringText;
}

export interface MonitoringText {
  title: string;
  subtitle: string;
  lastUpdated: string;
  refreshEvery: (seconds: number) => string;
  waiting: string;
  disabled: string;
  totalClients: string;
  connectedAps: string;
  offlineAps: string;
  avgUtil: string;
  maxUtil: string;
  apName: string;
  apStatus: string;
  clients: string;
  utilization: string;
  noData: string;
  pollError: string;
  statusConnected: string;
  statusOffline: string;
  statusUnknown: string;
}

export function MonitoringPanel({ monitoring, text }: MonitoringPanelProps) {
  const status = monitoring?.status;
  const latest = monitoring?.latest;

  if (!monitoring) {
    return (
      <section className="card monitoring-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.waiting}</p>
      </section>
    );
  }

  if (!status || !status.enabled) {
    return (
      <section className="card monitoring-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.disabled}</p>
      </section>
    );
  }

  return (
    <section className="card monitoring-panel" aria-label={text.title}>
      <div className="section-heading">
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <div className="monitoring-meta">
          {status ? <span>{text.refreshEvery(status.interval_seconds)}</span> : null}
          {latest ? (
            <span>{text.lastUpdated}: {formatTimestamp(latest.collected_at)}</span>
          ) : null}
        </div>
      </div>

      {!latest ? (
        <p className="helper">{text.noData}</p>
      ) : (
        <>
          {latest.error ? <p role="alert" className="notice error">{latest.error}</p> : null}
          <div className="monitoring-summary">
            <SummaryMetric label={text.totalClients} value={latest.total_clients} />
            <SummaryMetric label={text.connectedAps} value={latest.connected_aps} tone="good" />
            <SummaryMetric label={text.offlineAps} value={latest.offline_aps} tone={latest.offline_aps > 0 ? "critical" : "good"} />
            <SummaryMetric label={text.avgUtil} value={formatPercent(latest.avg_channel_util_pct)} tone={utilTone(latest.avg_channel_util_pct)} />
            <SummaryMetric label={text.maxUtil} value={formatPercent(latest.max_channel_util_pct)} tone={utilTone(latest.max_channel_util_pct)} />
          </div>

          <div className="monitoring-table-wrap">
            <table className="monitoring-table">
              <thead>
                <tr>
                  <th>{text.apName}</th>
                  <th>{text.apStatus}</th>
                  <th>{text.clients}</th>
                  <th>{text.utilization}</th>
                </tr>
              </thead>
              <tbody>
                {latest.access_points.map((ap) => (
                  <tr key={ap.mac}>
                    <td>{ap.name}</td>
                    <td>
                      <span className={`status-pill ${ap.state}`}>
                        {formatApState(ap.state, text)}
                      </span>
                    </td>
                    <td>{ap.client_count}</td>
                    <td>
                      <div className="util-list">
                        {ap.radios.length === 0 ? (
                          <span>-</span>
                        ) : (
                          ap.radios.map((radio) => (
                            <div className="util-row" key={`${ap.mac}-${radio.band}`}>
                              <span className="util-label">{radio.band}</span>
                              <div className="util-bar" aria-hidden="true">
                                <span
                                  className={`util-fill ${utilToneClass(radio.utilization_pct)}`}
                                  style={{ width: `${Math.min(radio.utilization_pct ?? 0, 100)}%` }}
                                />
                              </div>
                              <span className="util-value">{formatPercent(radio.utilization_pct)}</span>
                            </div>
                          ))
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function StepHeader({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="step-header">
      <div>
        <h2>{title}</h2>
        <p>{subtitle}</p>
      </div>
    </div>
  );
}

function SummaryMetric({
  label,
  value,
  tone = "neutral"
}: {
  label: string;
  value: number | string;
  tone?: "neutral" | "good" | "critical" | "warning";
}) {
  return (
    <article className={`monitor-metric ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </article>
  );
}

function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "-";
  }
  return `${Math.round(value)}%`;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString();
}

function formatApState(state: string, text: MonitoringText): string {
  if (state === "connected") {
    return text.statusConnected;
  }
  if (state === "offline" || state === "disconnected") {
    return text.statusOffline;
  }
  return text.statusUnknown;
}

function utilToneClass(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "neutral";
  }
  if (value >= 80) {
    return "critical";
  }
  if (value >= 60) {
    return "warning";
  }
  return "good";
}

function utilTone(value: number | null | undefined): "neutral" | "good" | "critical" | "warning" {
  if (value === null || value === undefined) {
    return "neutral";
  }
  if (value >= 80) {
    return "critical";
  }
  if (value >= 60) {
    return "warning";
  }
  return "good";
}
