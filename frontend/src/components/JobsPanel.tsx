"use client";

import React, { useMemo, useState } from "react";
import {
  IconBookmark,
  IconCheck,
  IconExternal,
  IconSearch,
  IconSparkles,
  IconWand,
} from "@/components/Icons";
import { api } from "@/lib/api";
import type { JobWithDetails, ProfileData } from "@/lib/types";

interface JobsPanelProps {
  mode?: "discover" | "matches" | "saved";
  jobs: JobWithDetails[];
  profile: ProfileData | null;
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
  onOpenTailor?: (jobId: number) => void;
}

export function JobsPanel({
  mode = "discover",
  jobs,
  profile,
  onRefresh,
  onNotice,
  onError,
  onOpenTailor,
}: JobsPanelProps) {
  const [query, setQuery] = useState(
    profile?.profession || profile?.headline || "Full-Stack Developer"
  );
  const [searchText, setSearchText] = useState("");
  const [professionFilter, setProfessionFilter] = useState("");
  const [locationFilter, setLocationFilter] = useState("");
  const [remoteFilter, setRemoteFilter] = useState("");
  const [expFilter, setExpFilter] = useState("");
  const [jobTypeFilter, setJobTypeFilter] = useState("");
  const [minScore, setMinScore] = useState(mode === "matches" ? "60" : "0");
  const [salaryOnly, setSalaryOnly] = useState(false);
  const [filteredJobs, setFilteredJobs] = useState<JobWithDetails[] | null>(null);
  const [expandedDescId, setExpandedDescId] = useState<number | null>(null);
  const [eligibilityMap, setEligibilityMap] = useState<
    Record<number, { status: string; summary: string; salary_note: string; checks: { passes: string[]; cautions: string[]; blockers: string[] } }>
  >({});
  const [researchMap, setResearchMap] = useState<
    Record<number, { company: string; official_website: string; industry: string; overview: string; verified_source: string; reputation_summary: string }>
  >({});
  const [busy, setBusy] = useState(false);

  const [showAddForm, setShowAddForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCompany, setNewCompany] = useState("");
  const [newLocation, setNewLocation] = useState("Remote");
  const [newRemoteType, setNewRemoteType] = useState("remote");
  const [newSkills, setNewSkills] = useState("");
  const [newDesc, setNewDesc] = useState("");

  const baseList = filteredJobs ?? jobs;

  const displayJobs = useMemo(() => {
    let list = [...baseList];
    if (mode === "saved") {
      list = list.filter((item) => item.job.status === "shortlisted");
    } else if (mode === "matches") {
      list = list
        .filter((item) => item.analysis !== null)
        .sort(
          (a, b) =>
            (b.analysis?.compatibility_score ?? 0) -
            (a.analysis?.compatibility_score ?? 0)
        );
    }

    if (expFilter) {
      list = list.filter(
        (item) => (item.job.experience_level || "").toLowerCase() === expFilter
      );
    }
    if (jobTypeFilter) {
      list = list.filter((item) =>
        (item.job.employment_type || "").toLowerCase().includes(jobTypeFilter)
      );
    }
    if (salaryOnly) {
      list = list.filter((item) => Boolean(item.job.salary_range?.trim()));
    }
    if (Number(minScore) > 0 && filteredJobs === null) {
      list = list.filter(
        (item) => (item.analysis?.compatibility_score ?? 0) >= Number(minScore)
      );
    }
    return list;
  }, [baseList, mode, expFilter, jobTypeFilter, salaryOnly, minScore, filteredJobs]);

  const handleDiscover = async (sources: string[]) => {
    setBusy(true);
    try {
      const res = await api.discoverJobs({
        sources,
        query,
        remote_only: (profile?.work_preference || "remote") === "remote",
        limit_per_source: 10,
        auto_analyze: true,
      });
      setFilteredJobs(null);
      await onRefresh();
      onNotice(
        `Discovered ${res.discovered_new} new job(s) (${res.analyzed_count} analyzed against your verified profile).`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Job discovery failed.");
    } finally {
      setBusy(false);
    }
  };

  const applyFilters = async () => {
    setBusy(true);
    try {
      const res = await api.listJobs({
        search: searchText || undefined,
        profession: professionFilter || undefined,
        location: locationFilter || undefined,
        remote_type: remoteFilter || undefined,
        min_score: Number(minScore) > 0 ? Number(minScore) : undefined,
      });
      setFilteredJobs(res);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Filtering failed.");
    } finally {
      setBusy(false);
    }
  };

  const resetFilters = () => {
    setSearchText("");
    setProfessionFilter("");
    setLocationFilter("");
    setRemoteFilter("");
    setExpFilter("");
    setJobTypeFilter("");
    setSalaryOnly(false);
    setMinScore(mode === "matches" ? "60" : "0");
    setFilteredJobs(null);
  };

  const toggleSaveJob = async (item: JobWithDetails) => {
    setBusy(true);
    try {
      const isSaved = item.job.status === "shortlisted";
      const nextStatus = isSaved ? "discovered" : "shortlisted";
      await api.updateJobStatus(item.job.id, nextStatus);
      await onRefresh();
      onNotice(
        isSaved
          ? `Removed "${item.job.title}" from Saved Jobs.`
          : `Saved "${item.job.title}" to your shortlist.`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not update saved job status.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddJob = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const created = await api.createJob({
        title: newTitle,
        company: newCompany,
        location: newLocation,
        remote_type: newRemoteType,
        skills_required: newSkills
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        description: newDesc,
      });
      await api.analyzeJob(created.job.id);
      setShowAddForm(false);
      setNewTitle("");
      setNewCompany("");
      setNewSkills("");
      setNewDesc("");
      setFilteredJobs(null);
      await onRefresh();
      onNotice(`Added & analyzed "${created.job.title}" at ${created.job.company}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed adding job.");
    } finally {
      setBusy(false);
    }
  };

  const heading =
    mode === "saved"
      ? "Saved Jobs"
      : mode === "matches"
      ? "AI Job Matches"
      : "Discover Jobs";
  const subtitle =
    mode === "saved"
      ? "Shortlisted roles ready for resume tailoring and approval-gated submission"
      : mode === "matches"
      ? "Ranked opportunities scored strictly against your verified skills, projects, and preferences"
      : "Search permitted job feeds or paste any job description to analyze compatibility";

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">{heading}</h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              {subtitle}
            </p>
          </div>
          {mode !== "saved" && (
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => setShowAddForm(!showAddForm)}
            >
              {showAddForm ? "Close Form" : "+ Paste Job Description"}
            </button>
          )}
        </div>

        {mode === "discover" && (
          <div className="row-actions">
            <div style={{ flex: "1 1 260px", position: "relative" }}>
              <input
                className="input-inline"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Role query (e.g., Junior Full-Stack Developer, Python)"
              />
            </div>
            <button
              className="btn btn-primary"
              disabled={busy}
              onClick={() => void handleDiscover(["sample"])}
            >
              <IconSparkles size={15} />
              Discover Sample Feed
            </button>
            <button
              className="btn btn-secondary"
              disabled={busy}
              onClick={() => void handleDiscover(["remotive", "arbeitnow", "jobicy"])}
            >
              <IconSearch size={15} />
              Live Remote Boards
            </button>
          </div>
        )}

        {showAddForm && (
          <form onSubmit={handleAddJob} style={{ marginTop: 16, paddingTop: 16, borderTop: "1px solid var(--border)" }}>
            <div className="form-grid">
              <div className="field">
                <label>Job Title *</label>
                <input required value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
              </div>
              <div className="field">
                <label>Company *</label>
                <input required value={newCompany} onChange={(e) => setNewCompany(e.target.value)} />
              </div>
              <div className="field">
                <label>Location</label>
                <input value={newLocation} onChange={(e) => setNewLocation(e.target.value)} />
              </div>
              <div className="field">
                <label>Work Mode</label>
                <select value={newRemoteType} onChange={(e) => setNewRemoteType(e.target.value)}>
                  <option value="remote">Remote</option>
                  <option value="hybrid">Hybrid</option>
                  <option value="onsite">Onsite</option>
                </select>
              </div>
            </div>
            <div className="field">
              <label>Required Skills (Optional — auto-extracted from JD if blank)</label>
              <input value={newSkills} onChange={(e) => setNewSkills(e.target.value)} />
            </div>
            <div className="field">
              <label>Full Job Description *</label>
              <textarea required rows={4} value={newDesc} onChange={(e) => setNewDesc(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              Save &amp; Run Match Analysis
            </button>
          </form>
        )}
      </div>

      <div className="card">
        <div className="filter-grid">
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Keyword / Company</label>
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="React, FastAPI, NovaStack..."
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Role / Profession</label>
            <input
              value={professionFilter}
              onChange={(e) => setProfessionFilter(e.target.value)}
              placeholder="Python, Full-Stack..."
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Location</label>
            <input
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              placeholder="Remote, Europe..."
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Work Mode</label>
            <select value={remoteFilter} onChange={(e) => setRemoteFilter(e.target.value)}>
              <option value="">All Modes</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">Onsite</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Experience</label>
            <select value={expFilter} onChange={(e) => setExpFilter(e.target.value)}>
              <option value="">All Levels</option>
              <option value="entry">Entry</option>
              <option value="junior">Junior</option>
              <option value="mid">Mid</option>
              <option value="senior">Senior</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Job Type</label>
            <select value={jobTypeFilter} onChange={(e) => setJobTypeFilter(e.target.value)}>
              <option value="">All Types</option>
              <option value="full">Full-Time</option>
              <option value="part">Part-Time</option>
              <option value="contract">Contract</option>
              <option value="intern">Internship</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Min AI Match</label>
            <select value={minScore} onChange={(e) => setMinScore(e.target.value)}>
              <option value="0">Any Score</option>
              <option value="50">50%+</option>
              <option value="60">60%+</option>
              <option value="75">75%+ (Strong)</option>
              <option value="85">85%+ (Top Match)</option>
            </select>
          </div>
        </div>
        <div className="row-actions" style={{ marginTop: 14, justifyContent: "space-between" }}>
          <div className="row-actions">
            <button className="btn btn-primary btn-sm" onClick={() => void applyFilters()} disabled={busy}>
              Apply Filters
            </button>
            <button className="btn btn-secondary btn-sm" onClick={resetFilters}>
              Reset
            </button>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5, color: "var(--muted)", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={salaryOnly}
                onChange={(e) => setSalaryOnly(e.target.checked)}
              />
              Salary listed only
            </label>
          </div>
          <span className="muted" style={{ fontSize: 12.5 }}>
            Showing <strong>{displayJobs.length}</strong> role(s)
          </span>
        </div>
      </div>

      {displayJobs.length === 0 ? (
        <div className="card empty-state">
          <strong>
            {mode === "saved"
              ? "No saved jobs yet"
              : "No matching jobs found"}
          </strong>
          <p className="muted" style={{ margin: 0 }}>
            {mode === "saved"
              ? "Bookmark any job from Discover Jobs or AI Job Matches to review and tailor later."
              : "Discover jobs from sample/remote boards, paste a job description, or adjust filters."}
          </p>
        </div>
      ) : (
        displayJobs.map((item) => {
          const { job, analysis, application } = item;
          const score = analysis?.compatibility_score ?? null;
          const scoreClass =
            score === null
              ? "pill-gray"
              : score >= 75
              ? "pill-green"
              : score >= 55
              ? "pill-amber"
              : "pill-red";
          const isSaved = job.status === "shortlisted";
          const breakdown = analysis?.score_breakdown;
          const suggestions = analysis?.improvement_suggestions || [];
          const expanded = expandedDescId === job.id;

          return (
            <div key={job.id} className="card card-interactive">
              <div className="card-header">
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
                    <h3 style={{ fontSize: 17, fontWeight: 700 }}>{job.title}</h3>
                    <span className="muted" style={{ fontWeight: 600 }}>@ {job.company}</span>
                  </div>
                  <div className="topbar-meta" style={{ marginTop: 6 }}>
                    <span className="pill pill-gray">{job.location || "Remote"}</span>
                    <span className="pill pill-gray">{job.remote_type}</span>
                    {job.experience_level && (
                      <span className="pill pill-gray">{job.experience_level}</span>
                    )}
                    {job.employment_type && (
                      <span className="pill pill-gray">{job.employment_type}</span>
                    )}
                    {job.salary_range && (
                      <span className="pill pill-green">{job.salary_range}</span>
                    )}
                    <span className="muted" style={{ fontSize: 12 }}>Source: {job.source}</span>
                  </div>
                </div>

                <div className="row-actions">
                  <span className={`pill ${scoreClass}`}>
                    {score !== null ? `${score}% AI Match` : "Unscored"}
                  </span>
                  {application && (
                    <span className="pill pill-blue">{application.status.replace(/_/g, " ")}</span>
                  )}
                </div>
              </div>

              {analysis && (
                <div style={{ marginBottom: 12 }}>
                  <p style={{ margin: "0 0 8px", fontSize: 13.5, color: "var(--text-secondary)" }}>
                    {analysis.reasoning}
                  </p>
                  {breakdown && (
                    <div className="muted" style={{ marginBottom: 8, fontSize: 12.5 }}>
                      <strong>Score Breakdown:</strong> Skills {breakdown.skill_match_pct ?? 0}% (+
                      {breakdown.skill_points ?? 0} pts) &bull; Level ({breakdown.level_adjustment ?? 0} pts) &bull; Work Mode ({breakdown.work_mode_adjustment ?? 0} pts)
                    </div>
                  )}
                  <div className="skill-tags">
                    {analysis.matching_skills.slice(0, 10).map((s) => (
                      <span key={s} className="pill pill-green">
                        <IconCheck size={11} /> {s}
                      </span>
                    ))}
                    {analysis.missing_skills.slice(0, 6).map((s) => (
                      <span key={s} className="pill pill-red">
                        Gap: {s}
                      </span>
                    ))}
                    {analysis.relevant_projects.slice(0, 4).map((p) => (
                      <span key={p} className="pill pill-blue">
                        Project: {p}
                      </span>
                    ))}
                  </div>
                  {suggestions.length > 0 && (
                    <div
                      style={{
                        marginTop: 10,
                        background: "var(--surface-alt)",
                        border: "1px solid var(--border)",
                        padding: "9px 12px",
                        borderRadius: 9,
                        fontSize: 12.5,
                      }}
                    >
                      <strong>Truthful Resume Tips:</strong> {suggestions.slice(0, 2).join(" • ")}
                    </div>
                  )}
                </div>
              )}

              {job.description && (
                <div style={{ marginBottom: 12 }}>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ paddingLeft: 0 }}
                    onClick={() => setExpandedDescId(expanded ? null : job.id)}
                  >
                    {expanded ? "Hide Description" : "Preview Job Description"}
                  </button>
                  {expanded && (
                    <p
                      style={{
                        margin: "6px 0 0",
                        padding: 12,
                        borderRadius: 9,
                        background: "var(--surface-alt)",
                        border: "1px solid var(--border)",
                        fontSize: 13,
                        whiteSpace: "pre-wrap",
                        maxHeight: 220,
                        overflowY: "auto",
                        color: "var(--text-secondary)",
                      }}
                    >
                      {job.description}
                    </p>
                  )}
                </div>
              )}

              <div className="row-actions">
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() => onOpenTailor?.(job.id)}
                >
                  <IconWand size={14} />
                  {application ? "Edit Tailored Resume" : "Tailor Resume & Apply"}
                </button>
                <button
                  className={`btn btn-sm ${isSaved ? "btn-success" : "btn-secondary"}`}
                  disabled={busy}
                  onClick={() => void toggleSaveJob(item)}
                >
                  <IconBookmark size={14} />
                  {isSaved ? "Saved" : "Save Job"}
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const el = await api.getJobEligibility(job.id);
                      setEligibilityMap((prev) => ({ ...prev, [job.id]: el }));
                    } catch (err) {
                      onError(err instanceof Error ? err.message : "Eligibility check failed.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Check Eligibility
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const info = await api.researchCompany(job.id);
                      setResearchMap((prev) => ({ ...prev, [job.id]: info }));
                    } catch (err) {
                      onError(err instanceof Error ? err.message : "Company research failed.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Research Company
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      await api.analyzeJob(job.id);
                      await onRefresh();
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Re-Analyze
                </button>
                {job.source_url && (
                  <a
                    href={job.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-secondary btn-sm"
                  >
                    View Posting <IconExternal size={13} />
                  </a>
                )}
              </div>

              {eligibilityMap[job.id] && (
                <div
                  className={`alert ${
                    eligibilityMap[job.id].status === "Eligible"
                      ? "alert-success"
                      : eligibilityMap[job.id].status === "Not Eligible"
                      ? "alert-error"
                      : "alert-warning"
                  }`}
                  style={{ marginTop: 12, marginBottom: 0, fontSize: 12.8 }}
                >
                  <strong>Eligibility: {eligibilityMap[job.id].status}</strong> —{" "}
                  {eligibilityMap[job.id].summary} ({eligibilityMap[job.id].salary_note})
                </div>
              )}

              {researchMap[job.id] && (
                <div
                  className="alert alert-info"
                  style={{ marginTop: 10, marginBottom: 0, fontSize: 12.8 }}
                >
                  <strong>{researchMap[job.id].company}</strong> &bull; Industry:{" "}
                  {researchMap[job.id].industry} &bull; Website:{" "}
                  {researchMap[job.id].official_website}
                  <div style={{ marginTop: 4 }}>{researchMap[job.id].overview}</div>
                  <div className="muted" style={{ fontSize: 11.5, marginTop: 3 }}>
                    Source: {researchMap[job.id].verified_source} &bull;{" "}
                    {researchMap[job.id].reputation_summary}
                  </div>
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
