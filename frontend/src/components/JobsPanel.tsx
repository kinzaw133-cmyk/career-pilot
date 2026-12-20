"use client";

import React, { useState } from "react";
import { api, downloadProtectedFile } from "@/lib/api";
import type { CustomCVPreview, JobWithDetails, ProfileData } from "@/lib/types";

interface JobsPanelProps {
  jobs: JobWithDetails[];
  profile: ProfileData | null;
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function JobsPanel({
  jobs,
  profile,
  onRefresh,
  onNotice,
  onError,
}: JobsPanelProps) {
  const [query, setQuery] = useState(
    profile?.profession || profile?.headline || "Full-Stack Developer"
  );
  const [searchText, setSearchText] = useState("");
  const [professionFilter, setProfessionFilter] = useState("");
  const [locationFilter, setLocationFilter] = useState("");
  const [remoteFilter, setRemoteFilter] = useState("");
  const [minScore, setMinScore] = useState("0");
  const [filteredJobs, setFilteredJobs] = useState<JobWithDetails[] | null>(null);
  const [busy, setBusy] = useState(false);

  // Live Job-Specific CV Preview state
  const [preview, setPreview] = useState<CustomCVPreview | null>(null);
  const [editCvMd, setEditCvMd] = useState("");
  const [editCover, setEditCover] = useState("");

  const [showAddForm, setShowAddForm] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newCompany, setNewCompany] = useState("");
  const [newLocation, setNewLocation] = useState("Remote");
  const [newRemoteType, setNewRemoteType] = useState("remote");
  const [newSkills, setNewSkills] = useState("");
  const [newDesc, setNewDesc] = useState("");

  const displayJobs = filteredJobs ?? jobs;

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
        `Discovered ${res.discovered_new} new job(s) (${res.analyzed_count} analyzed against your saved profile).`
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

