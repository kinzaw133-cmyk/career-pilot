"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await login(email, password);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = () => {
    setEmail("kinzaw133@gmail.com");
    setPassword("CareerPilotDemo123!");
  };

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="brand-row">
          <div className="brand-badge">CP</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 22 }}>Sign In to CareerPilot AI</h1>
            <p className="muted" style={{ margin: 0 }}>
              Access your private career dashboard and AI agents
            </p>
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="email">Email Address</label>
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
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Your password"
            />
          </div>

          <div className="row-actions" style={{ justifyContent: "space-between", marginTop: 18 }}>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign In"}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={fillDemo}>
              Use Seeded Demo Account
            </button>
          </div>
        </form>

        <p className="muted" style={{ marginTop: 18 }}>
          New to CareerPilot AI? <Link href="/register">Create a private account</Link>
        </p>
      </div>
    </div>
  );
}
