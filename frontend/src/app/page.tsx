"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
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
    <div className="auth-shell">
      <div className="auth-card wide">
        <div className="brand-row">
          <div className="brand-badge">CP</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 24 }}>CareerPilot AI</h1>
            <p className="muted" style={{ margin: 0 }}>
              Multi-User Personalized AI Career & Application Platform
            </p>
          </div>
        </div>

        <p style={{ marginTop: 12 }}>
          Create your isolated career workspace, upload your CVs once, connect GitHub and Gmail
          OAuth securely, and receive personalized job match scores, tailored PDF CVs &amp; cover
          letters, recruiter email drafts, and interview calendar coordination—always with your
          explicit approval before anything is sent.
        </p>

        <div className="stats-grid" style={{ marginTop: 20 }}>
          <div className="stat-card">
            <div className="stat-label">Personalized AI</div>
            <div style={{ fontWeight: 600, marginTop: 6 }}>
              Job Discovery &amp; Match Scoring
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Grounded PDFs</div>
            <div style={{ fontWeight: 600, marginTop: 6 }}>
              Tailored CV &amp; Cover Letters
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Human-in-the-Loop</div>
            <div style={{ fontWeight: 600, marginTop: 6 }}>
              Approval-Gated Gmail &amp; Calendar
            </div>
          </div>
        </div>

        <div className="row-actions" style={{ marginTop: 12 }}>
          <Link href="/register" className="btn btn-primary">
            Create Free Account
          </Link>
          <Link href="/login" className="btn btn-secondary">
            Sign In to Workspace
          </Link>
        </div>
      </div>
    </div>
  );
}