  const handleOpenPreview = async (jobId: number) => {
    setBusy(true);
    try {
      const prev = await api.previewCustomCV(jobId);
      setPreview(prev);
      setEditCvMd(prev.customized_cv_markdown);
      setEditCover(prev.cover_letter);
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not generate CV preview.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveAndApprovePreview = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      let appId = preview.existing_application_id;
      if (!appId) {
        const created = await api.prepareApplication(preview.job_id, {
          preferredCvId: preview.selected_cv_id ?? undefined,
          roleCategory: preview.job_category,
          customizedCvMarkdown: editCvMd,
          coverLetter: editCover,
          applicationAnswers: preview.application_answers,
        });
        appId = created.id;
      }
      const approved = await api.approveApplication(appId, {
        customized_cv_markdown: editCvMd,
        cover_letter: editCover,
      });
      setPreview({ ...preview, existing_application_id: approved.id });
      await onRefresh();
      onNotice(
        `Saved & approved tailored CV #${approved.id} for ${preview.job_title}. You can now download the ATS PDF!`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not save tailored CV.");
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

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>Personalized Job Discovery &amp; Tailoring</h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              AI compares each job description against your reusable profile and prioritizes verified projects cleanly
            </p>
          </div>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => setShowAddForm(!showAddForm)}
          >
            {showAddForm ? "Close Form" : "+ Paste Job Description"}
          </button>
        </div>

        <div className="row-actions">
          <input
            style={{ flex: "1 1 260px", padding: "9px 12px", borderRadius: 8, border: "1px solid var(--border)" }}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Role query (e.g. Junior Python Developer)"
          />
          <button
            className="btn btn-primary"
            disabled={busy}
            onClick={() => void handleDiscover(["sample"])}
          >
            Discover Sample Feed
          </button>
          <button
            className="btn btn-secondary"
            disabled={busy}
            onClick={() => void handleDiscover(["remotive", "arbeitnow"])}
          >
            Discover Live Remote Boards
          </button>
        </div>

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

      {preview && (
        <div className="card" style={{ borderColor: "var(--primary)", borderWidth: 2 }}>
          <div className="card-header">
            <div>
              <h2 style={{ margin: 0, fontSize: 18 }}>
                Tailored CV Preview — {preview.job_title} @ {preview.company}
              </h2>
              <div className="muted" style={{ marginTop: 2 }}>
                Base CV: {preview.selected_cv_title || "Saved Profile"} &bull;{" "}
                {preview.grounding?.grounded ? (
                  <span className="pill pill-green">Grounding Verified (Zero Fabrication)</span>
                ) : (
                  <span className="pill pill-amber">
                    Review Warnings: {(preview.grounding?.warnings || []).join("; ")}
                  </span>
                )}
              </div>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={() => setPreview(null)}>
              Close Preview
            </button>
          </div>

          <div style={{ marginBottom: 12 }}>
            <strong style={{ fontSize: 13 }}>Project Priority Order (All Verified Projects Kept):</strong>
            <div className="skill-tags" style={{ marginTop: 6 }}>
              {preview.prioritized_projects.map((p, idx) => (
                <span key={p.name} className={`pill ${idx < 3 && p.is_priority ? "pill-green" : "pill-gray"}`}>
                  #{idx + 1} {p.name}
                  {p.matched_stack && p.matched_stack.length > 0 ? ` (${p.matched_stack.join(", ")})` : ""}
                </span>
              ))}
            </div>
          </div>

          {preview.missing_skills.length > 0 && (
            <div className="alert alert-warning">
              <strong>Unconfirmed / Missing Requirements (Not Added to CV):</strong>{" "}
              {preview.missing_skills.join(", ")}
            </div>
          )}

          <div className="field">
            <label>Editable ATS-Friendly Customized CV (Markdown)</label>
            <textarea rows={12} value={editCvMd} onChange={(e) => setEditCvMd(e.target.value)} />
          </div>
          <div className="field">
            <label>Editable Cover Letter</label>
            <textarea rows={6} value={editCover} onChange={(e) => setEditCover(e.target.value)} />
          </div>

          <div className="row-actions">
            <button
              className="btn btn-success"
              disabled={busy}
              onClick={() => void handleSaveAndApprovePreview()}
            >
              Approve &amp; Save Customized CV
            </button>
            {preview.existing_application_id && (
              <>
                <button
                  className="btn btn-primary"
                  onClick={() =>
                    void downloadProtectedFile(
                      `/api/applications/${preview.existing_application_id}/download-cv-pdf`,
                      `${preview.company}_Tailored_CV.pdf`
                    )
                  }
                >
                  Download ATS CV (PDF)
                </button>
                <button
                  className="btn btn-secondary"
                  onClick={() =>
                    void downloadProtectedFile(
                      `/api/applications/${preview.existing_application_id}/download-cover-letter-pdf`,
                      `${preview.company}_Cover_Letter.pdf`
                    )
                  }
                >
                  Download Cover Letter (PDF)
                </button>
              </>
            )}
          </div>
        </div>
      )}

      <div className="card">
        <div className="form-grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Search</label>
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Keyword / company"
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Profession</label>
            <input
              value={professionFilter}
              onChange={(e) => setProfessionFilter(e.target.value)}
              placeholder="e.g., Python, React"
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Location</label>
            <input
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              placeholder="e.g., Remote, London"
            />
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Work Type</label>
            <select value={remoteFilter} onChange={(e) => setRemoteFilter(e.target.value)}>
              <option value="">All</option>
              <option value="remote">Remote</option>
              <option value="hybrid">Hybrid</option>
              <option value="onsite">Onsite</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label>Min Score</label>
            <select value={minScore} onChange={(e) => setMinScore(e.target.value)}>
              <option value="0">Any Score</option>
              <option value="60">60%+</option>
              <option value="75">75%+ (Strong)</option>
            </select>
          </div>
        </div>
        <div className="row-actions" style={{ marginTop: 12 }}>
          <button className="btn btn-primary btn-sm" onClick={() => void applyFilters()} disabled={busy}>
            Apply Filters
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setSearchText("");
              setProfessionFilter("");
              setLocationFilter("");
              setRemoteFilter("");
              setMinScore("0");
              setFilteredJobs(null);
            }}
          >
            Reset
          </button>
        </div>
      </div>

