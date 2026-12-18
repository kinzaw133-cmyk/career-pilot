"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";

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
  const [educationDegree, setEducationDegree] = useState("");
  const [educationSchool, setEducationSchool] = useState("");
  const [educationYear, setEducationYear] = useState("");
  const [githubUsername, setGithubUsername] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [extractedEducation, setExtractedEducation] = useState<Array<Record<string, unknown>> | null>(null);
  const [extractedCerts, setExtractedCerts] = useState<Array<Record<string, unknown>> | null>(null);
  const [extractedExp, setExtractedExp] = useState<Array<Record<string, unknown>> | null>(null);
  const [extractedProjects, setExtractedProjects] = useState<Array<Record<string, unknown>> | null>(null);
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
      if (profile.education && profile.education.length > 0) {
        const edu = profile.education[0];
        setEducationDegree(String(edu.degree || ""));
        setEducationSchool(String(edu.institution || ""));
        setEducationYear(String(edu.graduation_year || ""));
      }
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
      if (ext.education && ext.education.length > 0) {
        setExtractedEducation(ext.education);
        setEducationDegree(String(ext.education[0].degree || ""));
        setEducationSchool(String(ext.education[0].institution || ""));
        setEducationYear(String(ext.education[0].graduation_year || ""));
      }
      setExtractedCerts(ext.certifications || []);
      setExtractedExp(ext.experience || []);
      setExtractedProjects(ext.projects || []);
      setMessage(
        `Extracted ${ext.skills.length} skills, ${ext.projects.length} projects, ${ext.education.length} education entries, and ${ext.certifications.length} certificates. Review below and click Save Profile.`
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
      const skills = skillsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const desiredRoles = desiredRolesText
        .split(",")
        .map((r) => r.trim())
        .filter(Boolean);

      const education = extractedEducation && extractedEducation.length > 0
        ? [
            {
              degree: educationDegree || String(extractedEducation[0].degree || ""),
              institution: educationSchool || String(extractedEducation[0].institution || ""),
              graduation_year: educationYear || String(extractedEducation[0].graduation_year || ""),
            },
            ...extractedEducation.slice(1),
          ]
        : educationDegree
        ? [
            {
              degree: educationDegree,
              institution: educationSchool,
              graduation_year: educationYear,
            },
          ]
        : profile?.education || [];

      if (uploadedCvId === null && cvFile) {
        const fd = new FormData();
        fd.append("file", cvFile);
        fd.append("role_focus", cvRoleFocus || profession || "General");
        fd.append("is_default", "true");
        const up = await api.uploadCV(fd);
        setUploadedCvId(up.id);
      }

      const updated = await api.completeOnboarding({
        full_name: fullName,
        profession,
        headline: profession,
        phone,
        summary,
        location,
        work_preference: workPref,
        salary_expectation: salaryExpectation,
        experience_years: Number(expYears) || 0,
        skills,
        desired_roles: desiredRoles,
        education,
        certifications: extractedCerts ?? profile?.certifications ?? [],
        experience: extractedExp ?? profile?.experience ?? [],
        projects: extractedProjects ?? profile?.projects ?? [],
        github_username: githubUsername,
        portfolio_url: portfolioUrl,
        links: {
          ...(profile?.links || {}),
          linkedin: linkedinUrl,
          github: githubUsername ? `https://github.com/${githubUsername}` : "",
          portfolio: portfolioUrl,
        },
        preferences: {
          ...(profile?.preferences || {}),
          remote_only: workPref === "remote",
          target_roles: desiredRoles,
        },
      });
      setProfile(updated);

      if (githubUsername) {
        try {
          await api.syncGitHub(githubUsername);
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
        <div className="brand-row">
          <div className="brand-badge">CP</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 22 }}>One-Time CV Upload &amp; Reusable Profile</h1>
            <p className="muted" style={{ margin: 0 }}>
              Upload your CV once, review extracted facts, and CareerPilot tailors every future job CV without re-uploading
            </p>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {message && <div className="alert alert-success">{message}</div>}

        <div className="card" style={{ background: "#f8fafc", marginBottom: 16 }}>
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
              <input value={cvRoleFocus} onChange={(e) => setCvRoleFocus(e.target.value)} />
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
              <label>Highest Degree / Program</label>
              <input
                value={educationDegree}
                onChange={(e) => setEducationDegree(e.target.value)}
                placeholder="e.g., BS Computer Science"
              />
            </div>
            <div className="field">
              <label>University / Institution</label>
              <input
                value={educationSchool}
                onChange={(e) => setEducationSchool(e.target.value)}
                placeholder="Institution name"
              />
            </div>
            <div className="field">
              <label>Graduation Year</label>
              <input
                value={educationYear}
                onChange={(e) => setEducationYear(e.target.value)}
                placeholder="e.g., 2028"
              />
            </div>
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

          {extractedProjects && extractedProjects.length > 0 && (
            <div className="alert alert-info">
              <strong>Verified Projects Extracted ({extractedProjects.length}):</strong>{" "}
              {extractedProjects.map((p) => String(p.name || "")).filter(Boolean).join(", ")}
              {extractedCerts && extractedCerts.length > 0 && (
                <span>
                  {" "}
                  &bull; <strong>Certificates ({extractedCerts.length}):</strong>{" "}
                  {extractedCerts.map((c) => String(c.name || "")).filter(Boolean).join(", ")}
                </span>
              )}
            </div>
          )}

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
