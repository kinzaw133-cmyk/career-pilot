"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AnalyticsPanel } from "@/components/AnalyticsPanel";
import { ApplicationsPanel } from "@/components/ApplicationsPanel";
import { AutomationCenterPanel } from "@/components/AutomationCenterPanel";
import { CvDocsPanel } from "@/components/CvDocsPanel";
import {
  IconArrowRight,
  IconBookmark,
  IconBriefcase,
  IconCalendar,
  IconCompass,
  IconFileText,
  IconHome,
  IconKanban,
  IconLogOut,
  IconMail,
  IconMenu,
  IconSettings,
  IconShield,
  IconSparkles,
  IconUser,
  IconWand,
  IconX,
} from "@/components/Icons";
import { InboxPanel } from "@/components/InboxPanel";
import { InterviewsPanel } from "@/components/InterviewsPanel";
import { JobsPanel } from "@/components/JobsPanel";
import { ResumeTailorStudio } from "@/components/ResumeTailorStudio";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import type { CVDocument, DashboardSummary, GitHubRepo } from "@/lib/types";

type TabId =
  | "overview"
  | "discover"
  | "matches"
  | "saved"
  | "applications"
  | "tracker"
  | "cv_docs"
  | "tailor"
  | "cover_letter"
  | "interviews"
  | "inbox"
  | "automation"
  | "analytics";

