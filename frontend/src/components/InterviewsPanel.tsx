"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import type { FollowUpRecord, InterviewRecord } from "@/lib/types";

interface InterviewsPanelProps {
  interviews: InterviewRecord[];
  followups: FollowUpRecord[];
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function InterviewsPanel({
  interviews,
  followups,
  onRefresh,
  onNotice,
  onError,
}: InterviewsPanelProps) {
  const [slots, setSlots] = useState<Array<{ label: string; start: string; end: string }>>([]);
  const [availSource, setAvailSource] = useState("");
  const [busy, setBusy] = useState(false);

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
            <h2 style={{ margin: 0, fontSize: 18 }}>Interview Calendar &amp; Open Availability</h2>
            <p className="muted" style={{ margin: "2px 0 0" }}>
              Checks Google Calendar FreeBusy + your scheduled CareerPilot interviews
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
            <div className="muted" style={{ marginBottom: 6 }}>
              Available slots ({availSource}):
            </div>
            <div className="skill-tags">
              {slots.map((s, i) => (
                <span key={i} className="pill pill-green">
                  {s.label}
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      <div className="card">
        <h2 style={{ marginTop: 0, fontSize: 18 }}>Interviews ({interviews.length})</h2>
        {interviews.length === 0 ? (
          <p className="muted">No interviews scheduled yet.</p>
        ) : (
          interviews.map((iv) => (
            <div
              key={iv.id}
              style={{
                padding: "12px 0",
                borderBottom: "1px solid var(--border)",
              }}
            >
              <div className="card-header">
                <div>
                  <strong>{iv.title}</strong>
                  <div className="muted">
                    {iv.interviewer_name} ({iv.interviewer_email || "No email"}) &bull;{" "}
                    {iv.scheduled_start
                      ? new Date(iv.scheduled_start).toLocaleString()
                      : "Time proposed"}
                  </div>
                </div>
                <span className={`pill ${iv.status === "scheduled" ? "pill-green" : "pill-amber"}`}>
                  {iv.status}
                </span>
              </div>
              {iv.meeting_link && (
                <a href={iv.meeting_link} target="_blank" rel="noreferrer">
                  Join Meeting Link
                </a>
              )}
            </div>
          ))
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <h2 style={{ margin: 0, fontSize: 18 }}>Follow-Up Reminders ({followups.length})</h2>
          <button
            className="btn btn-secondary btn-sm"
            disabled={busy}
            onClick={() => void scanFollowups()}
          >
            Scan Pending Applications
          </button>
        </div>
        {followups.length === 0 ? (
          <p className="muted">No pending follow-ups.</p>
        ) : (
          followups.map((fu) => (
            <div
              key={fu.id}
              style={{ padding: "12px 0", borderBottom: "1px solid var(--border)" }}
            >
              <div className="card-header">
                <div>
                  <strong>{fu.subject}</strong>
                  <div className="muted">{fu.days_since_activity} days since last contact</div>
                </div>
                <span className={`pill ${fu.status === "sent" ? "pill-green" : "pill-amber"}`}>
                  {fu.status}
                </span>
              </div>
              <p style={{ fontSize: 13.5 }}>{fu.draft_message}</p>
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
  );
}
