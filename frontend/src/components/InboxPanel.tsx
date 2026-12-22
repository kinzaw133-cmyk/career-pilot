"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import type { EmailNotification, RecruiterMessage } from "@/lib/types";

interface InboxPanelProps {
  messages: RecruiterMessage[];
  notifications: EmailNotification[];
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function InboxPanel({
  messages,
  notifications,
  onRefresh,
  onNotice,
  onError,
}: InboxPanelProps) {
  const [replyEdits, setReplyEdits] = useState<Record<number, string>>({});
  const [showIngest, setShowIngest] = useState(false);
  const [senderName, setSenderName] = useState("");
  const [senderEmail, setSenderEmail] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [categoryTab, setCategoryTab] = useState<string>("all");
  const [busy, setBusy] = useState(false);

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const CATEGORY_TABS = [
    { id: "all", label: "All" },
    { id: "interview_invite", label: "Interviews" },
    { id: "recruiter_inquiry", label: "Recruiter Messages" },
    { id: "application_confirmation", label: "Application Updates" },
    { id: "technical_assessment", label: "Assessments" },
    { id: "rejection", label: "Rejections" },
    { id: "job_offer", label: "Offers" },
    { id: "follow_up_needed", label: "Follow-ups" },
  ];

  const filteredMessages = messages.filter((msg) => {
    if (categoryTab === "all") return true;
    if (categoryTab === "recruiter_inquiry") {
      return msg.classification === "recruiter_inquiry" || msg.classification === "cv_portfolio_request";
    }
    return msg.classification === categoryTab;
  });

  const handleSync = async () => {
    setBusy(true);
    try {
      const res = await api.syncInbox();
      await onRefresh();
      onNotice(`Inbox sync completed (${res.mode}). ${res.note || ""}`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Inbox sync failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.ingestMessage({
        sender_name: senderName,
        sender_email: senderEmail,
        subject,
        body,
        auto_draft: true,
      });
      setSenderName("");
      setSenderEmail("");
      setSubject("");
      setBody("");
      setShowIngest(false);
      await onRefresh();
      onNotice("Message classified and grounded draft reply prepared (awaiting approval).");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Message ingest failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveSend = async (msg: RecruiterMessage) => {
    setBusy(true);
    try {
      const edited = replyEdits[msg.id] ?? msg.draft_reply;
      await api.approveSendMessage(msg.id, edited);
      await onRefresh();
      onNotice(`Approved & sent reply to ${msg.sender_email}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed sending reply.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmSlot = async (
    msgId: number,
    slot: { start?: string; end?: string; label?: string }
  ) => {
    if (!slot.start || !slot.end) return;
    setBusy(true);
    try {
      await api.confirmInterviewFromMessage(msgId, slot.start, slot.end, true);
      await onRefresh();
      onNotice(`Confirmed interview slot: ${slot.label || slot.start}`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not confirm slot (check calendar conflicts).");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {unreadCount > 0 && (
        <div className="alert alert-warning" style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <span>
            <strong>{unreadCount}</strong> unread important recruiter alert(s).
          </span>
          <button
            className="btn btn-secondary btn-sm"
            onClick={async () => {
              await api.markAllNotificationsRead();
              await onRefresh();
            }}
          >
            Mark All Read
          </button>
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">AI Career Assistant &amp; Recruiter Inbox</h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              AI detects interviews, offers, assessments, &amp; CV requests and drafts human-approved replies.
            </p>
          </div>
          <div className="row-actions">
            <button className="btn btn-primary btn-sm" disabled={busy} onClick={() => void handleSync()}>
              Sync Gmail Inbox
            </button>
            <button className="btn btn-secondary btn-sm" onClick={() => setShowIngest(!showIngest)}>
              {showIngest ? "Cancel" : "+ Analyze New Email"}
            </button>
          </div>
        </div>

        {showIngest && (
          <form onSubmit={handleIngest} style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
            <div className="form-grid">
              <div className="field">
                <label>Recruiter Name</label>
                <input value={senderName} onChange={(e) => setSenderName(e.target.value)} />
              </div>
              <div className="field">
                <label>Recruiter Email *</label>
                <input required type="email" value={senderEmail} onChange={(e) => setSenderEmail(e.target.value)} />
              </div>
            </div>
            <div className="field">
              <label>Subject *</label>
              <input required value={subject} onChange={(e) => setSubject(e.target.value)} />
            </div>
            <div className="field">
              <label>Email Body *</label>
              <textarea required rows={3} value={body} onChange={(e) => setBody(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
              Classify &amp; Draft Reply
            </button>
          </form>
        )}
      </div>

      <div className="tab-strip">
        {CATEGORY_TABS.map((ct) => {
          const count =
            ct.id === "all"
              ? messages.length
              : messages.filter((m) =>
                  ct.id === "recruiter_inquiry"
                    ? m.classification === "recruiter_inquiry" || m.classification === "cv_portfolio_request"
                    : m.classification === ct.id
                ).length;
          return (
            <button
              key={ct.id}
              type="button"
              className={`tab-chip ${categoryTab === ct.id ? "active" : ""}`}
              onClick={() => setCategoryTab(ct.id)}
            >
              {ct.label} ({count})
            </button>
          );
        })}
      </div>

      {filteredMessages.length === 0 ? (
        <div className="card empty-state">
          <strong>No emails in this category</strong>
          <p className="muted" style={{ margin: 0 }}>
            Connect Gmail in Settings or click &ldquo;Analyze New Email&rdquo; to test AI classification and reply drafting.
          </p>
        </div>
      ) : (
        filteredMessages.map((msg) => {
          const draftValue = replyEdits[msg.id] ?? msg.draft_reply;
          return (
            <div key={msg.id} className="card">
              <div className="card-header">
                <div>
                  <strong>{msg.subject}</strong>
                  <div className="muted">
                    From: {msg.sender_name || msg.sender_email} &lt;{msg.sender_email}&gt;
                  </div>
                </div>
                <div className="row-actions">
                  <span className="pill pill-blue">{msg.classification}</span>
                  <span
                    className={`pill ${
                      msg.urgency === "urgent"
                        ? "pill-red"
                        : msg.urgency === "high"
                        ? "pill-amber"
                        : "pill-gray"
                    }`}
                  >
                    {msg.urgency}
                  </span>
                  <span className={`pill ${msg.status === "sent" ? "pill-green" : "pill-gray"}`}>
                    {msg.status}
                  </span>
                </div>
              </div>

              <p style={{ whiteSpace: "pre-wrap", background: "var(--surface-alt)", border: "1px solid var(--border)", padding: 14, borderRadius: 10, fontSize: 13.5 }}>
                {msg.body}
              </p>

              {msg.attached_cv && (
                <div className="muted" style={{ marginBottom: 8 }}>
                  Recommended Attachment: <strong>{msg.attached_cv.title}</strong>
                </div>
              )}

              {msg.proposed_slots && msg.proposed_slots.length > 0 && msg.application_id && (
                <div style={{ marginBottom: 10 }}>
                  <strong style={{ fontSize: 13 }}>Calendar Interview Slots Available:</strong>
                  <div className="row-actions" style={{ marginTop: 6 }}>
                    {msg.proposed_slots.map((slot, idx) => (
                      <button
                        key={idx}
                        className="btn btn-secondary btn-sm"
                        disabled={busy}
                        onClick={() => void handleConfirmSlot(msg.id, slot)}
                      >
                        Confirm: {slot.label || slot.start}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {msg.is_job_related && msg.status !== "sent" && msg.status !== "ignored" && (
                <div>
                  <div className="field">
                    <label>Editable AI Draft Reply (Requires Your Approval Before Sending)</label>
                    <textarea
                      rows={5}
                      value={draftValue}
                      onChange={(e) =>
                        setReplyEdits((prev) => ({ ...prev, [msg.id]: e.target.value }))
                      }
                    />
                  </div>
                  <div className="row-actions">
                    <button
                      className="btn btn-success btn-sm"
                      disabled={busy}
                      onClick={() => void handleApproveSend(msg)}
                    >
                      Approve &amp; Send Reply
                    </button>
                    <button
                      className="btn btn-danger btn-sm"
                      disabled={busy}
                      onClick={async () => {
                        await api.dismissMessage(msg.id);
                        await onRefresh();
                      }}
                    >
                      Ignore
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