export default function DashboardPage() {
  const { user, profile, loading, logout } = useAuth();
  const router = useRouter();

  const [tab, setTab] = useState<TabId>("overview");
  const [tailorJobId, setTailorJobId] = useState<number | null>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [cvs, setCvs] = useState<CVDocument[]>([]);
  const [repos, setRepos] = useState<GitHubRepo[]>([]);
  const [aiOnline, setAiOnline] = useState(false);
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
        setAiOnline(true);
        setAiStatus(`Local AI Ready (${activeModel})`);
      } else if (!integ.ollama_local_only && integ.ollama_cloud_configured) {
        setAiOnline(true);
        setAiStatus(`Ollama Cloud (${String(integ.ollama_cloud_model || "deepseek")})`);
      } else {
        setAiOnline(false);
        setAiStatus("Offline Heuristic Mode");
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

  const selectTab = (next: TabId) => {
    setTab(next);
    setMobileNavOpen(false);
    setError("");
  };

  const openTailorForJob = (jobId: number) => {
    setTailorJobId(jobId);
    selectTab("tailor");
  };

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
        `AI Career Cycle (${res.workflow_run_id}) discovered ${res.discovered_job_ids.length} job(s) and prepared ${res.prepared_application_ids.length} draft application(s) awaiting your approval.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Orchestration failed.");
    } finally {
      setOrchestrating(false);
    }
  };

  const completion = useMemo(() => {
    const checks = [
      { label: "Name", done: Boolean(profile?.full_name?.trim()) },
      {
        label: "Role / Headline",
        done: Boolean(profile?.profession?.trim() || profile?.headline?.trim()),
      },
      { label: "Summary", done: Boolean(profile?.summary?.trim()) },
      { label: "Verified Skills", done: (profile?.skills?.length || 0) > 0 },
      { label: "Education", done: (profile?.education?.length || 0) > 0 },
      { label: "Projects", done: (profile?.projects?.length || 0) > 0 },
      { label: "Uploaded CV", done: cvs.length > 0 },
      {
        label: "GitHub / Portfolio",
        done: Boolean(profile?.github_username?.trim() || profile?.portfolio_url?.trim()),
      },
    ];
    const completedCount = checks.filter((c) => c.done).length;
    const pct = Math.round((completedCount / checks.length) * 100);
    const missing = checks.filter((c) => !c.done).map((c) => c.label);
    return { pct, completedCount, total: checks.length, missing };
  }, [profile, cvs.length]);

  const savedJobsCount = useMemo(
    () => (summary?.matched_jobs || []).filter((m) => m.job.status === "shortlisted").length,
    [summary]
  );

  const defaultCv = useMemo(() => cvs.find((c) => c.is_default) || cvs[0] || null, [cvs]);

  if (loading || !user) {
    return (
      <div className="main-area" style={{ paddingTop: 64 }}>
        <div className="card empty-state">
          <strong>Loading CareerPilot AI workspace...</strong>
          <p className="muted" style={{ margin: 0 }}>
            Connecting to your isolated career profile and agents.
          </p>
        </div>
      </div>
    );
  }

  const stats = summary?.stats;
  const totalAppsCount = stats?.total_applications ?? summary?.recent_applications?.length ?? 0;

  return (
    <div>
      <div className="mobile-bar">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div className="brand-badge" style={{ width: 32, height: 32, fontSize: 12 }}>
            CP
          </div>
          <span style={{ fontWeight: 700, fontSize: 15 }}>CareerPilot AI</span>
        </div>
        <button
          type="button"
          className="btn btn-secondary btn-sm btn-icon"
          aria-label="Open navigation menu"
          onClick={() => setMobileNavOpen(true)}
        >
          <IconMenu size={18} />
        </button>
      </div>

      <div
        className={`sidebar-backdrop ${mobileNavOpen ? "open" : ""}`}
        onClick={() => setMobileNavOpen(false)}
      />

      <div className="app-shell">
        <aside className={`sidebar ${mobileNavOpen ? "open" : ""}`}>
          <div className="sidebar-brand">
            <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
              <div className="brand-badge" style={{ width: 34, height: 34, fontSize: 13 }}>
                CP
              </div>
              <div style={{ minWidth: 0 }}>
                <div className="sidebar-brand-title">CareerPilot AI</div>
                <div className="sidebar-brand-sub">{user.email}</div>
              </div>
            </div>
            <button
              type="button"
              className="mobile-close-btn"
              aria-label="Close navigation menu"
              onClick={() => setMobileNavOpen(false)}
            >
              <IconX size={16} />
            </button>
          </div>

          <div className="sidebar-group-label">Overview</div>
          <button
            className={`nav-btn ${tab === "overview" ? "active" : ""}`}
            onClick={() => selectTab("overview")}
          >
            <span className="nav-btn-left">
              <IconHome size={16} />
              <span>Dashboard</span>
            </span>
          </button>

          <div className="sidebar-group-label">Job Search</div>
          <button
            className={`nav-btn ${tab === "discover" ? "active" : ""}`}
            onClick={() => selectTab("discover")}
          >
            <span className="nav-btn-left">
              <IconCompass size={16} />
              <span>Discover Jobs</span>
            </span>
            {stats && <span className="nav-badge">{stats.total_jobs}</span>}
          </button>
          <button
            className={`nav-btn ${tab === "matches" ? "active" : ""}`}
            onClick={() => selectTab("matches")}
          >
            <span className="nav-btn-left">
              <IconSparkles size={16} />
              <span>AI Job Matches</span>
            </span>
            {stats && (
              <span className="nav-badge nav-badge-emerald">{stats.high_match_jobs}</span>
            )}
          </button>
          <button
            className={`nav-btn ${tab === "saved" ? "active" : ""}`}
            onClick={() => selectTab("saved")}
          >
            <span className="nav-btn-left">
              <IconBookmark size={16} />
              <span>Saved Jobs</span>
            </span>
            <span className="nav-badge">{savedJobsCount}</span>
          </button>

          <div className="sidebar-group-label">Applications</div>
          <button
            className={`nav-btn ${tab === "applications" ? "active" : ""}`}
            onClick={() => selectTab("applications")}
          >
            <span className="nav-btn-left">
              <IconBriefcase size={16} />
              <span>My Applications</span>
            </span>
            <span className="nav-badge">{totalAppsCount}</span>
          </button>
          <button
            className={`nav-btn ${tab === "tracker" ? "active" : ""}`}
            onClick={() => selectTab("tracker")}
          >
            <span className="nav-btn-left">
              <IconKanban size={16} />
              <span>Application Tracker</span>
            </span>
            {stats && stats.pending_application_approvals > 0 && (
              <span className="nav-badge nav-badge-amber">
                {stats.pending_application_approvals}
              </span>
            )}
          </button>

          <div className="sidebar-group-label">AI Career Tools</div>
          <button
            className={`nav-btn ${tab === "cv_docs" ? "active" : ""}`}
            onClick={() => selectTab("cv_docs")}
          >
            <span className="nav-btn-left">
              <IconFileText size={16} />
              <span>Resume Builder</span>
            </span>
            <span className="nav-badge">{cvs.length}</span>
          </button>
          <button
            className={`nav-btn ${tab === "tailor" ? "active" : ""}`}
            onClick={() => selectTab("tailor")}
          >
            <span className="nav-btn-left">
              <IconWand size={16} />
              <span>Resume Tailoring</span>
            </span>
          </button>
          <button
            className={`nav-btn ${tab === "cover_letter" ? "active" : ""}`}
            onClick={() => selectTab("cover_letter")}
          >
            <span className="nav-btn-left">
              <IconFileText size={16} />
              <span>Cover Letter Gen</span>
            </span>
          </button>
          <button
            className={`nav-btn ${tab === "interviews" ? "active" : ""}`}
            onClick={() => selectTab("interviews")}
          >
            <span className="nav-btn-left">
              <IconCalendar size={16} />
              <span>Interview Prep</span>
            </span>
            {stats && stats.upcoming_interviews_count > 0 && (
              <span className="nav-badge nav-badge-emerald">
                {stats.upcoming_interviews_count}
              </span>
            )}
          </button>
          <button
            className={`nav-btn ${tab === "inbox" ? "active" : ""}`}
            onClick={() => selectTab("inbox")}
          >
            <span className="nav-btn-left">
              <IconMail size={16} />
              <span>AI Career Assistant</span>
            </span>
            {stats && stats.unread_notifications_count > 0 && (
              <span className="nav-badge nav-badge-rose">
                {stats.unread_notifications_count}
              </span>
            )}
          </button>
          <button
            className={`nav-btn ${tab === "automation" ? "active" : ""}`}
            onClick={() => selectTab("automation")}
          >
            <span className="nav-btn-left">
              <IconShield size={16} />
              <span>Automation Center</span>
            </span>
          </button>
          <button
            className={`nav-btn ${tab === "analytics" ? "active" : ""}`}
            onClick={() => selectTab("analytics")}
          >
            <span className="nav-btn-left">
              <IconKanban size={16} />
              <span>Analytics &amp; Privacy</span>
            </span>
          </button>

          <div className="sidebar-footer">
            <div className="sidebar-group-label" style={{ paddingTop: 4 }}>
              Account
            </div>
            <Link href="/onboarding" className="nav-btn">
              <span className="nav-btn-left">
                <IconUser size={16} />
                <span>My Profile</span>
              </span>
            </Link>
            <Link href="/settings" className="nav-btn">
              <span className="nav-btn-left">
                <IconSettings size={16} />
                <span>Settings</span>
              </span>
            </Link>
            <button
              className="nav-btn"
              style={{ color: "#fda4af" }}
              onClick={() => {
                logout();
                router.push("/login");
              }}
            >
              <span className="nav-btn-left">
                <IconLogOut size={16} />
                <span>Sign Out</span>
              </span>
            </button>
          </div>
        </aside>

        <main className="main-area">
          <div className="topbar">
            <div>
              <h1 className="topbar-title">
                Welcome back, {profile?.full_name || user.full_name}
              </h1>
              <div className="topbar-meta">
                <span>
                  {profile?.profession || profile?.headline || "Complete your profile to personalize matching"}
                </span>
                <span>&bull;</span>
                <span>{profile?.location || "Remote"}</span>
                <span className={`pill ${aiOnline ? "pill-green" : "pill-amber"}`}>
                  <span
                    className={`status-dot ${aiOnline ? "status-dot-green" : "status-dot-amber"}`}
                  />
                  {aiStatus}
                </span>
              </div>
            </div>
            <div className="row-actions">
              <ThemeToggle />
              <button
                className="btn btn-primary"
                disabled={orchestrating}
                onClick={() => void runFullCycle()}
              >
                <IconSparkles size={15} />
                {orchestrating ? "Running AI Cycle..." : "Run AI Assistant Cycle"}
              </button>
              <Link href="/settings" className="btn btn-secondary">
                <IconSettings size={15} /> Settings
              </Link>
            </div>
          </div>

          {notice && <div className="alert alert-success">{notice}</div>}
          {error && <div className="alert alert-error">{error}</div>}

          {tab === "overview" && (
            <div>
              <div className="hero-banner">
                <div>
                  <h2>Career Profile Readiness: {completion.pct}%</h2>
                  <p>
                    {completion.missing.length === 0
                      ? "Your reusable CareerPilot profile is complete. Every job match, tailored ATS PDF, and recruiter reply uses your verified facts."
                      : `Complete ${completion.missing.join(", ")} to sharpen match scores and grounded document tailoring.`}
                  </p>
                  <div className="progress-track">
                    <div className="progress-fill" style={{ width: `${completion.pct}%` }} />
                  </div>
                  <div style={{ fontSize: 12, color: "#cbd5e1" }}>
                    {completion.completedCount} of {completion.total} profile checkpoints verified
                  </div>
                </div>
                <div className="row-actions" style={{ justifyContent: "flex-end" }}>
                  <Link href="/onboarding" className="btn btn-secondary btn-sm">
                    Edit Profile Wizard
                  </Link>
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() => selectTab("tailor")}
                  >
                    Tailor Resume <IconArrowRight size={14} />
                  </button>
                </div>
              </div>

              <div className="stats-grid">
                <div className="stat-card stat-card-accent">
                  <div className="stat-label">Matched Jobs</div>
                  <div className="stat-value">{stats?.total_jobs ?? 0}</div>
                  <div className="stat-sub">{stats?.high_match_jobs ?? 0} strong (&ge;75%)</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Avg AI Match</div>
                  <div className="stat-value">{stats?.avg_compatibility_score ?? 0}%</div>
                  <div className="stat-sub">{stats?.analyzed_jobs ?? 0} jobs analyzed</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Applications</div>
                  <div className="stat-value">{totalAppsCount}</div>
                  <div className="stat-sub">
                    {stats?.pending_application_approvals ?? 0} pending &bull;{" "}
                    {stats?.submitted_applications ?? 0} submitted
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Saved Jobs</div>
                  <div className="stat-value">{savedJobsCount}</div>
                  <div className="stat-sub">Shortlisted opportunities</div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Interviews &amp; Alerts</div>
                  <div className="stat-value">{stats?.upcoming_interviews_count ?? 0}</div>
                  <div className="stat-sub">
                    {stats?.pending_followups_count ?? 0} follow-ups &bull;{" "}
                    {stats?.unread_notifications_count ?? 0} unread alerts
                  </div>
                </div>
              </div>

              <div className="card">
                <div className="card-header" style={{ marginBottom: 12 }}>
                  <h2 className="card-title">Quick-Access Actions</h2>
                </div>
                <div className="quick-grid">
                  <button className="quick-tile" onClick={() => selectTab("discover")}>
                    <span className="quick-tile-icon">
                      <IconCompass size={16} />
                    </span>
                    <span>Discover Jobs</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("tailor")}>
                    <span className="quick-tile-icon">
                      <IconWand size={16} />
                    </span>
                    <span>Tailor Resume</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("cover_letter")}>
                    <span className="quick-tile-icon">
                      <IconFileText size={16} />
                    </span>
                    <span>Cover Letter</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("cv_docs")}>
                    <span className="quick-tile-icon">
                      <IconBriefcase size={16} />
                    </span>
                    <span>Resume Builder</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("interviews")}>
                    <span className="quick-tile-icon">
                      <IconCalendar size={16} />
                    </span>
                    <span>Interview Prep</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("inbox")}>
                    <span className="quick-tile-icon">
                      <IconMail size={16} />
                    </span>
                    <span>Email Assistant</span>
                  </button>
                  <button className="quick-tile" onClick={() => selectTab("automation")}>
                    <span className="quick-tile-icon">
                      <IconShield size={16} />
                    </span>
                    <span>Automation Center</span>
                  </button>
                </div>
              </div>

              <div className="dashboard-split">
                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="card-header">
                    <h2 className="card-title">Recommended AI Matches</h2>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => selectTab("matches")}
                    >
                      View All <IconArrowRight size={13} />
                    </button>
                  </div>
                  {(summary?.matched_jobs || []).slice(0, 5).map(({ job, analysis }) => (
                    <div key={job.id} className="list-row">
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 600, fontSize: 14 }}>
                          {job.title}
                        </div>
                        <div className="muted" style={{ fontSize: 12.5 }}>
                          {job.company} &bull; {job.location} ({job.remote_type})
                        </div>
                      </div>
                      <div className="row-actions" style={{ flexShrink: 0 }}>
                        <span
                          className={`pill ${
                            !analysis
                              ? "pill-gray"
                              : analysis.compatibility_score >= 75
                              ? "pill-green"
                              : "pill-amber"
                          }`}
                        >
                          {analysis ? `${analysis.compatibility_score}%` : "New"}
                        </span>
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => openTailorForJob(job.id)}
                        >
                          Tailor
                        </button>
                      </div>
                    </div>
                  ))}
                  {(summary?.matched_jobs || []).length === 0 && (
                    <div className="empty-state" style={{ padding: "20px 10px" }}>
                      <strong>No job matches yet</strong>
                      <p className="muted" style={{ margin: 0 }}>
                        Click &ldquo;Run AI Assistant Cycle&rdquo; or visit Discover Jobs to score real opportunities.
                      </p>
                    </div>
                  )}
                </div>

                <div className="card" style={{ marginBottom: 0 }}>
                  <div className="card-header">
                    <h2 className="card-title">Resume &amp; Application Status</h2>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => selectTab("cv_docs")}
                    >
                      Manage
                    </button>
                  </div>
                  <div className="list-row">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>Default Base CV</div>
                      <div className="muted" style={{ fontSize: 12.5 }}>
                        {defaultCv
                          ? `${defaultCv.title} (v${defaultCv.version_number})`
                          : "No CV uploaded yet"}
                      </div>
                    </div>
                    <span className={`pill ${defaultCv ? "pill-green" : "pill-amber"}`}>
                      {cvs.length} saved
                    </span>
                  </div>
                  <div className="list-row">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>GitHub Repositories</div>
                      <div className="muted" style={{ fontSize: 12.5 }}>
                        {profile?.github_username
                          ? `github.com/${profile.github_username}`
                          : "No GitHub handle configured"}
                      </div>
                    </div>
                    <span className="pill pill-blue">{repos.length} synced</span>
                  </div>
                  <div className="list-row">
                    <div>
                      <div style={{ fontWeight: 600, fontSize: 13.5 }}>Recent Applications</div>
                      <div className="muted" style={{ fontSize: 12.5 }}>
                        {(summary?.recent_applications || []).slice(0, 1).map((a) =>
                          `${a.job?.title || `App #${a.id}`} (${a.status.replace(/_/g, " ")})`
                        )[0] || "No tailored applications saved yet"}
                      </div>
                    </div>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => selectTab("tracker")}
                    >
                      Tracker
                    </button>
                  </div>
                </div>
              </div>

              <div className="card" style={{ marginTop: 16 }}>
                <div className="card-header">
                  <h2 className="card-title">Recent AI Career Assistant Activity</h2>
                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() => selectTab("inbox")}
                  >
                    Open Inbox
                  </button>
                </div>
                {(summary?.recent_activity || []).length === 0 ? (
                  <p className="muted" style={{ margin: 0 }}>
                    No recent agent logs recorded yet.
                  </p>
                ) : (
                  (summary?.recent_activity || []).slice(0, 8).map((act) => (
                    <div key={act.id} className="list-row" style={{ padding: "10px 0" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                        <span className="pill pill-blue" style={{ flexShrink: 0 }}>
                          {act.agent_name}
                        </span>
                        <span style={{ fontSize: 13.2 }}>{act.summary}</span>
                      </div>
                      <span className="muted" style={{ fontSize: 11.5, flexShrink: 0 }}>
                        {new Date(act.created_at).toLocaleDateString()}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {(tab === "discover" || tab === "matches" || tab === "saved") && (
            <JobsPanel
              key={tab}
              mode={tab}
              jobs={summary?.matched_jobs || []}
              profile={profile}
              onRefresh={loadDashboard}
              onNotice={setNotice}
              onError={setError}
              onOpenTailor={openTailorForJob}
            />
          )}

          {(tab === "applications" || tab === "tracker") && (
            <ApplicationsPanel
              mode={tab === "tracker" ? "tracker" : "list"}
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

          {(tab === "tailor" || tab === "cover_letter") && (
            <ResumeTailorStudio
              key={tab}
              mode={tab}
              jobs={summary?.matched_jobs || []}
              cvs={cvs}
              profile={profile}
              initialJobId={tab === "tailor" ? tailorJobId : null}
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
              matchedJobs={summary?.matched_jobs || []}
              onRefresh={loadDashboard}
              onNotice={setNotice}
              onError={setError}
            />
          )}

          {tab === "automation" && (
            <AutomationCenterPanel
              onRefreshDashboard={loadDashboard}
              onNotice={setNotice}
              onError={setError}
            />
          )}

          {tab === "analytics" && (
            <AnalyticsPanel
              onRefreshDashboard={loadDashboard}
              onNotice={setNotice}
              onError={setError}
            />
          )}
        </main>
      </div>
    </div>
  );
}
