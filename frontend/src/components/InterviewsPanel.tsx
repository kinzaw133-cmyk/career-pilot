"use client";

import React, { useEffect, useState } from "react";
import { IconCalendar, IconCheck, IconExternal, IconSparkles } from "@/components/Icons";
import { api } from "@/lib/api";
import type { FollowUpRecord, InterviewRecord, JobWithDetails } from "@/lib/types";

interface InterviewsPanelProps {
  interviews: InterviewRecord[];
  followups: FollowUpRecord[];
  matchedJobs?: JobWithDetails[];
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function InterviewsPanel({
  interviews,
  followups,
  matchedJobs = [],
  onRefresh,
  onNotice,
  onError,
}: InterviewsPanelProps) {
  const [slots, setSlots] = useState<Array<{ label: string; start: string; end: string }>>([]);
  const [availSource, setAvailSource] = useState("");
  const [selectedJobId, setSelectedJobId] = useState<string>(
    matchedJobs[0] ? String(matchedJobs[0].job.id) : ""
  );
  const [prepKit, setPrepKit] = useState<Awaited<ReturnType<typeof api.getInterviewPrep>> | null>(null);
  const [showSuggested, setShowSuggested] = useState<Record<string, boolean>>({});
  const [mockDrafts, setMockDrafts] = useState<Record<string, string>>({});
  const [feedbackMap, setFeedbackMap] = useState<
    Record<string, { score: number; strengths: string[]; improvements: string[] }>
  >({});
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!selectedJobId && matchedJobs[0]) {
      setSelectedJobId(String(matchedJobs[0].job.id));
    }
  }, [matchedJobs, selectedJobId]);

  const loadPrepKit = async (jobId: number) => {
    setBusy(true);
    try {
      const kit = await api.getInterviewPrep(jobId);
      setPrepKit(kit);
      setFeedbackMap({});
      onNotice(`Loaded ${kit.questions.length} grounded interview questions for ${kit.job_title}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not generate interview prep kit.");
    } finally {
      setBusy(false);
    }
  };

  const evaluateAnswer = async (q: { id: string; question: string }) => {
    if (!prepKit) return;
    const text = (mockDrafts[q.id] || "").trim();
    if (!text) {
      onError("Type your practice answer first before evaluating.");
      return;
    }
    setBusy(true);
    try {
      const fb = await api.evaluateMockAnswer(prepKit.job_id, q.id, q.question, text);
      setFeedbackMap((prev) => ({ ...prev, [q.id]: fb }));
      setPrepKit({
        ...prepKit,
        practiced_ids: fb.practiced_ids,
        progress_pct: Math.round((fb.practiced_ids.length / Math.max(prepKit.questions.length, 1)) * 100),
      });
      onNotice(`Mock practice scored ${fb.score}/100 and saved to prep progress.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not evaluate mock answer.");
    } finally {
      setBusy(false);
    }
  };

  const checkAvailability = async () => {
    setBusy(true);
    try {
      const res = await api.getAvailability();
      setSlots(res.slots || []);
      setAvailSource(res.source || "calendar");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not check availability.");
    } finally {
      setBusy(false);
    }
  };

  const scanFollowups = async () => {
    setBusy(true);
    try {
      await api.scanFollowUps();
      await onRefresh();
      onNotice("Scanned submitted applications for follow-up reminders.");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Follow-up scan failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <IconCalendar size={18} /> Interview Calendar &amp; Open Availability
            </h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              Checks Google Calendar FreeBusy and scheduled CareerPilot interviews before proposing slots.
            </p>
          </div>
          <button
            className="btn btn-primary btn-sm"
            disabled={busy}
            onClick={() => void checkAvailability()}
          >
            Check Open Slots
          </button>
        </div>
        {slots.length > 0 && (
          <div>
            <div className="muted" style={{ marginBottom: 8, fontSize: 12.5 }}>
              Available slots ({availSource}):
            </div>
            <div className="skill-tags">
              {slots.map((s, i) => (
                <span key={i} className="pill pill-green">
                  <IconCheck size={12} /> {s.label}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <IconSparkles size={18} /> Interview Intelligence &amp; Mock Practice
            </h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              Grounded technical &amp; behavioral questions, suggested answers, mock feedback, and tracked prep progress.
            </p>
          </div>
          {prepKit && (
            <span className="pill pill-blue">
              Prep Progress: {prepKit.progress_pct}% ({prepKit.practiced_ids.length}/{prepKit.questions.length})
            </span>
          )}
        </div>

        {matchedJobs.length === 0 ? (
          <p className="muted" style={{ margin: 0 }}>
            Discover and analyze a job first to build a tailored interview prep kit.
          </p>
        ) : (
          <div className="row-actions" style={{ marginBottom: 14 }}>
            <select
              className="input-inline"
              style={{ flex: "1 1 280px" }}
              value={selectedJobId}
              onChange={(e) => setSelectedJobId(e.target.value)}
            >
              {matchedJobs.map(({ job, analysis }) => (
                <option key={job.id} value={String(job.id)}>
                  {job.title} — {job.company}
                  {analysis ? ` (${analysis.compatibility_score}%)` : ""}
                </option>
              ))}
            </select>
            <button
              className="btn btn-primary btn-sm"
              disabled={busy || !selectedJobId}
              onClick={() => void loadPrepKit(Number(selectedJobId))}
            >
              Generate Prep Kit
            </button>
          </div>
        )}

        {prepKit && (
          <div style={{ display: "grid", gap: 12 }}>
            <div className="progress-track progress-track-light">
              <div
                className="progress-fill progress-fill-indigo"
                style={{ width: `${prepKit.progress_pct}%` }}
              />
            </div>

            {prepKit.questions.map((q) => {
              const practiced = prepKit.practiced_ids.includes(q.id);
              const fb = feedbackMap[q.id];
              return (
                <div
                  key={q.id}
                  style={{
                    padding: 14,
                    borderRadius: 10,
                    border: "1px solid var(--border)",
                    background: "var(--surface-alt)",
                  }}
                >
                  <div className="card-header" style={{ marginBottom: 8 }}>
                    <div className="row-actions">
                      <span className="pill pill-blue">{q.category}</span>
                      {practiced && (
                        <span className="pill pill-green">
                          <IconCheck size={12} /> Practiced
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() =>
                        setShowSuggested((prev) => ({ ...prev, [q.id]: !prev[q.id] }))
                      }
                    >
                      {showSuggested[q.id] ? "Hide Suggested Answer" : "Show Suggested Answer"}
                    </button>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 8 }}>
                    {q.question}
                  </div>
                  {showSuggested[q.id] && (
                    <div
                      className="alert alert-info"
                      style={{ marginBottom: 10, fontSize: 13 }}
                    >
                      <strong>Grounded Sample Answer:</strong> {q.suggested_answer}
                    </div>
                  )}
                  <textarea
                    rows={3}
                    className="input-inline"
                    placeholder="Practice your answer here (mention verified projects, actions, and results)..."
                    value={mockDrafts[q.id] || ""}
                    onChange={(e) =>
                      setMockDrafts((prev) => ({ ...prev, [q.id]: e.target.value }))
                    }
                  />
                  <div className="row-actions" style={{ marginTop: 8 }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={busy}
                      onClick={() => void evaluateAnswer(q)}
                    >
                      Evaluate Mock Answer
                    </button>
                  </div>
                  {fb && (
                    <div className="alert alert-success" style={{ marginTop: 10, marginBottom: 0, fontSize: 12.8 }}>
                      <strong>Score: {fb.score}/100</strong>
                      {fb.strengths.length > 0 && (
                        <div>Strengths: {fb.strengths.join(" • ")}</div>
                      )}
                      {fb.improvements.length > 0 && (
                        <div>Improve: {fb.improvements.join(" • ")}</div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="dashboard-split">
        <div className="card" style={{ marginBottom: 0 }}>
          <h2 className="card-title" style={{ marginBottom: 12 }}>
            Scheduled Interviews ({interviews.length})
          </h2>
          {interviews.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>No interviews scheduled yet.</p>
          ) : (
            interviews.map((iv) => (
              <div key={iv.id} className="list-row" style={{ alignItems: "flex-start" }}>
                <div>
                  <strong>{iv.title}</strong>
                  <div className="muted" style={{ fontSize: 12.5 }}>
                    {iv.interviewer_name} ({iv.interviewer_email || "No email"}) &bull;{" "}
                    {iv.scheduled_start
                      ? new Date(iv.scheduled_start).toLocaleString()
                      : "Time proposed"}
                  </div>
                  {iv.meeting_link && (
                    <a
                      href={iv.meeting_link}
                      target="_blank"
                      rel="noreferrer"
                      style={{ fontSize: 12.5, display: "inline-flex", alignItems: "center", gap: 4, marginTop: 4 }}
                    >
                      Join Meeting <IconExternal size={12} />
                    </a>
                  )}
                </div>
                <span className={`pill ${iv.status === "scheduled" ? "pill-green" : "pill-amber"}`}>
                  {iv.status}
                </span>
              </div>
            ))
          )}
        </div>

        <div className="card" style={{ marginBottom: 0 }}>
          <div className="card-header">
            <h2 className="card-title">Follow-Up Reminders ({followups.length})</h2>
            <button
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => void scanFollowups()}
            >
              Scan Pending
            </button>
          </div>
          {followups.length === 0 ? (
            <p className="muted" style={{ margin: 0 }}>No pending follow-ups.</p>
          ) : (
            followups.map((fu) => (
              <div
                key={fu.id}
                style={{ padding: "12px 0", borderBottom: "1px solid var(--border)" }}
              >
                <div className="card-header" style={{ marginBottom: 6 }}>
                  <div>
                    <strong style={{ fontSize: 14 }}>{fu.subject}</strong>
                    <div className="muted" style={{ fontSize: 12 }}>
                      {fu.days_since_activity} days since last contact
                    </div>
                  </div>
                  <span className={`pill ${fu.status === "sent" ? "pill-green" : "pill-amber"}`}>
                    {fu.status.replace(/_/g, " ")}
                  </span>
                </div>
                <p style={{ fontSize: 13, margin: "0 0 8px", color: "var(--text-secondary)" }}>
                  {fu.draft_message}
                </p>
                {fu.status === "pending_approval" && (
                  <button
                    className="btn btn-success btn-sm"
                    disabled={busy}
                    onClick={async () => {
                      await api.approveSendFollowUp(fu.id);
                      await onRefresh();
                      onNotice(`Approved & sent follow-up #${fu.id}.`);
                    }}
                  >
                    Approve &amp; Send Follow-Up
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
