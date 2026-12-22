"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ProfileSectionsEditor,
  RoleCategoryDatalist,
  type EditableRecord,
} from "@/components/ProfileSectionsEditor";
import { useAuth } from "@/context/AuthContext";
import { api, normalizeGithubUsername } from "@/lib/api";

export default function OnboardingPage() {
  const { user, profile, loading, setProfile } = useAuth();
  const router = useRouter();

  const [fullName, setFullName] = useState("");
  const [profession, setProfession] = useState("");
  const [phone, setPhone] = useState("");
  const [summary, setSummary] = useState("");
  const [location, setLocation] = useState("");
  const [workPref, setWorkPref] = useState("remote");
  const [salaryExpectation, setSalaryExpectation] = useState("");
  const [expYears, setExpYears] = useState("0");
  const [skillsText, setSkillsText] = useState("");
  const [desiredRolesText, setDesiredRolesText] = useState("");
  const [githubUsername, setGithubUsername] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [educationList, setEducationList] = useState<EditableRecord[]>([]);
  const [certificationsList, setCertificationsList] = useState<EditableRecord[]>([]);
  const [experienceList, setExperienceList] = useState<EditableRecord[]>([]);
  const [projectsList, setProjectsList] = useState<EditableRecord[]>([]);
  const [uploadedCvId, setUploadedCvId] = useState<number | null>(null);
  const [cvFile, setCvFile] = useState<File | null>(null);
  const [cvRoleFocus, setCvRoleFocus] = useState("Full-Stack Developer");
  const [saving, setSaving] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
    if (profile) {
      setFullName(profile.full_name || "");
      setProfession(profile.profession || profile.headline || "");
      setPhone(profile.phone || "");
      setSummary(profile.summary || "");
      setLocation(profile.location || "");
      setWorkPref(profile.work_preference || "remote");
      setSalaryExpectation(profile.salary_expectation || "");
      setExpYears(String(profile.experience_years ?? 0));
      setSkillsText((profile.skills || []).join(", "));
      setDesiredRolesText((profile.desired_roles || []).join(", "));
      setGithubUsername(profile.github_username || "");
      setPortfolioUrl(profile.portfolio_url || "");
      setLinkedinUrl(profile.links?.linkedin || "");
      setEducationList(profile.education || []);
      setCertificationsList(profile.certifications || []);
      setExperienceList(profile.experience || []);
      setProjectsList(profile.projects || []);
      if (profile.profession || profile.headline) {
        setCvRoleFocus(profile.profession || profile.headline);
      }
    }
  }, [loading, user, profile, router]);

  const handleExtractFromCv = async () => {
    if (!cvFile) {
      setError("Choose a PDF, DOCX, or TXT CV first.");
      return;
    }
    setError("");
    setMessage("");
    setExtracting(true);
    try {
      const fd = new FormData();
      fd.append("file", cvFile);
      fd.append("role_focus", cvRoleFocus || profession || "General");
      fd.append("is_default", "true");
      const cvRes = await api.uploadCV(fd);
      setUploadedCvId(cvRes.id);

      const ext = await api.getExtractedProfile(cvRes.id);
      if (ext.full_name) setFullName(ext.full_name);
      if (ext.profession || ext.headline) setProfession(ext.profession || ext.headline);
      if (ext.phone) setPhone(ext.phone);
      if (ext.location) setLocation(ext.location);
      if (ext.summary) setSummary(ext.summary);
      if (ext.skills && ext.skills.length > 0) setSkillsText(ext.skills.join(", "));
      if (ext.github_username) setGithubUsername(ext.github_username);
      if (ext.portfolio_url) setPortfolioUrl(ext.portfolio_url);
      if (ext.links?.linkedin) setLinkedinUrl(ext.links.linkedin);
      setEducationList(ext.education || []);
      setCertificationsList(ext.certifications || []);
      setExperienceList(ext.experience || []);
      setProjectsList(ext.projects || []);
      setMessage(
        `Extracted ${ext.skills.length} skills, ${ext.projects.length} projects, ${ext.education.length} education entries, ${ext.certifications.length} certificates, and ${ext.experience.length} experience/leadership entries. Review and edit below, then click Confirm & Save Profile.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not extract profile from CV.");
    } finally {
      setExtracting(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setMessage("");
    setSaving(true);
    try {
      let nextFullName = fullName;
      let nextProfession = profession;
      let nextPhone = phone;
      let nextSummary = summary;
      let nextLocation = location;
      let nextSkills = skillsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const desiredRoles = desiredRolesText
        .split(",")
        .map((r) => r.trim())
        .filter(Boolean);
      let nextEducation = educationList.filter(
        (edu) => String(edu.degree || "").trim() || String(edu.institution || "").trim()
      );
      let nextCerts = certificationsList.filter((c) => String(c.name || "").trim());
      let nextExp = experienceList.filter(
        (ex) => String(ex.title || "").trim() || String(ex.organization || "").trim()
      );
      let nextProjects = projectsList.filter((p) => String(p.name || "").trim());
      let nextGithub = githubUsername;
      let nextPortfolio = portfolioUrl;
      let nextLinkedin = linkedinUrl;

      // If user attached a CV without clicking "Extract" first, upload AND merge extracted gaps cleanly.
      if (uploadedCvId === null && cvFile) {
        const fd = new FormData();
        fd.append("file", cvFile);
        fd.append("role_focus", cvRoleFocus || profession || "General");
        fd.append("is_default", "true");
        const up = await api.uploadCV(fd);
        setUploadedCvId(up.id);
        const ext = await api.getExtractedProfile(up.id);
        if (!nextFullName && ext.full_name) nextFullName = ext.full_name;
        if (!nextProfession && (ext.profession || ext.headline)) {
          nextProfession = ext.profession || ext.headline;
        }
        if (!nextPhone && ext.phone) nextPhone = ext.phone;
        if (!nextLocation && ext.location) nextLocation = ext.location;
        if (!nextSummary && ext.summary) nextSummary = ext.summary;
        if (nextSkills.length === 0 && ext.skills?.length) nextSkills = ext.skills;
        if (!nextGithub && ext.github_username) nextGithub = ext.github_username;
        if (!nextPortfolio && ext.portfolio_url) nextPortfolio = ext.portfolio_url;
        if (!nextLinkedin && ext.links?.linkedin) nextLinkedin = ext.links.linkedin;
        if (nextEducation.length === 0 && ext.education?.length) nextEducation = ext.education;
        if (nextCerts.length === 0 && ext.certifications?.length) nextCerts = ext.certifications;
        if (nextExp.length === 0 && ext.experience?.length) nextExp = ext.experience;
        if (nextProjects.length === 0 && ext.projects?.length) nextProjects = ext.projects;
      }

      const cleanGithub = normalizeGithubUsername(nextGithub);
      const updated = await api.completeOnboarding({
        full_name: nextFullName,
        profession: nextProfession,
        headline: nextProfession,
        phone: nextPhone,
        summary: nextSummary,
        location: nextLocation,
        work_preference: workPref,
        salary_expectation: salaryExpectation,
        experience_years: Number(expYears) || 0,
        skills: nextSkills,
        desired_roles: desiredRoles,
        education: nextEducation,
        certifications: nextCerts,
        experience: nextExp,
        projects: nextProjects,
        github_username: cleanGithub,
        portfolio_url: nextPortfolio,
        links: {
          ...(profile?.links || {}),
          linkedin: nextLinkedin,
          github: cleanGithub ? `https://github.com/${cleanGithub}` : "",
          portfolio: nextPortfolio,
        },
        preferences: {
          ...(profile?.preferences || {}),
          remote_only: workPref === "remote",
          target_roles: desiredRoles,
        },
      });
      setProfile(updated);

      if (cleanGithub) {
        try {
          await api.syncGitHub(cleanGithub);
        } catch {
          // Non-blocking if offline
        }
      }

      setMessage("Reusable profile saved! Redirecting to dashboard...");
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed saving onboarding profile.");
    } finally {
      setSaving(false);
    }
  };

  if (loading || !user) {
    return (
      <div className="auth-shell">
        <div className="auth-card">Loading your profile setup...</div>
      </div>
    );
  }

  return (
    <div className="auth-shell">
      <div className="auth-card wide">
        <div className="brand-row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div className="brand-badge">CP</div>
            <div>
              <h1 style={{ fontSize: 21, fontWeight: 800 }}>My Profile &amp; One-Time CV Setup</h1>
              <p className="muted" style={{ margin: "2px 0 0" }}>
                Upload your CV once, review extracted facts, and keep every tailored PDF grounded.
              </p>
            </div>
          </div>
          <Link href="/dashboard" className="btn btn-secondary btn-sm">
            Back to Dashboard
          </Link>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {message && <div className="alert alert-success">{message}</div>}

        <div className="card" style={{ background: "var(--surface-alt)", marginBottom: 18, boxShadow: "none" }}>
          <div className="card-header">
            <strong>Step 1 (Optional): Upload Your CV to Auto-Fill for Review</strong>
            {uploadedCvId && <span className="pill pill-green">CV #{uploadedCvId} Saved</span>}
          </div>
          <div className="form-grid">
            <div className="field">
              <label>CV File (PDF, DOCX, or TXT)</label>
              <input
                type="file"
                accept=".pdf,.docx,.txt"
                onChange={(e) => setCvFile(e.target.files?.[0] || null)}
              />
            </div>
            <div className="field">
              <label>Target Role Focus for This CV</label>
              <input
                list="onboarding-role-presets"
                value={cvRoleFocus}
                onChange={(e) => setCvRoleFocus(e.target.value)}
                placeholder="Full-Stack Developer, Python Developer, or Django Developer"
              />
              <RoleCategoryDatalist id="onboarding-role-presets" />
            </div>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={extracting || !cvFile}
            onClick={() => void handleExtractFromCv()}
          >
            {extracting ? "Extracting CV Info..." : "Upload & Extract Into Form"}
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-grid">
            <div className="field">
              <label>Full Name *</label>
              <input required value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>
            <div className="field">
              <label>Profession / Primary Role *</label>
              <input
                required
                value={profession}
                onChange={(e) => setProfession(e.target.value)}
                placeholder="e.g., Junior Full-Stack Developer"
              />
            </div>
            <div className="field">
              <label>Phone</label>
              <input value={phone} onChange={(e) => setPhone(e.target.value)} />
            </div>
            <div className="field">
              <label>Location</label>
              <input value={location} onChange={(e) => setLocation(e.target.value)} />
            </div>
            <div className="field">
              <label>Work Preference</label>
              <select value={workPref} onChange={(e) => setWorkPref(e.target.value)}>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">Onsite</option>
                <option value="any">Any</option>
              </select>
            </div>
            <div className="field">
              <label>Salary Expectation</label>
              <input
                value={salaryExpectation}
                onChange={(e) => setSalaryExpectation(e.target.value)}
                placeholder="e.g., Negotiable / $60k"
              />
            </div>
            <div className="field">
              <label>Paid Experience (Years)</label>
              <input
                type="number"
                step="0.5"
                min="0"
                value={expYears}
                onChange={(e) => setExpYears(e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <label>Professional Summary</label>
            <textarea
              rows={3}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Summarize your real background, projects, and strengths..."
            />
          </div>

          <div className="field">
            <label>Verified Technical &amp; Domain Skills (comma-separated)</label>
            <input
              value={skillsText}
              onChange={(e) => setSkillsText(e.target.value)}
              placeholder="Python, TypeScript, React, Next.js, FastAPI, PostgreSQL"
            />
          </div>

          <div className="field">
            <label>Desired Roles (comma-separated)</label>
            <input
              value={desiredRolesText}
              onChange={(e) => setDesiredRolesText(e.target.value)}
              placeholder="Full-Stack Developer, Python Backend Developer"
            />
          </div>

          <div className="form-grid">
            <div className="field">
              <label>GitHub Username</label>
              <input value={githubUsername} onChange={(e) => setGithubUsername(e.target.value)} />
            </div>
            <div className="field">
              <label>Portfolio Website</label>
              <input value={portfolioUrl} onChange={(e) => setPortfolioUrl(e.target.value)} />
            </div>
            <div className="field">
              <label>LinkedIn URL</label>
              <input value={linkedinUrl} onChange={(e) => setLinkedinUrl(e.target.value)} />
            </div>
          </div>

          <ProfileSectionsEditor
            education={educationList}
            onChangeEducation={setEducationList}
            certifications={certificationsList}
            onChangeCertifications={setCertificationsList}
            experience={experienceList}
            onChangeExperience={setExperienceList}
            projects={projectsList}
            onChangeProjects={setProjectsList}
          />

          <div className="row-actions" style={{ justifyContent: "space-between", marginTop: 12 }}>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Saving Reusable Profile..." : "Confirm & Save Profile"}
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => router.push("/dashboard")}
            >
              Skip for now
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