      {displayJobs.length === 0 ? (
        <div className="card">
          <p className="muted" style={{ margin: 0 }}>
            No jobs found yet. Discover jobs or paste a job description above.
          </p>
        </div>
      ) : (
        displayJobs.map(({ job, analysis, application }) => {
          const score = analysis?.compatibility_score ?? null;
          const scoreClass =
            score === null
              ? "pill-gray"
              : score >= 75
              ? "pill-green"
              : score >= 55
              ? "pill-amber"
              : "pill-red";
          const suggestions = analysis?.improvement_suggestions || [];
          const breakdown = analysis?.score_breakdown;
          const reqs = analysis?.job_requirements;

          return (
            <div key={job.id} className="card">
              <div className="card-header">
                <div>
                  <h3 style={{ margin: 0, fontSize: 17 }}>
                    {job.title} <span className="muted">@ {job.company}</span>
                  </h3>
                  <div className="muted" style={{ marginTop: 2 }}>
                    {job.location} &bull; {job.remote_type} &bull; {job.experience_level} &bull;
                    Source: {job.source}
                    {job.deadline_at && ` • Deadline: ${new Date(job.deadline_at).toLocaleDateString()}`}
                  </div>
                </div>
                <div className="row-actions">
                  <span className={`pill ${scoreClass}`}>
                    {score !== null ? `${score}% Match (${analysis?.recommendation})` : "Unscored"}
                  </span>
                  {application && (
                    <span className="pill pill-blue">Application: {application.status}</span>
                  )}
                </div>
              </div>

              {analysis && (
                <div style={{ marginBottom: 12 }}>
                  <p style={{ margin: "0 0 8px", fontSize: 13.5 }}>{analysis.reasoning}</p>
                  {breakdown && (
                    <div className="muted" style={{ marginBottom: 8 }}>
                      <strong>Score Breakdown:</strong> Skills {breakdown.skill_match_pct ?? 0}% (
                      +{breakdown.skill_points ?? 0} pts), Level ({breakdown.level_adjustment ?? 0} pts),
                      Work Mode ({breakdown.work_mode_adjustment ?? 0} pts).
                    </div>
                  )}
                  <div className="skill-tags" style={{ marginBottom: 6 }}>
                    {analysis.matching_skills.map((s) => (
                      <span key={s} className="pill pill-green">
                        ✓ Verified: {s}
                      </span>
                    ))}
                    {analysis.missing_skills.map((s) => (
                      <span key={s} className="pill pill-red">
                        Unconfirmed Gap: {s}
                      </span>
                    ))}
                    {analysis.relevant_projects.map((p) => (
                      <span key={p} className="pill pill-blue">
                        Project: {p}
                      </span>
                    ))}
                  </div>
                  {reqs?.responsibilities && reqs.responsibilities.length > 0 && (
                    <div className="muted" style={{ marginTop: 6 }}>
                      <strong>Key Requirements:</strong> {reqs.responsibilities.slice(0, 3).join(" • ")}
                    </div>
                  )}
                  {suggestions.length > 0 && (
                    <div style={{ marginTop: 8, background: "var(--surface-alt)", padding: "8px 12px", borderRadius: 10, fontSize: 13 }}>
                      <strong>CV Improvement Suggestions (Truthful Only):</strong>
                      <ul style={{ margin: "4px 0 0 18px", padding: 0 }}>
                        {suggestions.map((tip, idx) => (
                          <li key={idx}>{tip}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}

              <div className="row-actions">
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy}
                  onClick={() => void handleOpenPreview(job.id)}
                >
                  {application ? "Preview / Edit Tailored CV" : "Customize CV for This Job (Preview)"}
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={async () => {
                    await api.analyzeJob(job.id);
                    await onRefresh();
                  }}
                >
                  Re-Run Match Analysis
                </button>
                {job.source_url && (
                  <a
                    href={job.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-secondary btn-sm"
                  >
                    View Posting
                  </a>
                )}
              </div>
            </div>
          );
        })
      )}
    </div>
  );
}
