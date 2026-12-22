"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  IconArrowRight,
  IconCheck,
  IconFileText,
  IconMail,
  IconShield,
  IconSparkles,
} from "@/components/Icons";
import { useAuth } from "@/context/AuthContext";

export default function HomePage() {
  const { user, profile, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!loading && user) {
      if (profile && !profile.onboarding_completed) {
        router.replace("/onboarding");
      } else {
        router.replace("/dashboard");
      }
    }
  }, [loading, user, profile, router]);

  return (
    <div className="landing-shell">
      <header className="landing-nav">
        <div className="brand-row" style={{ marginBottom: 0 }}>
          <div className="brand-badge">CP</div>
          <div>
            <div style={{ fontWeight: 800, fontSize: 16, letterSpacing: "-0.02em" }}>
              CareerPilot AI
            </div>
            <div style={{ fontSize: 11.5, color: "var(--muted)" }}>
              Personal AI Career Operating System
            </div>
          </div>
        </div>
        <div className="row-actions">
          <Link href="/login" className="btn btn-secondary btn-sm">
            Sign In
          </Link>
          <Link href="/register" className="btn btn-primary btn-sm">
            Get Started <IconArrowRight size={14} />
          </Link>
        </div>
      </header>

      <section className="landing-hero">
        <div>
          <div className="landing-eyebrow">
            <IconSparkles size={14} />
            Zero-Fabrication Multi-Agent Career OS
          </div>
          <h1 className="landing-title">
            Your Personal AI Career Operating System
          </h1>
          <p className="muted" style={{ fontSize: 16, lineHeight: 1.65, maxWidth: 560, margin: "0 0 24px" }}>
            Upload your CV once. CareerPilot AI maintains your verified career profile, scores
            remote and full-stack opportunities, tailors ATS-friendly PDF resumes and cover
            letters for every job, tracks recruiter emails, and coordinates interviews—always with
            your approval before anything is sent.
          </p>
          <div className="row-actions">
            <Link href="/register" className="btn btn-primary">
              Create Free Workspace <IconArrowRight size={15} />
            </Link>
            <Link href="/login" className="btn btn-secondary">
              Sign In to Existing Account
            </Link>
          </div>
          <div className="row-actions" style={{ marginTop: 18, gap: 16, fontSize: 12.5, color: "var(--muted)" }}>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <IconCheck size={14} /> Isolated per-user workspace
            </span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <IconCheck size={14} /> Local Ollama AI ready
            </span>
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <IconCheck size={14} /> Strict approval gates
            </span>
          </div>
        </div>

        <div className="landing-preview">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <span style={{ fontSize: 12.5, fontWeight: 700, color: "#e2e8f0" }}>
              CareerPilot Agent Pipeline
            </span>
            <span className="nav-badge nav-badge-emerald">Approval-Gated</span>
          </div>
          <div className="landing-preview-row">
            <span>1. One-Time CV Extraction</span>
            <span style={{ color: "#6ee7b7", fontWeight: 600 }}>Verified KB</span>
          </div>
          <div className="landing-preview-row">
            <span>2. Explainable Match Scoring</span>
            <span style={{ color: "#93c5fd", fontWeight: 600 }}>Skills + Gaps</span>
          </div>
          <div className="landing-preview-row">
            <span>3. Role-Specific ATS Resume &amp; Letter</span>
            <span style={{ color: "#c4b5fd", fontWeight: 600 }}>PDF Export</span>
          </div>
          <div className="landing-preview-row">
            <span>4. Recruiter Email &amp; Calendar Sync</span>
            <span style={{ color: "#fcd34d", fontWeight: 600 }}>Human Review</span>
          </div>
        </div>
      </section>

      <section className="feature-grid">
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="quick-tile-icon" style={{ marginBottom: 12 }}>
            <IconSparkles size={17} />
          </div>
          <h3 style={{ fontSize: 15.5, marginBottom: 6 }}>Explainable AI Matching</h3>
          <p className="muted" style={{ margin: 0 }}>
            Compare every job description against your confirmed skills, projects, and role
            preferences—with missing requirements clearly flagged.
          </p>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="quick-tile-icon" style={{ marginBottom: 12 }}>
            <IconFileText size={17} />
          </div>
          <h3 style={{ fontSize: 15.5, marginBottom: 6 }}>Tailored ATS Resumes &amp; Letters</h3>
          <p className="muted" style={{ margin: 0 }}>
            Prioritize relevant verified projects per role, edit documents side by side, and export
            clean single-column ATS PDFs without touching originals.
          </p>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="quick-tile-icon" style={{ marginBottom: 12 }}>
            <IconMail size={17} />
          </div>
          <h3 style={{ fontSize: 15.5, marginBottom: 6 }}>Recruiter Inbox &amp; Follow-Ups</h3>
          <p className="muted" style={{ margin: 0 }}>
            Classify interview invites, assessments, and CV requests via encrypted Gmail OAuth,
            prepare grounded draft replies, and schedule conflict-free slots.
          </p>
        </div>
        <div className="card" style={{ marginBottom: 0 }}>
          <div className="quick-tile-icon" style={{ marginBottom: 12 }}>
            <IconShield size={17} />
          </div>
          <h3 style={{ fontSize: 15.5, marginBottom: 6 }}>Zero-Fabrication Guardrails</h3>
          <p className="muted" style={{ margin: 0 }}>
            Never invents paid employment, credentials, or missing technologies. Every generated
            application draft is verified and waits for your approval.
          </p>
        </div>
      </section>
    </div>
  );
}
