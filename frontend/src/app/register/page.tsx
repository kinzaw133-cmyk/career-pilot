"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { normalizeGithubUsername } from "@/lib/api";

export default function RegisterPage() {
  const { register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profession, setProfession] = useState("");
  const [location, setLocation] = useState("");
  const [workPreference, setWorkPreference] = useState("remote");
  const [salaryExpectation, setSalaryExpectation] = useState("");
  const [experienceYears, setExperienceYears] = useState("1");
  const [desiredRoles, setDesiredRoles] = useState("");
  const [skillsText, setSkillsText] = useState("");
  const [githubUsername, setGithubUsername] = useState("");
  const [portfolioUrl, setPortfolioUrl] = useState("");
  const [linkedinUrl, setLinkedinUrl] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const skills = skillsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const roles = desiredRoles
        .split(",")
        .map((r) => r.trim())
        .filter(Boolean);

      await register({
        full_name: fullName,
        email,
        password,
        profession,
        location,
        work_preference: workPreference,
        salary_expectation: salaryExpectation,
        experience_years: Number(experienceYears) || 0,
        desired_roles: roles,
        skills,
        github_username: normalizeGithubUsername(githubUsername),
        portfolio_url: portfolioUrl,
        linkedin_url: linkedinUrl,
      });
      router.push("/onboarding");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card wide">
        <div className="brand-row">
          <div className="brand-badge">CP</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 22 }}>Create Your CareerPilot AI Account</h1>
            <p className="muted" style={{ margin: 0 }}>
              Set up your private workspace &amp; career preferences once
            </p>
          </div>
        </div>

        {error && (
          <div className="alert alert-error">
            <div>{error}</div>
            {(error.toLowerCase().includes("already registered") ||
              error.toLowerCase().includes("already exists")) && (
              <div style={{ marginTop: 8 }}>
                <Link
                  href="/login"
                  style={{ color: "inherit", fontWeight: 700, textDecoration: "underline" }}
                >
                  Already registered? Sign in here &rarr;
                </Link>
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="fullName">Full Name *</label>
              <input
                id="fullName"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="e.g., Ayesha Khan"
              />
            </div>
            <div className="field">
              <label htmlFor="email">Email Address *</label>
              <input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>
            <div className="field">
              <label htmlFor="password">Password (min 8 chars) *</label>
              <input
                id="password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="profession">Current Profession / Title</label>
              <input
                id="profession"
                value={profession}
                onChange={(e) => setProfession(e.target.value)}
                placeholder="e.g., Full-Stack Developer"
              />
            </div>
            <div className="field">
              <label htmlFor="location">Location</label>
              <input
                id="location"
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g., Karachi / Remote"
              />
            </div>
            <div className="field">
              <label htmlFor="workPref">Work Mode Preference</label>
              <select
                id="workPref"
                value={workPreference}
                onChange={(e) => setWorkPreference(e.target.value)}
              >
                <option value="remote">Remote Only</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">Onsite</option>
                <option value="any">Any (Remote / Hybrid / Onsite)</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="salary">Salary Expectation</label>
              <input
                id="salary"
                value={salaryExpectation}
                onChange={(e) => setSalaryExpectation(e.target.value)}
                placeholder="e.g., $60k-$80k or Negotiable"
              />
            </div>
            <div className="field">
              <label htmlFor="expYears">Years of Experience</label>
              <input
                id="expYears"
                type="number"
                step="0.5"
                min="0"
                value={experienceYears}
                onChange={(e) => setExperienceYears(e.target.value)}
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="roles">Desired Job Roles (comma-separated)</label>
            <input
              id="roles"
              value={desiredRoles}
              onChange={(e) => setDesiredRoles(e.target.value)}
              placeholder="e.g., Junior Python Developer, Next.js Developer"
            />
          </div>

          <div className="field">
            <label htmlFor="skills">Core Technical Skills (comma-separated)</label>
            <input
              id="skills"
              value={skillsText}
              onChange={(e) => setSkillsText(e.target.value)}
              placeholder="e.g., Python, FastAPI, TypeScript, React, PostgreSQL"
            />
          </div>

          <div className="form-grid">
            <div className="field">
              <label htmlFor="github">GitHub Username</label>
              <input
                id="github"
                value={githubUsername}
                onChange={(e) => setGithubUsername(e.target.value)}
                placeholder="username"
              />
            </div>
            <div className="field">
              <label htmlFor="portfolio">Portfolio Website URL</label>
              <input
                id="portfolio"
                value={portfolioUrl}
                onChange={(e) => setPortfolioUrl(e.target.value)}
                placeholder="https://yourportfolio.dev"
              />
            </div>
          </div>

          <div className="field">
            <label htmlFor="linkedin">LinkedIn Profile URL</label>
            <input
              id="linkedin"
              value={linkedinUrl}
              onChange={(e) => setLinkedinUrl(e.target.value)}
              placeholder="https://linkedin.com/in/yourhandle"
            />
          </div>

          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? "Creating account..." : "Create Account & Continue"}
          </button>
        </form>

        <p className="muted" style={{ marginTop: 16 }}>
          Already have an account? <Link href="/login">Sign in here</Link>
        </p>
      </div>
    </div>
  );
}
