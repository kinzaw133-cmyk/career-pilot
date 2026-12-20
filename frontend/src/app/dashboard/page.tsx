"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApplicationsPanel } from "@/components/ApplicationsPanel";
import { CvDocsPanel } from "@/components/CvDocsPanel";
import { InboxPanel } from "@/components/InboxPanel";
import { InterviewsPanel } from "@/components/InterviewsPanel";
import { JobsPanel } from "@/components/JobsPanel";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import type { CVDocument, DashboardSummary, GitHubRepo } from "@/lib/types";

type TabId = "overview" | "jobs" | "applications" | "cv_docs" | "inbox" | "interviews";

export default function DashboardPage() {
  const { user, profile, loading, logout } = useAuth();
  const router = useRouter();

  const [tab, setTab] = useState<TabId>("overview");
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [cvs, setCvs] = useState<CVDocument[]>([]);
  const [repos, setRepos] = useState<GitHubRepo[]>([]);
  const [aiStatus, setAiStatus] = useState<string>("Checking AI...");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [orchestrating, setOrchestrating] = useState(false);

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  const loadDashboard = useCallback(async () => {
    if (!user) return;
    try {
      const [sum, port, health] = await Promise.all([
        api.getDashboardSummary(),
        api.getPortfolio(),
        api.health(),
      ]);
      setSummary(sum);
      setCvs(port.cvs || []);
      setRepos(port.repositories || []);
      const integ = health.integrations || {};
      if (integ.ollama_reachable) {
        const activeModel = String(
          integ.ollama_resolved_model || integ.ollama_model || "qwen2.5:1.5b"
        );
        setAiStatus(`Local Ollama (${activeModel})`);
      } else if (!integ.ollama_local_only && integ.ollama_cloud_configured) {
        setAiStatus(`Ollama Cloud (${String(integ.ollama_cloud_model || "deepseek")})`);
      } else {
        setAiStatus("Heuristic Offline Mode");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed loading dashboard.");
    }
  }, [user]);

  useEffect(() => {
    if (user) {
      void loadDashboard();
    }
  }, [user, loadDashboard]);

  const runFullCycle = async () => {
    setOrchestrating(true);
    setError("");
    setNotice("");
    try {
      const res = await api.orchestrate({
        workflow: "full_cycle",
        query: profile?.profession || profile?.headline || "Software Developer",
        sources: ["sample"],
        min_score: 70,
        max_applications: 2,
      });
      await loadDashboard();
      setNotice(
        `LangGraph workflow (${res.workflow_run_id}) discovered ${res.discovered_job_ids.length} jobs and prepared ${res.prepared_application_ids.length} draft application(s) awaiting approval.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Orchestration failed.");
    } finally {
      setOrchestrating(false);
    }
  };

  if (loading || !user) {
    return <div className="main-area">Loading CareerPilot AI workspace...</div>;
  }

  const stats = summary?.stats;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row" style={{ padding: "4px 6px 14px", borderBottom: "1px solid var(--border)" }}>
          <div className="brand-badge">CP</div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 16, color: "var(--text)" }}>CareerPilot AI</div>
            <div style={{ fontSize: 11.5, color: "var(--muted)" }}>{user.email}</div>
          </div>
        </div>

        <button className={`nav-btn ${tab === "overview" ? "active" : ""}`} onClick={() => setTab("overview")}>
          <span>Overview</span>
        </button>
        <button className={`nav-btn ${tab === "jobs" ? "active" : ""}`} onClick={() => setTab("jobs")}>
          <span>Job Matches</span>
          {stats && <span className="pill pill-blue">{stats.total_jobs}</span>}
        </button>
        <button className={`nav-btn ${tab === "applications" ? "active" : ""}`} onClick={() => setTab("applications")}>
          <span>Applications &amp; PDFs</span>
          {stats && <span className="pill pill-amber">{stats.pending_application_approvals}</span>}
        </button>
        <button className={`nav-btn ${tab === "cv_docs" ? "active" : ""}`} onClick={() => setTab("cv_docs")}>
          <span>CV Library &amp; GitHub</span>
          <span className="pill pill-gray">{cvs.length}</span>
        </button>
        <button className={`nav-btn ${tab === "inbox" ? "active" : ""}`} onClick={() => setTab("inbox")}>
          <span>Email Intelligence</span>
          {stats && <span className="pill pill-red">{stats.unread_notifications_count}</span>}
        </button>
        <button className={`nav-btn ${tab === "interviews" ? "active" : ""}`} onClick={() => setTab("interviews")}>
          <span>Interviews &amp; Follow-Ups</span>
          {stats && <span className="pill pill-green">{stats.upcoming_interviews_count}</span>}
        </button>

        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid var(--border)", display: "flex", flexDirection: "column", gap: 6 }}>
          <Link href="/onboarding" className="nav-btn">
            Profile Wizard
          </Link>
          <Link href="/settings" className="nav-btn">
            Settings &amp; OAuth
          </Link>
          <button
            className="nav-btn"
            style={{ color: "var(--danger)" }}
            onClick={() => {
              logout();
              router.push("/login");
            }}
          >
            Sign Out
          </button>
        </div>
      </aside>

      <main className="main-area">
        <div className="topbar">
          <div>
            <h1 style={{ margin: 0, fontSize: 23 }}>
              Welcome, {profile?.full_name || user.full_name}
            </h1>
            <div className="muted">
              {profile?.profession || profile?.headline || "Complete your profile to personalize AI matches"} &bull;{" "}
              {profile?.location || "Remote"} &bull;{" "}
              <span className="pill pill-blue">{aiStatus}</span>
            </div>
          </div>
          <div className="row-actions">
            <button
              className="btn btn-primary"
              disabled={orchestrating}
              onClick={() => void runFullCycle()}
            >
              {orchestrating ? "Running AI Cycle..." : "Run AI Assistant Cycle"}
            </button>
            <Link href="/settings" className="btn btn-secondary">
              Settings &amp; OAuth
            </Link>
          </div>
        </div>

        {profile && !profile.onboarding_completed && (
          <div className="alert alert-info" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span>Finish your Career Setup &amp; CV Upload to boost personalized AI matching.</span>
            <Link href="/onboarding" className="btn btn-primary btn-sm">
              Complete Setup
            </Link>
          </div>
        )}

        {notice && <div className="alert alert-success">{notice}</div>}
        {error && <div className="alert alert-error">{error}</div>}

        {tab === "overview" && (
          <div>
            <div className="stats-grid">
              <div className="stat-card">
                <div className="stat-label">Matched Jobs</div>
                <div className="stat-value">{stats?.total_jobs ?? 0}</div>
                <div className="muted">{stats?.high_match_jobs ?? 0} strong (&ge;75%)</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Avg Match Score</div>
                <div className="stat-value">{stats?.avg_compatibility_score ?? 0}%</div>
                <div className="muted">{stats?.analyzed_jobs ?? 0} analyzed</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Pending Approval</div>
                <div className="stat-value">{stats?.pending_application_approvals ?? 0}</div>
                <div className="muted">{stats?.submitted_applications ?? 0} submitted</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Email Alerts</div>
                <div className="stat-value">{stats?.unread_notifications_count ?? 0}</div>
                <div className="muted">{stats?.urgent_notifications_count ?? 0} urgent</div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Interviews</div>
                <div className="stat-value">{stats?.upcoming_interviews_count ?? 0}</div>
                <div className="muted">{stats?.pending_followups_count ?? 0} follow-ups</div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h2 style={{ margin: 0, fontSize: 18 }}>Top Personalized Recommendations</h2>
                <button className="btn btn-secondary btn-sm" onClick={() => setTab("jobs")}>
                  Explore All Jobs
                </button>
              </div>
              {(summary?.matched_jobs || []).slice(0, 4).map(({ job, analysis }) => (
                <div
                  key={job.id}
                  style={{
                    padding: "10px 0",
                    borderBottom: "1px solid var(--border)",
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 12,
                  }}
                >
                  <div>
                    <strong>{job.title}</strong> <span className="muted">@ {job.company}</span>
                    <div className="muted">{job.location} ({job.remote_type})</div>
                  </div>
                  <span className="pill pill-green">
                    {analysis ? `${analysis.compatibility_score}%` : "New"}
                  </span>
                </div>
              ))}
              {(summary?.matched_jobs || []).length === 0 && (
                <p className="muted">
                  No recommendations yet. Click &ldquo;Run AI Assistant Cycle&rdquo; above to discover and score opportunities!
                </p>
              )}
            </div>

            <div className="card">
              <h2 style={{ marginTop: 0, fontSize: 18 }}>Recent Agent &amp; Safety Activity</h2>
              {(summary?.recent_activity || []).slice(0, 8).map((act) => (
                <div key={act.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--border)", fontSize: 13.5 }}>
                  <span className="pill pill-blue" style={{ marginRight: 8 }}>{act.agent_name}</span>
                  <span>{act.summary}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "jobs" && (
          <JobsPanel
            jobs={summary?.matched_jobs || []}
            profile={profile}
            onRefresh={loadDashboard}
            onNotice={setNotice}
            onError={setError}
          />
        )}

        {tab === "applications" && (
          <ApplicationsPanel
            applications={summary?.recent_applications || []}
            cvs={cvs}
            onRefresh={loadDashboard}
            onNotice={setNotice}
            onError={setError}
          />
        )}

        {tab === "cv_docs" && (
          <CvDocsPanel
            cvs={cvs}
            repos={repos}
            profile={profile}
            onRefresh={loadDashboard}
            onNotice={setNotice}
            onError={setError}
          />
        )}

        {tab === "inbox" && (
          <InboxPanel
            messages={summary?.recent_messages || []}
            notifications={summary?.notifications || []}
            onRefresh={loadDashboard}
            onNotice={setNotice}
            onError={setError}
          />
        )}

        {tab === "interviews" && (
          <InterviewsPanel
            interviews={summary?.upcoming_interviews || []}
            followups={summary?.pending_followups || []}
            onRefresh={loadDashboard}
            onNotice={setNotice}
            onError={setError}
          />
        )}
      </main>
    </div>
  );
}
