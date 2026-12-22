"use client";

import React, { useCallback, useEffect, useState } from "react";
import { IconCheck, IconShield } from "@/components/Icons";
import { api } from "@/lib/api";

interface AnalyticsPanelProps {
  onRefreshDashboard: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

const NOTIF_LABELS: Record<string, string> = {
  high_match_jobs: "High-match jobs",
  new_applications: "New applications",
  successful_submissions: "Successful submissions",
  recruiter_responses: "Recruiter responses",
  interviews: "Interviews",
  assessments: "Assessments",
  followup_deadlines: "Follow-up deadlines",
  application_failures: "Application failures",
};

export function AnalyticsPanel({
  onRefreshDashboard,
  onNotice,
  onError,
}: AnalyticsPanelProps) {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getCareerAnalytics>> | null>(null);
  const [health, setHealth] = useState<Awaited<ReturnType<typeof api.getHealthMonitor>> | null>(null);
  const [notifPrefs, setNotifPrefs] = useState<Record<string, boolean>>({});
  const [confirmPurge, setConfirmPurge] = useState(false);
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    try {
      const [analytics, monitor, prefs] = await Promise.all([
        api.getCareerAnalytics(),
        api.getHealthMonitor(),
        api.getNotificationPrefs(),
      ]);
      setData(analytics);
      setHealth(monitor);
      setNotifPrefs(prefs);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed loading analytics.");
    }
  }, [onError]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const togglePref = async (key: string) => {
    setBusy(true);
    try {
      const next = await api.updateNotificationPrefs({ [key]: !notifPrefs[key] });
      setNotifPrefs(next);
      onNotice(`Updated notification preference: ${NOTIF_LABELS[key] || key}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed updating preference.");
    } finally {
      setBusy(false);
    }
  };

  const handlePauseAll = async () => {
    setBusy(true);
    try {
      await api.pauseAllAutomation();
      await loadAll();
      await onRefreshDashboard();
      onNotice("Paused ALL automation rules and background scheduler.");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Pause failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleResumeSafe = async () => {
    setBusy(true);
    try {
      await api.resumeSafeAutomation();
      await loadAll();
      await onRefreshDashboard();
      onNotice("Resumed safe discovery/drafting and scheduler (auto-submit remains gated).");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Resume failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePurgeData = async () => {
    setBusy(true);
    try {
      const res = await api.purgeApplicationData();
      setConfirmPurge(false);
      await loadAll();
      await onRefreshDashboard();
      onNotice(`Deleted stored application history (${JSON.stringify(res.deleted_counts)}).`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Purge failed.");
    } finally {
      setBusy(false);
    }
  };

  const s = data?.summary;

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Career Analytics &amp; Reliability Monitor</h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              100% real database metrics — zero fabricated charts or simulated statistics.
            </p>
          </div>
          <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void loadAll()}>
            Refresh Data
          </button>
        </div>

        <div className="stats-grid" style={{ marginBottom: 0 }}>
          <div className="stat-card">
            <div className="stat-label">Jobs Discovered</div>
            <div className="stat-value">{s?.jobs_discovered ?? 0}</div>
            <div className="stat-sub">{s?.jobs_matched ?? 0} AI matched</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Applications</div>
            <div className="stat-value">{s?.applications_prepared ?? 0}</div>
            <div className="stat-sub">{s?.applications_submitted ?? 0} submitted</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Interviews</div>
            <div className="stat-value">{s?.interviews_received ?? 0}</div>
            <div className="stat-sub">
              {s?.assessments_received ?? 0} assessment(s) &bull; {s?.offers ?? 0} offer(s)
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Rejections</div>
            <div className="stat-value">{s?.rejections ?? 0}</div>
            <div className="stat-sub">Recorded outcomes</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Response Rate</div>
            <div className="stat-value">{s?.response_rate_pct ?? 0}%</div>
            <div className="stat-sub">
              Interview conv: {s?.interview_conversion_rate_pct ?? 0}%
            </div>
          </div>
        </div>
      </div>

      <div className="dashboard-split">
        <div className="card" style={{ marginBottom: 0 }}>
          <h3 className="card-title" style={{ marginBottom: 12 }}>Performance by Job Source</h3>
          {(data?.by_source || []).length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>No job source records yet.</p>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border)", color: "var(--muted)" }}>
                    <th style={{ padding: "8px 6px" }}>Source</th>
                    <th style={{ padding: "8px 6px" }}>Jobs</th>
                    <th style={{ padding: "8px 6px" }}>Avg Match</th>
                    <th style={{ padding: "8px 6px" }}>Apps</th>
                    <th style={{ padding: "8px 6px" }}>Submitted</th>
                    <th style={{ padding: "8px 6px" }}>Interviews</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.by_source || []).map((row) => (
                    <tr key={row.source} style={{ borderBottom: "1px solid var(--border)" }}>
                      <td style={{ padding: "8px 6px", fontWeight: 600 }}>{row.source}</td>
                      <td style={{ padding: "8px 6px" }}>{row.jobs}</td>
                      <td style={{ padding: "8px 6px" }}>{row.avg_score}%</td>
                      <td style={{ padding: "8px 6px" }}>{row.applications}</td>
                      <td style={{ padding: "8px 6px" }}>{row.submitted}</td>
                      <td style={{ padding: "8px 6px" }}>{row.interviews}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <h3 className="card-title" style={{ marginBottom: 12 }}>Performance by CV Version</h3>
          {(data?.by_cv_version || []).length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>Upload a CV to track per-version outcomes.</p>
          ) : (
            <div style={{ overflowX: "auto" }}>
              <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
                <thead>
                  <tr style={{ textAlign: "left", borderBottom: "1px solid var(--border)", color: "var(--muted)" }}>
                    <th style={{ padding: "8px 6px" }}>CV Version</th>
                    <th style={{ padding: "8px 6px" }}>Apps</th>
                    <th style={{ padding: "8px 6px" }}>Submitted</th>
                    <th style={{ padding: "8px 6px" }}>Interviews</th>
                    <th style={{ padding: "8px 6px" }}>Offers</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.by_cv_version || []).map((row) => (
                    <tr key={row.cv_id} style={{ borderBottom: "1px solid var(--border)" }}>
                      <td style={{ padding: "8px 6px", fontWeight: 600 }}>{row.label}</td>
                      <td style={{ padding: "8px 6px" }}>{row.applications}</td>
                      <td style={{ padding: "8px 6px" }}>{row.submitted}</td>
                      <td style={{ padding: "8px 6px" }}>{row.interviews}</td>
                      <td style={{ padding: "8px 6px" }}>{row.offers}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="dashboard-split" style={{ marginTop: 16 }}>
        <div className="card" style={{ marginBottom: 0 }}>
          <h3 className="card-title" style={{ marginBottom: 10 }}>
            Smart Notification Preferences
          </h3>
          {Object.keys(NOTIF_LABELS).map((key) => (
            <div key={key} className="list-row" style={{ padding: "8px 0" }}>
              <span style={{ fontSize: 13.5 }}>{NOTIF_LABELS[key]}</span>
              <input
                type="checkbox"
                checked={notifPrefs[key] !== false}
                disabled={busy}
                onChange={() => void togglePref(key)}
              />
            </div>
          ))}
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
            <IconShield size={17} /> System Health &amp; Privacy Controls
          </h3>
          <div className="list-row">
            <div>
              <strong style={{ fontSize: 13.5 }}>Google OAuth (Gmail / Calendar)</strong>
              <div className="muted" style={{ fontSize: 12 }}>
                {health?.oauth?.connected
                  ? `Connected: ${health.oauth.account_email}`
                  : "Not connected — auto-send disabled"}
              </div>
            </div>
            <span className={`pill ${health?.oauth?.connected ? "pill-green" : "pill-amber"}`}>
              {health?.oauth?.connected ? <><IconCheck size={12} /> Active</> : "Disconnected"}
            </span>
          </div>
          <div className="list-row">
            <div>
              <strong style={{ fontSize: 13.5 }}>Scheduler &amp; Error Count</strong>
              <div className="muted" style={{ fontSize: 12 }}>
                State: {health?.scheduler?.state || "stopped"} &bull;{" "}
                {health?.recent_failures_count ?? 0} recent blocked/error log(s)
              </div>
            </div>
            <div className="row-actions">
              <button className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void handlePauseAll()}>
                Pause All
              </button>
              <button className="btn btn-success btn-sm" disabled={busy} onClick={() => void handleResumeSafe()}>
                Resume Safe
              </button>
            </div>
          </div>
          <hr className="divider" />
          <div style={{ fontSize: 13 }}>
            <strong>Delete Stored Application Data</strong>
            <p className="muted" style={{ margin: "4px 0 10px" }}>
              Removes applications, messages, notifications, interviews, and follow-ups while keeping your account and original CVs.
            </p>
            {!confirmPurge ? (
              <button
                className="btn btn-danger btn-sm"
                disabled={busy}
                onClick={() => setConfirmPurge(true)}
              >
                Delete Application History
              </button>
            ) : (
              <div className="row-actions">
                <button
                  className="btn btn-danger btn-sm"
                  disabled={busy}
                  onClick={() => void handlePurgeData()}
                >
                  Confirm Permanent Delete
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() => setConfirmPurge(false)}
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {((data?.failed_applications || []).length > 0 ||
        (data?.recent_errors_and_blocks || []).length > 0) && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3 className="card-title" style={{ marginBottom: 10 }}>
            Failed / Blocked Applications &amp; Recovery Log
          </h3>
          {(data?.failed_applications || []).map((fa) => (
            <div key={fa.application_id} className="list-row">
              <div>
                <strong>{fa.job_title}</strong> <span className="muted">@ {fa.company}</span>
                <div className="muted" style={{ fontSize: 12.5 }}>{fa.reason}</div>
              </div>
              <span className="pill pill-amber">{fa.status}</span>
            </div>
          ))}
          {(data?.recent_errors_and_blocks || []).slice(0, 6).map((err) => (
            <div key={err.id} className="list-row">
              <div>
                <span className="pill pill-red" style={{ marginRight: 8 }}>{err.agent_name}</span>
                <span style={{ fontSize: 13 }}>{err.summary}</span>
              </div>
              <span className="muted" style={{ fontSize: 11.5 }}>
                {err.created_at ? new Date(err.created_at).toLocaleString() : ""}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
