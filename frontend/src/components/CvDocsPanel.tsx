"use client";

import React, { useState } from "react";
import {
  ProfileSectionsEditor,
  RoleCategoryDatalist,
  type EditableRecord,
} from "@/components/ProfileSectionsEditor";
import { useAuth } from "@/context/AuthContext";
import {
  IconCheck,
  IconDownload,
  IconExternal,
  IconFileText,
  IconSparkles,
} from "@/components/Icons";
import { api, downloadProtectedFile, normalizeGithubUsername } from "@/lib/api";
import type { CVDocument, CVExtractedProfile, GitHubRepo, ProfileData } from "@/lib/types";

interface CvDocsPanelProps {
  cvs: CVDocument[];
  repos: GitHubRepo[];
  profile: ProfileData | null;
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function CvDocsPanel({
  cvs,
  repos,
  profile,
  onRefresh,
  onNotice,
  onError,
}: CvDocsPanelProps) {
  const { setProfile } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [roleFocus, setRoleFocus] = useState(
    profile?.profession || "Full-Stack Developer"
  );
  const [isDefault, setIsDefault] = useState(true);
  const [ghUser, setGhUser] = useState(profile?.github_username || "");
  const [busy, setBusy] = useState(false);

  // One-time CV extraction review state
  const [reviewCv, setReviewCv] = useState<CVExtractedProfile | null>(null);
  const [revName, setRevName] = useState("");
  const [revProfession, setRevProfession] = useState("");
  const [revEmail, setRevEmail] = useState("");
  const [revPhone, setRevPhone] = useState("");
  const [revLocation, setRevLocation] = useState("");
  const [revGithub, setRevGithub] = useState("");
  const [revPortfolio, setRevPortfolio] = useState("");
  const [revLinkedin, setRevLinkedin] = useState("");
  const [revSummary, setRevSummary] = useState("");
  const [revSkills, setRevSkills] = useState("");
  const [revEducation, setRevEducation] = useState<EditableRecord[]>([]);
  const [revCertifications, setRevCertifications] = useState<EditableRecord[]>([]);
  const [revExperience, setRevExperience] = useState<EditableRecord[]>([]);
  const [revProjects, setRevProjects] = useState<EditableRecord[]>([]);
  const [replaceLists, setReplaceLists] = useState(false);

  const openExtractionReview = async (cvId: number) => {
    setBusy(true);
    try {
      const ext = await api.getExtractedProfile(cvId);
      setReviewCv(ext);
      setRevName(ext.full_name || "");
      setRevProfession(ext.profession || ext.headline || "");
      setRevEmail(ext.email || "");
      setRevPhone(ext.phone || "");
      setRevLocation(ext.location || "");
      setRevGithub(ext.github_username || "");
      setRevPortfolio(ext.portfolio_url || "");
      setRevLinkedin(ext.links?.linkedin || "");
      setRevSummary(ext.summary || "");
      setRevSkills((ext.skills || []).join(", "));
      setRevEducation(ext.education || []);
      setRevCertifications(ext.certifications || []);
      setRevExperience(ext.experience || []);
      setRevProjects(ext.projects || []);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not extract profile from CV.");
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      onError("Please select a PDF, DOCX, or TXT CV file.");
      return;
    }
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (title) fd.append("title", title);
      fd.append("role_focus", roleFocus);
      fd.append("is_default", String(isDefault));
      const res = await api.uploadCV(fd);
      setFile(null);
      setTitle("");
      await onRefresh();
      await openExtractionReview(res.id);
      onNotice(
        `Uploaded CV "${res.title}". Review the extracted details below and confirm saving to your reusable profile.`
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "CV upload failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmApplyProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewCv) return;
    setBusy(true);
    try {
      const updated = await api.applyCvToProfile(reviewCv.cv_id, {
        full_name: revName,
        profession: revProfession,
        headline: revProfession,
        email: revEmail,
        phone: revPhone,
        location: revLocation,
        github_username: normalizeGithubUsername(revGithub),
        portfolio_url: revPortfolio,
        links: {
          ...(reviewCv.links || {}),
          linkedin: revLinkedin,
          github: normalizeGithubUsername(revGithub)
            ? `https://github.com/${normalizeGithubUsername(revGithub)}`
            : "",
          portfolio: revPortfolio,
        },
        summary: revSummary,
        skills: revSkills
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        education: revEducation.filter(
          (e) => String(e.degree || "").trim() || String(e.institution || "").trim()
        ),
        certifications: revCertifications.filter((c) => String(c.name || "").trim()),
        experience: revExperience.filter(
          (ex) => String(ex.title || "").trim() || String(ex.organization || "").trim()
        ),
        projects: revProjects.filter((p) => String(p.name || "").trim()),
        replace_lists: replaceLists,
      });
      setProfile(updated);
      setReviewCv(null);
      await onRefresh();
      onNotice(
        "Saved confirmed CV details into your reusable profile. Original uploaded CV remains untouched."
      );
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed saving extracted profile.");
    } finally {
      setBusy(false);
    }
  };

  const handleSetDefault = async (cvId: number) => {
    setBusy(true);
    try {
      await api.setDefaultCV(cvId);
      await onRefresh();
      onNotice(`Updated default CV to #${cvId}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed setting default CV.");
    } finally {
      setBusy(false);
    }
  };

  const handleSyncGitHub = async () => {
    setBusy(true);
    try {
      const targetGh = normalizeGithubUsername(ghUser);
      const res = await api.syncGitHub(targetGh || undefined);
      await onRefresh();
      if (res.synced_from_github) {
        onNotice(`Synced ${res.upserted_count} GitHub repositories for ${targetGh || profile?.github_username}.`);
      } else {
        onError(res.error || "GitHub sync unavailable.");
      }
    } catch (err) {
      onError(err instanceof Error ? err.message : "GitHub sync failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {profile?.onboarding_completed && (
        <div className="alert alert-success">
          <strong><IconCheck size={14} /> Reusable Profile Active:</strong> Your verified skills ({profile.skills.length}),
          education ({profile.education.length}), certificates ({profile.certifications.length}),
          experience ({profile.experience.length}), and projects ({profile.projects.length}) are
          saved—no need to re-upload your CV for new jobs.
        </div>
      )}

      <div className="card">
        <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
          <IconFileText size={18} /> One-Time CV Upload &amp; Profile Extraction
        </h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Upload your CV once (PDF, DOCX, or TXT). Original files stay untouched while extracted details populate your reusable profile after your review.
        </p>
        <form onSubmit={handleUpload}>
          <div className="form-grid">
            <div className="field">
              <label>Select CV File *</label>
              <input
                type="file"
                accept=".pdf,.docx,.txt"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
              />
            </div>
            <div className="field">
              <label>CV Title (Optional)</label>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Full-Stack Developer CV"
              />
            </div>
            <div className="field">
              <label>Target Role Focus</label>
              <input
                list="cv-role-presets"
                value={roleFocus}
                onChange={(e) => setRoleFocus(e.target.value)}
                placeholder="Full-Stack Developer, Python Developer, or Django Developer"
              />
              <RoleCategoryDatalist id="cv-role-presets" />
            </div>
            <div className="field" style={{ justifyContent: "flex-end" }}>
              <label style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  type="checkbox"
                  style={{ width: "auto" }}
                  checked={isDefault}
                  onChange={(e) => setIsDefault(e.target.checked)}
                />
                Set as Default CV
              </label>
            </div>
          </div>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Extracting..." : "Upload & Extract Profile Data"}
          </button>
        </form>
      </div>

      {reviewCv && (
        <div className="card card-highlight">
          <div className="card-header">
            <div>
              <h2 style={{ margin: 0, fontSize: 18 }}>
                Review Extracted Profile Details ({reviewCv.original_filename})
              </h2>
              <p className="muted" style={{ margin: "2px 0 0" }}>
                Verify and edit before saving to your reusable CareerPilot profile. Unmentioned experience is never invented.
              </p>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={() => setReviewCv(null)}>
              Cancel
            </button>
          </div>
          <form onSubmit={handleConfirmApplyProfile}>
            <div className="form-grid">
              <div className="field">
                <label>Full Name</label>
                <input value={revName} onChange={(e) => setRevName(e.target.value)} />
              </div>
              <div className="field">
                <label>Profession / Headline</label>
                <input value={revProfession} onChange={(e) => setRevProfession(e.target.value)} />
              </div>
              <div className="field">
                <label>Email</label>
                <input value={revEmail} onChange={(e) => setRevEmail(e.target.value)} />
              </div>
              <div className="field">
                <label>Phone</label>
                <input value={revPhone} onChange={(e) => setRevPhone(e.target.value)} />
              </div>
              <div className="field">
                <label>Location</label>
                <input value={revLocation} onChange={(e) => setRevLocation(e.target.value)} />
              </div>
              <div className="field">
                <label>GitHub Username</label>
                <input value={revGithub} onChange={(e) => setRevGithub(e.target.value)} />
              </div>
              <div className="field">
                <label>Portfolio URL</label>
                <input value={revPortfolio} onChange={(e) => setRevPortfolio(e.target.value)} />
              </div>
              <div className="field">
                <label>LinkedIn URL</label>
                <input value={revLinkedin} onChange={(e) => setRevLinkedin(e.target.value)} />
              </div>
            </div>
            <div className="field">
              <label>Summary</label>
              <textarea rows={2} value={revSummary} onChange={(e) => setRevSummary(e.target.value)} />
            </div>
            <div className="field">
              <label>Confirmed Technical Skills (comma-separated)</label>
              <input value={revSkills} onChange={(e) => setRevSkills(e.target.value)} />
            </div>
            <ProfileSectionsEditor
              education={revEducation}
              onChangeEducation={setRevEducation}
              certifications={revCertifications}
              onChangeCertifications={setRevCertifications}
              experience={revExperience}
              onChangeExperience={setRevExperience}
              projects={revProjects}
              onChangeProjects={setRevProjects}
            />
            <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12, fontSize: 13.5 }}>
              <input
                type="checkbox"
                style={{ width: "auto" }}
                checked={replaceLists}
                onChange={(e) => setReplaceLists(e.target.checked)}
              />
              Replace existing saved lists instead of merging new items
            </label>
            <button type="submit" className="btn btn-success" disabled={busy}>
              Confirm &amp; Save Reusable Profile
            </button>
          </form>
        </div>
      )}

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Your Preserved Original CVs ({cvs.length})</h2>
        {cvs.length === 0 ? (
          <p className="muted">No CVs uploaded yet.</p>
        ) : (
          cvs.map((cv) => (
            <div
              key={cv.id}
              style={{
                padding: "12px 0",
                borderBottom: "1px solid var(--border)",
              }}
            >
              <div className="card-header">
                <div>
                  <strong>{cv.title}</strong>{" "}
                  <span className="pill pill-blue">v{cv.version_number}</span>{" "}
                  {cv.is_default && <span className="pill pill-green">Default</span>}{" "}
                  {!cv.is_latest && <span className="pill pill-amber">Superseded</span>}
                  <div className="muted">
                    {cv.original_filename} ({cv.file_format.toUpperCase()}) &bull; Focus:{" "}
                    {cv.role_focus}
                  </div>
                </div>
                <div className="row-actions">
                  <button
                    className="btn btn-secondary btn-sm"
                    disabled={busy}
                    onClick={() => void openExtractionReview(cv.id)}
                  >
                    Review Extracted Data
                  </button>
                  {!cv.is_default && (
                    <button
                      className="btn btn-secondary btn-sm"
                      disabled={busy}
                      onClick={() => void handleSetDefault(cv.id)}
                    >
                      Set Default
                    </button>
                  )}
                  <button
                    className="btn btn-secondary btn-sm"
                    onClick={() =>
                      void downloadProtectedFile(
                        `/api/cv/${cv.id}/download`,
                        cv.original_filename
                      )
                    }
                  >
                    <IconDownload size={14} /> Download Original
                  </button>
                </div>
              </div>
              <div className="skill-tags">
                {cv.skills.slice(0, 14).map((s) => (
                  <span key={s} className="pill pill-gray">
                    {s}
                  </span>
                ))}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>GitHub &amp; Portfolio Intelligence</h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              Portfolio URL: {profile?.portfolio_url || "Not set"}
            </p>
          </div>
          <div className="row-actions">
            <input
              className="input-inline"
              style={{ width: "auto", minWidth: 180 }}
              value={ghUser}
              onChange={(e) => setGhUser(e.target.value)}
              placeholder="GitHub username or URL"
            />
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void handleSyncGitHub()}>
              <IconSparkles size={14} /> Sync GitHub Repos
            </button>
          </div>
        </div>
        {repos.length === 0 ? (
          <p className="muted">No synced GitHub repositories yet.</p>
        ) : (
          <div className="stats-grid" style={{ marginBottom: 0 }}>
            {repos.map((r) => (
              <div key={r.id} className="stat-card">
                <strong>{r.repo_name}</strong>
                {r.primary_language && (
                  <span className="pill pill-blue" style={{ marginLeft: 8 }}>
                    {r.primary_language}
                  </span>
                )}
                <p className="muted" style={{ margin: "6px 0" }}>
                  {r.description || "Public repository"}
                </p>
                {r.html_url && (
                  <a
                    href={r.html_url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12.5, fontWeight: 600 }}
                  >
                    View Repo <IconExternal size={12} />
                  </a>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
