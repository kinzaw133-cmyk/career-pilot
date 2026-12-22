"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ProfileSectionsEditor,
  type EditableRecord,
} from "@/components/ProfileSectionsEditor";
import { useAuth } from "@/context/AuthContext";
import { api, normalizeGithubUsername } from "@/lib/api";
import type { AutomationRule, GoogleOAuthStatus } from "@/lib/types";

function SettingsContent() {
  const { user, profile, loading, setProfile, logout } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();

  const [oauth, setOauth] = useState<GoogleOAuthStatus | null>(null);
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [fullName, setFullName] = useState("");
  const [profession, setProfession] = useState("");
  const [location, setLocation] = useState("");
  const [workPref, setWorkPref] = useState("remote");
  const [salaryExpectation, setSalaryExpectation] = useState("");
  const [expYears, setExpYears] = useState("0");
  const [skillsText, setSkillsText] = useState("");
  const [desiredRolesText, setDesiredRolesText] = useState("");
  const [githubUsername, setGithubUsername] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [summary, setSummary] = useState("");
  const [educationList, setEducationList] = useState<EditableRecord[]>([]);
  const [certificationsList, setCertificationsList] = useState<EditableRecord[]>([]);
  const [experienceList, setExperienceList] = useState<EditableRecord[]>([]);
  const [projectsList, setProjectsList] = useState<EditableRecord[]>([]);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  useEffect(() => {
    const oauthConnected = searchParams.get("google_oauth");
    const oauthError = searchParams.get("google_oauth_error");
    if (oauthConnected === "connected") {
      setNotice("Google Gmail & Calendar OAuth connected securely!");
    } else if (oauthError) {
      setError(`Google OAuth error: ${oauthError}`);
    }
  }, [searchParams]);

  useEffect(() => {
    if (profile) {
      setFullName(profile.full_name || "");
      setProfession(profile.profession || profile.headline || "");
      setLocation(profile.location || "");
      setWorkPref(profile.work_preference || "remote");
      setSalaryExpectation(profile.salary_expectation || "");
      setExpYears(String(profile.experience_years ?? 0));
      setSkillsText((profile.skills || []).join(", "));
      setDesiredRolesText((profile.desired_roles || []).join(", "));
      setGithubUsername(profile.github_username || "");
      setPortfolioUrl(profile.portfolio_url || "");
      setLinkedinUrl(profile.links?.linkedin || "");
      setSummary(profile.summary || "");
      setEducationList(profile.education || []);
      setCertificationsList(profile.certifications || []);
      setExperienceList(profile.experience || []);
      setProjectsList(profile.projects || []);
    }
  }, [profile]);

  const loadSettingsData = async () => {
    try {
      const [oauthRes, rulesRes] = await Promise.all([
        api.getGoogleOAuthStatus(),
        api.listRules(),
      ]);
      setOauth(oauthRes);
      setRules(rulesRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed loading settings");
    }
  };

  useEffect(() => {
    if (user) {
      void loadSettingsData();
    }
  }, [user]);

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const updated = await api.updateProfile({
        full_name: fullName,
        profession,
        headline: profession,
        location,
        work_preference: workPref,
        salary_expectation: salaryExpectation,
        experience_years: Number(expYears) || 0,
        skills: skillsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        desired_roles: desiredRolesText
          .split(",")
          .map((r) => r.trim())
          .filter(Boolean),
        education: educationList.filter(
          (edu) => String(edu.degree || "").trim() || String(edu.institution || "").trim()
        ),
        certifications: certificationsList.filter((c) => String(c.name || "").trim()),
        experience: experienceList.filter(
          (ex) => String(ex.title || "").trim() || String(ex.organization || "").trim()
        ),
        projects: projectsList.filter((p) => String(p.name || "").trim()),
        github_username: normalizeGithubUsername(githubUsername),
        portfolio_url: portfolioUrl,
        summary,
        links: {
          ...(profile?.links || {}),
          linkedin: linkedinUrl,
          portfolio: portfolioUrl,
          github: normalizeGithubUsername(githubUsername)
            ? `https://github.com/${normalizeGithubUsername(githubUsername)}`
            : "",
        },
        onboarding_completed: true,
      });
      setProfile(updated);
      setNotice("Profile & preferences updated cleanly.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Update failed.");
    }
  };

  const connectGoogle = async () => {
    setError("");
    try {
      const res = await api.getGoogleAuthorizeUrl();
      window.location.href = res.authorization_url;
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Google OAuth client credentials file missing on backend."
      );
    }
  };

  const disconnectGoogle = async () => {
    setError("");
    await api.disconnectGoogleOAuth();
    setNotice("Google account disconnected and encrypted tokens removed.");
    await loadSettingsData();
  };

  const toggleRule = async (rule: AutomationRule) => {
    await api.updateRule(rule.rule_name, { enabled: !rule.enabled });
    await loadSettingsData();
  };

  if (loading || !user) {
    return <div className="main-area">Loading settings...</div>;
  }

  return (
    <div className="main-area">
      <div className="topbar">
        <div>
          <h1 className="topbar-title">Account, Google OAuth &amp; Profile Settings</h1>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            Signed in as <strong>{user.email}</strong>
          </p>
        </div>
        <div className="row-actions">
          <Link href="/dashboard" className="btn btn-secondary">
            Back to Dashboard
          </Link>
          <button
            className="btn btn-danger btn-sm"
            onClick={() => {
              logout();
              router.push("/login");
            }}
          >
            Sign Out
          </button>
        </div>
      </div>

      {notice && <div className="alert alert-success">{notice}</div>}
      {error && <div className="alert alert-error">{error}</div>}

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Google Workspace OAuth 2.0 (Gmail &amp; Calendar)</h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              Your OAuth tokens are encrypted per-user with Fernet AES before database storage.
            </p>
          </div>
          {oauth?.connected ? (
            <span className="pill pill-green">Connected: {oauth.account_email || "Google"}</span>
          ) : (
            <span className="pill pill-amber">Not Connected</span>
          )}
        </div>
        <div className="row-actions">
          {oauth?.connected ? (
            <button className="btn btn-danger" onClick={disconnectGoogle}>
              Disconnect Google Account
            </button>
          ) : (
            <button className="btn btn-primary" onClick={connectGoogle}>
              Connect Gmail &amp; Google Calendar (OAuth 2.0)
            </button>
          )}
          {!oauth?.oauth_client_configured && (
            <span className="muted">
              Requires `credentials/google_credentials.json` on the backend server.
            </span>
          )}
        </div>
      </div>

      <div className="card">
        <h2 className="card-title" style={{ marginBottom: 14 }}>Career Profile &amp; Preferences</h2>
        <form onSubmit={saveProfile}>
          <div className="form-grid">
            <div className="field">
              <label>Full Name</label>
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>
            <div className="field">
              <label>Profession / Title</label>
              <input value={profession} onChange={(e) => setProfession(e.target.value)} />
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
            <div className="field">
              <label>GitHub Username</label>
              <input value={githubUsername} onChange={(e) => setGithubUsername(e.target.value)} />
            </div>
            <div className="field">
              <label>Portfolio URL</label>
              <input value={portfolioUrl} onChange={(e) => setPortfolioUrl(e.target.value)} />
            </div>
            <div className="field">
              <label>LinkedIn URL</label>
              <input value={linkedinUrl} onChange={(e) => setLinkedinUrl(e.target.value)} />
            </div>
          </div>

          <div className="field">
            <label>Skills (comma-separated)</label>
            <input value={skillsText} onChange={(e) => setSkillsText(e.target.value)} />
          </div>
          <div className="field">
            <label>Desired Roles (comma-separated)</label>
            <input value={desiredRolesText} onChange={(e) => setDesiredRolesText(e.target.value)} />
          </div>
          <div className="field">
            <label>Summary</label>
            <textarea rows={3} value={summary} onChange={(e) => setSummary(e.target.value)} />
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
          <button type="submit" className="btn btn-primary">
            Save Profile Changes
          </button>
        </form>
      </div>

      <div className="card">
        <h2 className="card-title" style={{ marginBottom: 10 }}>Safety &amp; Automation Governance Rules</h2>
        {rules.map((r) => (
          <div
            key={r.id}
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              padding: "10px 0",
              borderBottom: "1px solid var(--border)",
            }}
          >
            <div>
              <strong>{r.rule_name}</strong>
              <div className="muted">{r.description}</div>
              <div className="muted">
                Approval required: {r.require_approval ? "Yes (Protected)" : "Optional"}
              </div>
            </div>
            <button
              className={`btn btn-sm ${r.enabled ? "btn-success" : "btn-secondary"}`}
              onClick={() => void toggleRule(r)}
            >
              {r.enabled ? "Enabled" : "Disabled"}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <React.Suspense fallback={<div className="main-area">Loading settings...</div>}>
      <SettingsContent />
    </React.Suspense>
  );
}
