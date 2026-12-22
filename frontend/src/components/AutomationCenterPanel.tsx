"use client";

import React, { useCallback, useEffect, useState } from "react";
import { IconCheck, IconShield, IconSparkles } from "@/components/Icons";
import { api } from "@/lib/api";
import type {
  AgentActivityItem,
  AutomationRule,
  SchedulerStatus,
} from "@/lib/types";

interface AutomationCenterPanelProps {
  onRefreshDashboard: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

const DEFAULT_ROLES = [
  "Junior Full-Stack Developer",
  "Full-Stack Developer",
  "Frontend Developer",
  "Python Developer",
  "Django Developer",
  "Software Engineer Intern",
  "AI Application Developer",
];

function ruleByName(rules: AutomationRule[], name: string): AutomationRule | undefined {
  return rules.find((r) => r.rule_name === name);
}

export function AutomationCenterPanel({
  onRefreshDashboard,
  onNotice,
  onError,
}: AutomationCenterPanelProps) {
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null>(null);
  const [logs, setLogs] = useState<AgentActivityItem[]>([]);
  const [agentFilter, setAgentFilter] = useState("");
  const [autoPoll, setAutoPoll] = useState(false);
  const [busy, setBusy] = useState(false);

  // Editable preferences state synced from rules
  const [minMatchScore, setMinMatchScore] = useState("78");
  const [dailyLimit, setDailyLimit] = useState("5");
  const [preferredRolesText, setPreferredRolesText] = useState(DEFAULT_ROLES.join(", "));
  const [remoteOnly, setRemoteOnly] = useState(true);
  const [filterEntryLevels, setFilterEntryLevels] = useState(true);
  const [appMode, setAppMode] = useState<"manual" | "approval" | "auto">("approval");
  const [emailMode, setEmailMode] = useState<
    "draft_only" | "approve_before_sending" | "controlled_auto_send"
  >("approve_before_sending");
  const [discoveryEnabled, setDiscoveryEnabled] = useState(true);
  const [autoApplyEnabled, setAutoApplyEnabled] = useState(false);
  const [emailAssistantEnabled, setEmailAssistantEnabled] = useState(true);
  const [emailAutoSendEnabled, setEmailAutoSendEnabled] = useState(false);
  const [discoverySources, setDiscoverySources] = useState<string[]>([
    "sample",
    "remotive",
    "arbeitnow",
    "jobicy",
  ]);

  const loadData = useCallback(async () => {
    try {
      const [rList, sch, runLogs] = await Promise.all([
        api.listRules(),
        api.getSchedulerStatus(),
        api.getAgentRuns(40, agentFilter || undefined),
      ]);
      setRules(rList);
      setScheduler(sch);
      setLogs(runLogs);

      const disc = ruleByName(rList, "auto_job_discovery");
      const submit = ruleByName(rList, "auto_submit_applications");
      const email = ruleByName(rList, "auto_reply_routine_emails");

      if (disc) {
        setDiscoveryEnabled(disc.enabled);
        const cfg = disc.config || {};
        setRemoteOnly(cfg.remote_only !== false);
        setFilterEntryLevels(cfg.filter_entry_levels !== false);
        if (Array.isArray(cfg.preferred_roles) && cfg.preferred_roles.length > 0) {
          setPreferredRolesText(cfg.preferred_roles.join(", "));
        }
        if (Array.isArray(disc.allowed_sources) && disc.allowed_sources.length > 0) {
          setDiscoverySources(disc.allowed_sources);
        }
      }
      if (submit) {
        setAutoApplyEnabled(submit.enabled);
        setMinMatchScore(String(Math.round(Number(submit.min_compatibility_score) || 78)));
        setDailyLimit(String(submit.max_daily_actions ?? 0));
        const cfgMode = String((submit.config || {}).approval_mode || "approval");
        setAppMode(
          cfgMode === "manual" || cfgMode === "auto" ? cfgMode : "approval"
        );
      }
      if (email) {
        const ecfg = email.config || {};
        setEmailAssistantEnabled(ecfg.email_assistant_enabled !== false);
        setEmailAutoSendEnabled(email.enabled);
        const em = String(ecfg.email_mode || "approve_before_sending");
        setEmailMode(
          em === "draft_only" || em === "controlled_auto_send"
            ? em
            : "approve_before_sending"
        );
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed loading automation center.");
    }
  }, [agentFilter, onError]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (!autoPoll) return;
    const timer = window.setInterval(() => {
      void loadData();
    }, 15000);
    return () => window.clearInterval(timer);
  }, [autoPoll, loadData]);

  const toggleSource = (src: string) => {
    setDiscoverySources((prev) =>
      prev.includes(src) ? prev.filter((s) => s !== src) : [...prev, src]
    );
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const roles = preferredRolesText
        .split(",")
        .map((r) => r.trim())
        .filter(Boolean);
      const safeLimit = Math.max(0, Math.min(100, Number(dailyLimit) || 0));
      const safeScore = Math.max(0, Math.min(100, Number(minMatchScore) || 75));

      await api.updateRule("auto_job_discovery", {
        enabled: discoveryEnabled,
        allowed_sources: discoverySources.length ? discoverySources : ["remotive", "arbeitnow"],
        min_compatibility_score: Math.min(safeScore, 65),
        config: {
          remote_only: remoteOnly,
          filter_entry_levels: filterEntryLevels,
          preferred_roles: roles.length ? roles : DEFAULT_ROLES,
          respect_robots: true,
        },
      });

      const realAutoAllowed = appMode === "auto" && autoApplyEnabled;
      await api.updateRule("auto_submit_applications", {
        enabled: autoApplyEnabled,
        require_approval: !realAutoAllowed,
        min_compatibility_score: safeScore,
        max_daily_actions: safeLimit,
        config: {
          approval_mode: appMode,
          never_bypass_captcha: true,
          block_outdated_cv: true,
        },
      });

      const realEmailAuto =
        emailMode === "controlled_auto_send" && emailAutoSendEnabled;
      await api.updateRule("auto_reply_routine_emails", {
        enabled: emailAutoSendEnabled,
        require_approval: !realEmailAuto,
        config: {
          email_assistant_enabled: emailAssistantEnabled,
          email_mode: emailMode,
          allowed_classifications: ["application_confirmation"],
          never_auto_send_sensitive: true,
        },
      });

      await loadData();
      await onRefreshDashboard();
      onNotice("Automation Center rules saved and active.");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed saving automation settings.");
    } finally {
      setBusy(false);
    }
  };

