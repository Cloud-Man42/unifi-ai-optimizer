import type { ControllerAIWatchResponse } from "../types";

interface AIWatchPanelProps {
  aiWatch: ControllerAIWatchResponse | null;
  text: AIWatchText;
}

export interface AIWatchText {
  title: string;
  subtitle: string;
  waiting: string;
  disabledAi: string;
  disabledWatch: string;
  inactive: string;
  lastEvaluated: string;
  refreshEvery: (seconds: number) => string;
  qualityScore: string;
  overallStatus: string;
  summary: string;
  concerns: string;
  suggestions: string;
  noData: string;
  skipped: string;
  error: string;
  statusGood: string;
  statusDegraded: string;
  statusCritical: string;
  statusUnknown: string;
  configTrend: string;
  configRules: string;
  configTrigger: string;
}

export function AIWatchPanel({ aiWatch, text }: AIWatchPanelProps) {
  const status = aiWatch?.status;
  const latest = aiWatch?.latest;

  if (!aiWatch) {
    return (
      <section className="card ai-watch-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.waiting}</p>
      </section>
    );
  }

  if (!status?.ai_enabled) {
    return (
      <section className="card ai-watch-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.disabledAi}</p>
      </section>
    );
  }

  if (!status.enabled) {
    return (
      <section className="card ai-watch-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.disabledWatch}</p>
      </section>
    );
  }

  if (!status.active) {
    return (
      <section className="card ai-watch-panel" aria-label={text.title}>
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <p className="helper">{text.inactive}</p>
      </section>
    );
  }

  return (
    <section className="card ai-watch-panel" aria-label={text.title}>
      <div className="section-heading">
        <StepHeader title={text.title} subtitle={text.subtitle} />
        <div className="monitoring-meta">
          <span>{text.refreshEvery(status.interval_seconds)}</span>
          {latest ? <span>{text.lastEvaluated}: {formatTimestamp(latest.evaluated_at)}</span> : null}
        </div>
      </div>

      <div className="ai-watch-config">
        <span>{text.configTrend}: {status.include_monitoring_trend ? `${status.trend_samples} samples` : "off"}</span>
        <span>{text.configRules}: {status.include_rule_findings ? "on" : "off"}</span>
        <span>{text.configTrigger}: {status.min_util_trigger > 0 ? `${status.min_util_trigger}% util` : "always"}</span>
      </div>

      {!latest ? (
        <p className="helper">{text.noData}</p>
      ) : (
        <>
          {latest.error ? <p role="alert" className="notice error">{latest.error}</p> : null}
          {latest.skipped ? <p className="helper">{text.skipped}: {latest.skip_reason ?? latest.summary}</p> : null}

          {!latest.skipped ? (
            <>
              <div className="ai-watch-summary">
                <article className={`monitor-metric ${statusTone(latest.overall_status)}`}>
                  <span>{text.qualityScore}</span>
                  <strong>{latest.quality_score ?? "-"}</strong>
                </article>
                <article className={`monitor-metric ${statusTone(latest.overall_status)}`}>
                  <span>{text.overallStatus}</span>
                  <strong>{formatOverallStatus(latest.overall_status, text)}</strong>
                </article>
              </div>

              <div className="ai-watch-body">
                <h3>{text.summary}</h3>
                <p>{latest.summary}</p>
              </div>

              {latest.concerns.length > 0 ? (
                <div className="ai-watch-body">
                  <h3>{text.concerns}</h3>
                  <ul className="ai-watch-list">
                    {latest.concerns.map((concern, index) => (
                      <li key={`${concern.title}-${index}`} className={`concern-item ${concern.severity}`}>
                        <strong>{concern.title}</strong>
                        <span>{concern.detail}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {latest.suggestions.length > 0 ? (
                <div className="ai-watch-body">
                  <h3>{text.suggestions}</h3>
                  <ul className="ai-watch-list suggestions">
                    {latest.suggestions.map((suggestion) => (
                      <li key={suggestion}>{suggestion}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : null}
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

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString();
}

function formatOverallStatus(status: string, text: AIWatchText): string {
  if (status === "good") {
    return text.statusGood;
  }
  if (status === "degraded") {
    return text.statusDegraded;
  }
  if (status === "critical") {
    return text.statusCritical;
  }
  return text.statusUnknown;
}

function statusTone(status: string): "good" | "warning" | "critical" | "neutral" {
  if (status === "good") {
    return "good";
  }
  if (status === "degraded") {
    return "warning";
  }
  if (status === "critical") {
    return "critical";
  }
  return "neutral";
}
