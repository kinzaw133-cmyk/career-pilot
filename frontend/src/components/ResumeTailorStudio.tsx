"use client";

import React, { useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconDownload,
  IconFileText,
  IconSparkles,
  IconWand,
} from "@/components/Icons";
import { api, downloadProtectedFile } from "@/lib/api";
import type {
  CVDocument,
  CustomCVPreview,
  JobWithDetails,
  ProfileData,
} from "@/lib/types";

interface ResumeTailorStudioProps {
  mode: "tailor" | "cover_letter";
  jobs: JobWithDetails[];
  cvs: CVDocument[];
  profile: ProfileData | null;
  initialJobId?: number | null;
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function ResumeTailorStudio({
  mode,
  jobs,
  cvs,
  profile,
  initialJobId = null,
  onRefresh,
  onNotice,
  onError,
}: ResumeTailorStudioProps) {
  const defaultCvId = useMemo(() => {
    const def = cvs.find((c) => c.is_default) || cvs[0];
    return def ? String(def.id) : "";
  }, [cvs]);

  const [selectedCvId, setSelectedCvId] = useState<string>(defaultCvId);
  const [roleCategory, setRoleCategory] = useState<string>("");
  const [inputMode, setInputMode] = useState<"existing" | "paste">(
    jobs.length > 0 ? "existing" : "paste"
  );
  const [selectedJobId, setSelectedJobId] = useState<string>(
    initialJobId ? String(initialJobId) : jobs[0] ? String(jobs[0].job.id) : ""
  );

  // Paste JD fields
  const [jobTitle, setJobTitle] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("Remote");
  const [remoteType, setRemoteType] = useState("remote");
  const [jobDescription, setJobDescription] = useState("");

  // Generated preview + editable state
  const [preview, setPreview] = useState<CustomCVPreview | null>(null);
  const [editCvMd, setEditCvMd] = useState("");
  const [editCover, setEditCover] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!selectedCvId && defaultCvId) {
      setSelectedCvId(defaultCvId);
    }
  }, [defaultCvId, selectedCvId]);

  useEffect(() => {
    if (initialJobId) {
      setInputMode("existing");
      setSelectedJobId(String(initialJobId));
      void generatePreviewForJob(initialJobId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialJobId]);

  const selectedCv = useMemo(
    () => cvs.find((c) => String(c.id) === selectedCvId) || null,
    [cvs, selectedCvId]
  );

  const originalSummaryText = useMemo(() => {
    if (selectedCv) {
      const skillLine = selectedCv.skills.length
        ? selectedCv.skills.join(", ")
        : "No skills parsed";
      const projNames = (selectedCv.projects || [])
        .map((p) => String(p.name || "").trim())
        .filter(Boolean)
        .join(", ");
      return [
        `Base CV: ${selectedCv.title} (v${selectedCv.version_number})`,
        `Original File: ${selectedCv.original_filename}`,
        `Role Focus: ${selectedCv.role_focus || "General"}`,
        "",
        "Verified Skills in Base CV:",
        skillLine,
        "",
        "Projects in Base CV:",
        projNames || "Loaded from saved reusable profile",
      ].join("\n");
    }
    return [
      `Source: Saved CareerPilot Profile`,
      `Name: ${profile?.full_name || "Candidate"}`,
      `Headline: ${profile?.profession || profile?.headline || ""}`,
      "",
      "Verified Skills:",
      (profile?.skills || []).join(", ") || "None saved yet",
      "",
      "Verified Projects:",
      (profile?.projects || [])
        .map((p) => String(p.name || "").trim())
        .filter(Boolean)
        .join(", ") || "None saved yet",
    ].join("\n");
  }, [selectedCv, profile]);

  const generatePreviewForJob = async (jobId: number, regenerate = false) => {
    setBusy(true);
    try {
      const prev = await api.previewCustomCV(jobId, {
        preferredCvId: selectedCvId ? Number(selectedCvId) : undefined,
        roleCategory: roleCategory || undefined,
        regenerate,
      });
      setPreview(prev);
      setEditCvMd(prev.customized_cv_markdown);
      setEditCover(prev.cover_letter);
      setCopied(false);
      await onRefresh();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not generate preview.");
    } finally {
      setBusy(false);
    }
  };

  const handleAnalyzeAndGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      let targetJobId = selectedJobId ? Number(selectedJobId) : 0;
      if (inputMode === "paste") {
        if (!jobTitle.trim() || !company.trim() || !jobDescription.trim()) {
          onError("Please provide job title, company name, and job description.");
          setBusy(false);
          return;
        }
        const created = await api.createJob({
          title: jobTitle.trim(),
          company: company.trim(),
          location: location.trim() || "Remote",
          remote_type: remoteType,
          description: jobDescription.trim(),
        });
        await api.analyzeJob(created.job.id);
        targetJobId = created.job.id;
        setSelectedJobId(String(targetJobId));
        setInputMode("existing");
      }
      if (!targetJobId) {
        onError("Select an existing job or paste a job description first.");
        setBusy(false);
        return;
      }
      await generatePreviewForJob(targetJobId, true);
      onNotice(
        mode === "tailor"
          ? "Analyzed job requirements and generated your grounded tailored resume preview."
          : "Generated an editable, grounded cover letter tailored to this role."
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed analyzing job.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveAndApprove = async () => {
    if (!preview) return;
    setBusy(true);
    try {
      let appId = preview.existing_application_id;
      if (!appId) {
        const created = await api.prepareApplication(preview.job_id, {
          preferredCvId: selectedCvId ? Number(selectedCvId) : preview.selected_cv_id ?? undefined,
          roleCategory: roleCategory || preview.job_category,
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
        `Saved & approved application #${approved.id} for ${preview.job_title}. PDF downloads are ready!`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not save approved documents.");
    } finally {
      setBusy(false);
    }
  };

  const handleCopyCover = async () => {
    try {
      await navigator.clipboard.writeText(editCover);
      setCopied(true);
      onNotice("Cover letter copied to clipboard.");
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      onError("Clipboard copy failed. Select the text and copy manually.");
    }
  };

  const step1Done = Boolean(selectedCvId || profile?.skills?.length);
  const step2Done = Boolean(
    (inputMode === "existing" && selectedJobId) ||
      (inputMode === "paste" && jobTitle && company && jobDescription)
  );
  const step3Done = Boolean(preview);
  const step4Done = Boolean(preview?.existing_application_id);

  return (
    <div>
      <div className="stepper">
        <div className={`step-pill ${step1Done ? "done" : "active"}`}>
          <span className="step-num">{step1Done ? "✓" : "1"}</span>
          <span>Select Base Resume</span>
        </div>
        <div className={`step-pill ${step2Done ? "done" : step1Done ? "active" : ""}`}>
          <span className="step-num">{step2Done ? "✓" : "2"}</span>
          <span>Job Description</span>
        </div>
        <div className={`step-pill ${step3Done ? "done" : step2Done ? "active" : ""}`}>
          <span className="step-num">{step3Done ? "✓" : "3"}</span>
          <span>Keywords &amp; Tailor</span>
        </div>
        <div className={`step-pill ${step4Done ? "done" : step3Done ? "active" : ""}`}>
          <span className="step-num">{step4Done ? "✓" : "4"}</span>
          <span>Preview &amp; Export PDF</span>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              {mode === "tailor" ? <IconWand size={18} /> : <IconFileText size={18} />}
              {mode === "tailor" ? "AI Resume Tailoring Studio" : "Cover Letter Generator"}
            </h2>
            <p className="muted" style={{ margin: "4px 0 0" }}>
              {mode === "tailor"
                ? "Select a base CV and target job to reorder verified skills and projects cleanly—never invents experience or unconfirmed skills."
                : "Generate a clean, truthful, role-specific cover letter grounded strictly in your saved profile and edit before downloading."}
            </p>
          </div>
          <div className="tab-strip" style={{ marginBottom: 0 }}>
            <button
              type="button"
              className={`tab-chip ${inputMode === "existing" ? "active" : ""}`}
              onClick={() => setInputMode("existing")}
            >
              Existing Job ({jobs.length})
            </button>
            <button
              type="button"
              className={`tab-chip ${inputMode === "paste" ? "active" : ""}`}
              onClick={() => setInputMode("paste")}
            >
              Paste New JD
            </button>
          </div>
        </div>

        <form onSubmit={handleAnalyzeAndGenerate}>
          <div className="form-grid">
            <div className="field">
              <label>Base Resume (Original Preserved)</label>
              <select
                value={selectedCvId}
                onChange={(e) => setSelectedCvId(e.target.value)}
              >
                <option value="">Use Saved Reusable Profile Only</option>
                {cvs.map((cv) => (
                  <option key={cv.id} value={String(cv.id)}>
                    {cv.title} (v{cv.version_number}) {cv.is_default ? "• Default" : ""}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Role Focus Override (Optional)</label>
              <select
                value={roleCategory}
                onChange={(e) => setRoleCategory(e.target.value)}
              >
                <option value="">Auto-detect from Job Description</option>
                <option value="Full-Stack Developer">Full-Stack Developer</option>
                <option value="Python Developer">Python Developer</option>
                <option value="Django Developer">Django Developer</option>
              </select>
            </div>
          </div>

          {inputMode === "existing" ? (
            <div className="field">
              <label>Target Job Posting</label>
              <select
                value={selectedJobId}
                onChange={(e) => setSelectedJobId(e.target.value)}
              >
                <option value="">Choose a job...</option>
                {jobs.map(({ job, analysis }) => (
                  <option key={job.id} value={String(job.id)}>
                    {job.title} — {job.company}
                    {analysis ? ` (${analysis.compatibility_score}% match)` : ""}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <>
              <div className="form-grid">
                <div className="field">
                  <label>Job Title *</label>
                  <input
                    required
                    value={jobTitle}
                    onChange={(e) => setJobTitle(e.target.value)}
                    placeholder="e.g., Junior Full-Stack Developer"
                  />
                </div>
                <div className="field">
                  <label>Company Name *</label>
                  <input
                    required
                    value={company}
                    onChange={(e) => setCompany(e.target.value)}
                    placeholder="e.g., Acme Labs"
                  />
                </div>
                <div className="field">
                  <label>Location</label>
                  <input
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    placeholder="Remote"
                  />
                </div>
                <div className="field">
                  <label>Work Mode</label>
                  <select value={remoteType} onChange={(e) => setRemoteType(e.target.value)}>
                    <option value="remote">Remote</option>
                    <option value="hybrid">Hybrid</option>
                    <option value="onsite">Onsite</option>
                  </select>
                </div>
              </div>
              <div className="field">
                <label>Paste Full Job Description *</label>
                <textarea
                  required
                  rows={5}
                  value={jobDescription}
                  onChange={(e) => setJobDescription(e.target.value)}
                  placeholder="Paste the job requirements, responsibilities, and tech stack here..."
                />
              </div>
            </>
          )}

          <div className="row-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              <IconSparkles size={15} />
              {busy
                ? "Analyzing & Tailoring..."
                : mode === "tailor"
                ? "Analyze & Generate Tailored Resume"
                : "Generate Tailored Cover Letter"}
            </button>
          </div>
        </form>
      </div>

      {preview && (
        <div className="card card-highlight">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                {preview.job_title} <span className="muted" style={{ fontWeight: 500 }}>@ {preview.company}</span>
              </h3>
              <div className="topbar-meta">
                <span>Base CV: {preview.selected_cv_title || "Saved Profile"}</span>
                {preview.analysis?.compatibility_score !== undefined && (
                  <span className="pill pill-blue">
                    {preview.analysis.compatibility_score}% Match
                  </span>
                )}
                {preview.grounding?.grounded ? (
                  <span className="pill pill-green">
                    <IconCheck size={12} /> Grounding Verified (Zero Fabrication)
                  </span>
                ) : (
                  <span className="pill pill-amber">
                    Review Warnings: {(preview.grounding?.warnings || []).join("; ")}
                  </span>
                )}
              </div>
            </div>
            <div className="row-actions">
              {preview.model_used && (
                <span className="pill pill-gray">Engine: {preview.model_used}</span>
              )}
            </div>
          </div>

          {preview.outdated_warning && (
            <div className="alert alert-warning">{preview.outdated_warning}</div>
          )}

          <div className="dashboard-split" style={{ marginBottom: 14 }}>
            <div>
              <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>
                Matching Verified Keywords ({preview.matching_skills.length})
              </div>
              <div className="skill-tags">
                {preview.matching_skills.length > 0 ? (
                  preview.matching_skills.map((s) => (
                    <span key={s} className="pill pill-green">
                      ✓ {s}
                    </span>
                  ))
                ) : (
                  <span className="muted">No direct keyword overlaps extracted.</span>
                )}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>
                Missing / Unconfirmed Gaps ({preview.missing_skills.length} — Not Added to CV)
              </div>
              <div className="skill-tags">
                {preview.missing_skills.length > 0 ? (
                  preview.missing_skills.map((s) => (
                    <span key={s} className="pill pill-red">
                      {s}
                    </span>
                  ))
                ) : (
                  <span className="pill pill-green">All extracted requirements matched</span>
                )}
              </div>
            </div>
          </div>

          {preview.prioritized_projects.length > 0 && (
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>
                Project Priority Order (All Verified Projects Retained)
              </div>
              <div className="skill-tags">
                {preview.prioritized_projects.map((p, idx) => (
                  <span
                    key={p.name}
                    className={`pill ${idx < 3 && p.is_priority ? "pill-blue" : "pill-gray"}`}
                  >
                    #{idx + 1} {p.name}
                    {p.matched_stack && p.matched_stack.length > 0
                      ? ` (${p.matched_stack.join(", ")})`
                      : ""}
                  </span>
                ))}
              </div>
            </div>
          )}

          {mode === "tailor" ? (
            <>
              <div className="split-editor">
                <div className="field">
                  <label>Original Base Reference (Preserved Read-Only)</label>
                  <textarea
                    rows={15}
                    readOnly
                    className="mono-editor"
                    value={originalSummaryText}
                  />
                </div>
                <div className="field">
                  <label>Tailored ATS Resume (Editable Markdown)</label>
                  <textarea
                    rows={15}
                    className="mono-editor"
                    value={editCvMd}
                    onChange={(e) => setEditCvMd(e.target.value)}
                  />
                </div>
              </div>
              <div className="field">
                <label>Paired Cover Letter (Editable)</label>
                <textarea
                  rows={6}
                  value={editCover}
                  onChange={(e) => setEditCover(e.target.value)}
                />
              </div>
            </>
          ) : (
            <div className="field">
              <div className="card-header" style={{ marginBottom: 6 }}>
                <label style={{ margin: 0 }}>
                  Document Editor — {preview.job_title} @ {preview.company}
                </label>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => void handleCopyCover()}
                >
                  <IconCopy size={14} />
                  {copied ? "Copied!" : "Copy Text"}
                </button>
              </div>
              <textarea
                rows={15}
                value={editCover}
                onChange={(e) => setEditCover(e.target.value)}
                style={{ fontSize: 14.5, lineHeight: 1.7, padding: 16 }}
              />
            </div>
          )}

          <div className="row-actions">
            <button
              className="btn btn-success"
              disabled={busy}
              onClick={() => void handleSaveAndApprove()}
            >
              <IconCheck size={15} />
              Approve &amp; Save Tailored Documents
            </button>
            {preview.existing_application_id && (
              <>
                <button
                  className="btn btn-primary"
                  onClick={() =>
                    void downloadProtectedFile(
                      `/api/applications/${preview.existing_application_id}/download-cv-pdf`,
                      `${preview.company}_Tailored_ATS_CV.pdf`
                    )
                  }
                >
                  <IconDownload size={15} /> Download ATS CV (PDF)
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
                  <IconDownload size={15} /> Download Cover Letter (PDF)
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