  const handleSchedulerAction = async (
    action: "start" | "pause" | "resume" | "stop"
  ) => {
    setBusy(true);
    try {
      const next = await api.controlScheduler(action);
      setScheduler(next);
      await loadData();
      onNotice(`Scheduler state updated: ${next.state}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : `Scheduler ${action} failed.`);
    } finally {
      setBusy(false);
    }
  };

  const handleRecheckSaved = async () => {
    setBusy(true);
    try {
      const res = await api.recheckSavedJobs();
      await loadData();
      await onRefreshDashboard();
      onNotice(`Rechecked ${res.checked} saved job(s); marked ${res.expired} expired.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Saved job recheck failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunAutoApplyBatch = async () => {
    setBusy(true);
    try {
      const res = await api.runAutoApplyBatch(3);
      await loadData();
      await onRefreshDashboard();
      onNotice(
        `Auto-Apply (${res.mode}): ${res.processed} evaluated, ${res.prepared_count} prepared, ${res.submitted_count} verified submitted, ${res.blocked_count} blocked.`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Auto-Apply batch failed.");
    } finally {
      setBusy(false);
    }
  };

  const stateBadgeClass =
    scheduler?.state === "running"
      ? "pill-green"
      : scheduler?.state === "paused"
      ? "pill-amber"
      : "pill-gray";

  return (
    <div>
      <div className="hero-banner">
        <div>
          <div style={{ fontSize: 11.5, textTransform: "uppercase", letterSpacing: "0.08em", color: "#93c5fd", fontWeight: 700, marginBottom: 4 }}>
            CareerPilot Automation Center
          </div>
          <h2>Autonomous Rules, Safety Gates &amp; Scheduler</h2>
          <p>
            Configure explicit thresholds for discovery, safe browser auto-apply (never sample jobs or CAPTCHA bypass),
            and Gmail routine replies. All sensitive actions require your approval.
          </p>
        </div>
        <div className="row-actions" style={{ justifyContent: "flex-end" }}>
          <span className={`pill ${stateBadgeClass}`}>
            Scheduler: {scheduler?.state || "stopped"}
          </span>
          <button
            className="btn btn-primary btn-sm"
            disabled={busy}
            onClick={() => void handleRunAutoApplyBatch()}
          >
            <IconSparkles size={14} /> Run Auto-Apply Batch
          </button>
        </div>
      </div>

      <form onSubmit={handleSaveSettings}>
        <div className="dashboard-split">
          <div className="card" style={{ marginBottom: 0 }}>
            <h2 className="card-title" style={{ marginBottom: 14 }}>
              Agent Switches &amp; Approval Modes
            </h2>

            <div className="list-row">
              <div>
                <strong>Job Discovery</strong>
                <div className="muted" style={{ fontSize: 12 }}>
                  Periodically discover worldwide remote &amp; junior roles
                </div>
              </div>
              <input
                type="checkbox"
                checked={discoveryEnabled}
                onChange={(e) => setDiscoveryEnabled(e.target.checked)}
                aria-label="Job Discovery toggle"
              />
            </div>

            <div className="list-row">
              <div>
                <strong>Auto-Apply Agent</strong>
                <div className="muted" style={{ fontSize: 12 }}>
                  Only submits when mode is Auto + verified confirmation + no CAPTCHA
                </div>
              </div>
              <input
                type="checkbox"
                checked={autoApplyEnabled}
                onChange={(e) => setAutoApplyEnabled(e.target.checked)}
                aria-label="Auto-Apply toggle"
              />
            </div>

            <div className="list-row">
              <div>
                <strong>Email Assistant (Gmail Sync)</strong>
                <div className="muted" style={{ fontSize: 12 }}>
                  Classify recruiter emails, update tracker &amp; draft replies
                </div>
              </div>
              <input
                type="checkbox"
                checked={emailAssistantEnabled}
                onChange={(e) => setEmailAssistantEnabled(e.target.checked)}
                aria-label="Email Assistant toggle"
              />
            </div>

            <div className="list-row">
              <div>
                <strong>Email Auto-Send (Routine Only)</strong>
                <div className="muted" style={{ fontSize: 12 }}>
                  Never auto-sends interviews, offers, or salary discussions
                </div>
              </div>
              <input
                type="checkbox"
                checked={emailAutoSendEnabled}
                onChange={(e) => setEmailAutoSendEnabled(e.target.checked)}
                aria-label="Email Auto-Send toggle"
              />
            </div>

            <hr className="divider" />

            <div className="form-grid">
              <div className="field" style={{ marginBottom: 0 }}>
                <label>Application Approval Mode</label>
                <select
                  value={appMode}
                  onChange={(e) =>
                    setAppMode(e.target.value as "manual" | "approval" | "auto")
                  }
                >
                  <option value="manual">Manual (Prepare Drafts Only)</option>
                  <option value="approval">Approval (Ask Before Submitting)</option>
                  <option value="auto">Auto (Submit Under Pre-Approved Rules)</option>
                </select>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label>Email Approval Mode</label>
                <select
                  value={emailMode}
                  onChange={(e) =>
                    setEmailMode(
                      e.target.value as
                        | "draft_only"
                        | "approve_before_sending"
                        | "controlled_auto_send"
                    )
                  }
                >
                  <option value="draft_only">Draft Only</option>
                  <option value="approve_before_sending">Approve Before Sending</option>
                  <option value="controlled_auto_send">Controlled Auto-Send (Routine Only)</option>
                </select>
              </div>
            </div>
          </div>

          <div className="card" style={{ marginBottom: 0 }}>
            <h2 className="card-title" style={{ marginBottom: 14 }}>
              Targeting &amp; Safety Thresholds
            </h2>

            <div className="form-grid">
              <div className="field">
                <label>Min Job Match Score ({minMatchScore}%)</label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={minMatchScore}
                  onChange={(e) => setMinMatchScore(e.target.value)}
                />
              </div>
              <div className="field">
                <label>Daily Application Limit</label>
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={dailyLimit}
                  onChange={(e) => setDailyLimit(e.target.value)}
                />
              </div>
            </div>

            <div className="field">
              <label>Preferred Target Job Roles (comma-separated)</label>
              <textarea
                rows={3}
                value={preferredRolesText}
                onChange={(e) => setPreferredRolesText(e.target.value)}
              />
            </div>

            <div className="field">
              <label>Permitted Discovery Boards</label>
              <div className="row-actions">
                {["remotive", "arbeitnow", "jobicy", "sample"].map((src) => (
                  <label
                    key={src}
                    className={`pill ${discoverySources.includes(src) ? "pill-blue" : "pill-gray"}`}
                    style={{ cursor: "pointer" }}
                  >
                    <input
                      type="checkbox"
                      checked={discoverySources.includes(src)}
                      onChange={() => toggleSource(src)}
                      style={{ marginRight: 4 }}
                    />
                    {src}
                  </label>
                ))}
              </div>
            </div>

            <div className="row-actions" style={{ marginBottom: 14 }}>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                <input
                  type="checkbox"
                  checked={remoteOnly}
                  onChange={(e) => setRemoteOnly(e.target.checked)}
                />
                Remote-Only Filter
              </label>
              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                <input
                  type="checkbox"
                  checked={filterEntryLevels}
                  onChange={(e) => setFilterEntryLevels(e.target.checked)}
                />
                Prioritize Junior / Entry / Intern / Associate
              </label>
            </div>

            <button type="submit" className="btn btn-primary" disabled={busy}>
              <IconCheck size={15} /> Save Automation Rules
            </button>
          </div>
        </div>
      </form>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-header">
          <div>
            <h2 className="card-title">Background Scheduler Controls</h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              Runs periodic discovery, Gmail sync, follow-up scans, and saved-job health checks.
            </p>
          </div>
          <div className="row-actions">
            <button
              className="btn btn-success btn-sm"
              disabled={busy}
              onClick={() => void handleSchedulerAction("start")}
            >
              Start
            </button>
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => void handleSchedulerAction("pause")}
            >
              Pause
            </button>
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => void handleSchedulerAction("resume")}
            >
              Resume
            </button>
            <button
              className="btn btn-danger btn-sm"
              disabled={busy}
              onClick={() => void handleSchedulerAction("stop")}
            >
              Stop
            </button>
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => void handleRecheckSaved()}
            >
              Recheck Saved Jobs
            </button>
          </div>
        </div>
        {(scheduler?.jobs || []).length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>
            Scheduler is currently stopped. Click <strong>Start</strong> to register and run periodic jobs.
          </p>
        ) : (
          <div className="stats-grid" style={{ marginBottom: 0 }}>
            {(scheduler?.jobs || []).map((job) => (
              <div key={job.id} className="stat-card">
                <div style={{ fontWeight: 700, fontSize: 13.5 }}>{job.name}</div>
                <div className="stat-sub">
                  Next run:{" "}
                  {job.next_run_time
                    ? new Date(job.next_run_time).toLocaleString()
                    : "Paused"}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <IconShield size={17} /> Live Backend Activity Log
            </h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              Actual persisted audit events from backend agents (`activity_logs` — zero simulated activity).
            </p>
          </div>
          <div className="row-actions">
            <select
              className="input-inline"
              style={{ width: "auto", padding: "5px 10px", fontSize: 12.5 }}
              value={agentFilter}
              onChange={(e) => setAgentFilter(e.target.value)}
            >
              <option value="">All Agents</option>
              <option value="JobFinderAgent">JobFinderAgent</option>
              <option value="JobAnalyzerAgent">JobAnalyzerAgent</option>
              <option value="CVPortfolioAgent">CVPortfolioAgent</option>
              <option value="ApplicationAgent">ApplicationAgent</option>
              <option value="AutoApplyAgent">AutoApplyAgent</option>
              <option value="CommunicationAgent">CommunicationAgent</option>
              <option value="FollowUpAgent">FollowUpAgent</option>
              <option value="SchedulerAgent">SchedulerAgent</option>
              <option value="SafetyGate">SafetyGate</option>
            </select>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12.5 }}>
              <input
                type="checkbox"
                checked={autoPoll}
                onChange={(e) => setAutoPoll(e.target.checked)}
              />
              Auto-refresh (15s)
            </label>
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => void loadData()}
            >
              Refresh Log
            </button>
          </div>
        </div>

        {logs.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>
            No agent activity recorded for this filter yet.
          </p>
        ) : (
          logs.map((entry) => (
            <div key={entry.id} className="list-row" style={{ padding: "9px 0" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, minWidth: 0 }}>
                <span className="pill pill-blue" style={{ flexShrink: 0 }}>
                  {entry.agent_name}
                </span>
                <span
                  className={`pill ${
                    entry.status === "blocked" || entry.status === "error"
                      ? "pill-red"
                      : entry.status === "warning"
                      ? "pill-amber"
                      : "pill-green"
                  }`}
                  style={{ flexShrink: 0 }}
                >
                  {entry.status}
                </span>
                <span style={{ fontSize: 13 }}>{entry.summary}</span>
              </div>
              <span className="muted" style={{ fontSize: 11.5, flexShrink: 0 }}>
                {new Date(entry.created_at).toLocaleString()}
              </span>
            </div>
          ))
        )}
      </div>

      {rules.length > 0 && (
        <div className="muted" style={{ fontSize: 12 }}>
          Loaded {rules.length} active governance rule(s) from database. Sample/demo listings are permanently blocked from automatic submission.
        </div>
      )}
    </div>
  );
}
