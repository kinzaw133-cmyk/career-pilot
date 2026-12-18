"use client";

import React, { useState } from "react";
import { api, downloadProtectedFile } from "@/lib/api";
import type { ApplicationRecord, CVDocument } from "@/lib/types";

interface ApplicationsPanelProps {
  applications: ApplicationRecord[];
  cvs: CVDocument[];
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

export function ApplicationsPanel({
  applications,
  cvs,
  onRefresh,
  onNotice,
  onError,
}: ApplicationsPanelProps) {
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftCvMd, setDraftCvMd] = useState("");
  const [draftCover, setDraftCover] = useState("");
  const [busy, setBusy] = useState(false);

  const openEditor = (app: ApplicationRecord) => {
    setEditingId(app.id);
    setDraftCvMd(app.customized_cv_markdown || "");
    setDraftCover(app.cover_letter || "");
  };

  const handleSaveAndApprove = async (appId: number) => {
    setBusy(true);
    try {
      await api.approveApplication(appId, {
        customized_cv_markdown: draftCvMd,
        cover_letter: draftCover,
      });
      setEditingId(null);
      await onRefresh();
      onNotice(`Saved & approved application #${appId}. You may now submit or download PDFs.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Failed approving application.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async (appId: number) => {
    setBusy(true);
    try {
      await api.submitApplication(appId, false);
      await onRefresh();
      onNotice(`Submitted application #${appId}.`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Submission blocked by safety rules.");
    } finally {
      setBusy(false);
    }
  };

  const handleStatusChange = async (appId: number, status: string) => {
    setBusy(true);
    try {
      await api.updateApplicationStatus(appId, status);
      await onRefresh();
      onNotice(`Updated application #${appId} status to "${status}".`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Status update failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {applications.length === 0 ? (
        <div className="card">
          <p className="muted" style={{ margin: 0 }}>
            No applications yet. Draft a customized CV and cover letter from the Jobs tab.
          </p>
        </div>
      ) : (
        applications.map((app) => (
          <div key={app.id} className="card">
            <div className="card-header">
              <div>
                <h3 style={{ margin: 0, fontSize: 17 }}>
                  {app.job?.title || `Application #${app.id}`}{" "}
                  <span className="muted">@ {app.job?.company || "Company"}</span>
                </h3>
                <div className="muted" style={{ marginTop: 2 }}>
                  CV: {app.selected_cv?.title || "Profile KB"} &bull; Approved:{" "}
                  {app.approved_by_user ? "Yes" : "Pending Your Approval"}
                  {app.deadline_at && ` • Deadline: ${new Date(app.deadline_at).toLocaleDateString()}`}
                </div>
              </div>
              <div className="row-actions">
                {app.grounded_facts_used && (
                  <span
                    className={`pill ${
                      app.grounded_facts_used.grounded !== false ? "pill-green" : "pill-amber"
                    }`}
                  >
                    {app.grounded_facts_used.grounded !== false ? "Grounded ✓" : "Check Warnings"}
                  </span>
                )}
                <span
                  className={`pill ${
                    app.status === "submitted" || app.status === "offer"
                      ? "pill-green"
                      : app.status === "pending_approval"
                      ? "pill-amber"
                      : app.status === "rejected" || app.status === "withdrawn"
                      ? "pill-red"
                      : "pill-blue"
                  }`}
                >
                  {app.status}
                </span>
              </div>
            </div>

            {app.cv_selection_reason && (
              <p className="muted" style={{ margin: "0 0 10px" }}>
                <strong>CV Rationale:</strong> {app.cv_selection_reason}
              </p>
            )}

            <div className="row-actions" style={{ marginBottom: 10 }}>
              <button
                className="btn btn-primary btn-sm"
                onClick={() =>
                  void downloadProtectedFile(
                    `/api/applications/${app.id}/download-cv-pdf`,
                    `Application_${app.id}_ATS_CV.pdf`
                  )
                }
              >
                Download ATS CV (PDF)
              </button>
              <button
                className="btn btn-primary btn-sm"
                onClick={() =>
                  void downloadProtectedFile(
                    `/api/applications/${app.id}/download-cover-letter-pdf`,
                    `Application_${app.id}_CoverLetter.pdf`
                  )
                }
              >
                Download Cover Letter (PDF)
              </button>
              <button
                className="btn btn-secondary btn-sm"
                onClick={() =>
                  editingId === app.id ? setEditingId(null) : openEditor(app)
                }
              >
                {editingId === app.id ? "Close Editor" : "Review / Edit Docs"}
              </button>
              {!app.approved_by_user && (
                <button
                  className="btn btn-success btn-sm"
                  disabled={busy}
                  onClick={() => {
                    openEditor(app);
                  }}
                >
                  Review &amp; Approve
                </button>
              )}
              {app.approved_by_user && app.status === "approved" && (
                <button
                  className="btn btn-success btn-sm"
                  disabled={busy}
                  onClick={() => void handleSubmit(app.id)}
                >
                  Submit Application
                </button>
              )}
              <select
                value={app.status}
                onChange={(e) => void handleStatusChange(app.id, e.target.value)}
                style={{ padding: "6px 10px", borderRadius: 6, border: "1px solid var(--border)" }}
              >
                <option value="pending_approval">pending_approval</option>
                <option value="approved">approved</option>
                <option value="submitted">submitted</option>
                <option value="interviewing">interviewing</option>
                <option value="offer">offer</option>
                <option value="rejected">rejected</option>
                <option value="withdrawn">withdrawn</option>
              </select>
            </div>

            {editingId === app.id && (
              <div style={{ paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                {cvs.length > 0 && (
                  <div className="field">
                    <label>Attach Base CV Version</label>
                    <select
                      value={app.selected_cv_id || ""}
                      onChange={async (e) => {
                        const val = Number(e.target.value);
                        if (val) {
                          await api.selectApplicationCV(app.id, val);
                          await onRefresh();
                        }
                      }}
                    >
                      <option value="">Profile Knowledge Base only</option>
                      {cvs.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.title} (v{c.version_number})
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <div className="field">
                  <label>Customized CV Content (Markdown)</label>
                  <textarea
                    rows={8}
                    value={draftCvMd}
                    onChange={(e) => setDraftCvMd(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>Customized Cover Letter</label>
                  <textarea
                    rows={6}
                    value={draftCover}
                    onChange={(e) => setDraftCover(e.target.value)}
                  />
                </div>
                <button
                  className="btn btn-success"
                  disabled={busy}
                  onClick={() => void handleSaveAndApprove(app.id)}
                >
                  Save Edits &amp; Approve Application
                </button>
              </div>
            )}
          </div>
        ))
      )}
    </div>
  );
}
