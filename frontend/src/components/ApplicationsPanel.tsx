"use client";

import React, { useMemo, useState } from "react";
import { IconCheck, IconDownload, IconExternal, IconFileText, IconSparkles } from "@/components/Icons";
import { api, downloadProtectedFile } from "@/lib/api";
import type { ApplicationRecord, CVDocument } from "@/lib/types";

interface ApplicationsPanelProps {
  mode?: "list" | "tracker";
  applications: ApplicationRecord[];
  cvs: CVDocument[];
  onRefresh: () => Promise<void>;
  onNotice: (msg: string) => void;
  onError: (msg: string) => void;
}

const PIPELINE_STEPS = [
  "discovered",
  "matched",
  "ready_to_apply",
  "pending_approval",
  "submitted",
  "assessment",
  "interviewing",
  "offer",
] as const;

const STATUS_LABELS: Record<string, string> = {
  all: "All",
  discovered: "Discovered",
  matched: "Matched",
  ready_to_apply: "Ready to Apply",
  pending_approval: "Pending Approval",
  approved: "Approved",
  submitted: "Applied",
  assessment: "Assessment",
  interviewing: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};

function statusBadgeClass(status: string): string {
  if (status === "submitted" || status === "offer" || status === "approved") return "pill-green";
  if (status === "pending_approval") return "pill-amber";
  if (status === "rejected" || status === "withdrawn") return "pill-red";
  return "pill-blue";
}

export function ApplicationsPanel({
  mode = "list",
  applications,
  cvs,
  onRefresh,
  onNotice,
  onError,
}: ApplicationsPanelProps) {
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftCvMd, setDraftCvMd] = useState("");
  const [draftCover, setDraftCover] = useState("");
  const [busy, setBusy] = useState(false);

  const counts = useMemo(() => {
    const map: Record<string, number> = { all: applications.length };
    for (const app of applications) {
      map[app.status] = (map[app.status] || 0) + 1;
    }
    return map;
  }, [applications]);

  const filtered = useMemo(() => {
    if (statusFilter === "all") return applications;
    return applications.filter((a) => a.status === statusFilter);
  }, [applications, statusFilter]);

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
      onNotice(`Saved & approved application #${appId}. Ready to submit or export PDF.`);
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
      onNotice(`Updated application #${appId} status to "${STATUS_LABELS[status] || status}".`);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Status update failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {mode === "tracker" && (
        <div className="stats-grid">
          <div className="stat-card">
            <div className="stat-label">Total Tracked</div>
            <div className="stat-value">{counts.all || 0}</div>
            <div className="stat-sub">All saved &amp; active roles</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Pending / Ready</div>
            <div className="stat-value">
              {(counts.pending_approval || 0) + (counts.approved || 0)}
            </div>
            <div className="stat-sub">
              {counts.pending_approval || 0} awaiting approval
            </div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Applied</div>
            <div className="stat-value">{counts.submitted || 0}</div>
            <div className="stat-sub">Submitted applications</div>
          </div>
          <div className="stat-card">
            <div className="stat-label">Interviews</div>
            <div className="stat-value">{counts.interviewing || 0}</div>
            <div className="stat-sub">{counts.offer || 0} offer(s)</div>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-header" style={{ marginBottom: 10 }}>
          <div>
            <h2 className="card-title">
              {mode === "tracker" ? "Application Pipeline Tracker" : "My Applications & Tailored PDFs"}
            </h2>
            <p className="muted" style={{ margin: "3px 0 0" }}>
              Track status progression, review grounded documents, update stages, and export ATS PDFs.
            </p>
          </div>
        </div>
        <div className="tab-strip" style={{ marginBottom: 0 }}>
          {(["all", "ready_to_apply", "pending_approval", "approved", "submitted", "assessment", "interviewing", "offer", "rejected"] as const).map(
            (st) => (
              <button
                key={st}
                type="button"
                className={`tab-chip ${statusFilter === st ? "active" : ""}`}
                onClick={() => setStatusFilter(st)}
              >
                {STATUS_LABELS[st]} ({counts[st] || 0})
              </button>
            )
          )}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="card empty-state">
          <strong>No applications in this view</strong>
          <p className="muted" style={{ margin: 0 }}>
            Tailor a resume from Discover Jobs or Resume Tailoring to create your first grounded application.
          </p>
        </div>
      ) : (
        filtered.map((app) => {
          const stepIndex = PIPELINE_STEPS.indexOf(app.status as (typeof PIPELINE_STEPS)[number]);
          return (
            <div key={app.id} className="card card-interactive">
              <div className="card-header">
                <div>
                  <h3 style={{ fontSize: 16.5, fontWeight: 700 }}>
                    {app.job?.title || `Application #${app.id}`}{" "}
                    <span className="muted" style={{ fontWeight: 500 }}>
                      @ {app.job?.company || "Company"}
                    </span>
                  </h3>
                  <div className="topbar-meta" style={{ marginTop: 4 }}>
                    <span>
                      CV: {app.selected_cv ? `${app.selected_cv.title} (v${app.selected_cv.version_number})` : "Profile KB"}
                    </span>
                    {app.job?.source && <span>&bull; Source: {app.job.source}</span>}
                    <span>&bull; Created: {new Date(app.created_at).toLocaleDateString()}</span>
                    {app.submitted_at && (
                      <span>&bull; Applied: {new Date(app.submitted_at).toLocaleDateString()}</span>
                    )}
                    {app.deadline_at && (
                      <span>&bull; Deadline: {new Date(app.deadline_at).toLocaleDateString()}</span>
                    )}
                    {app.job?.source_url && (
                      <a
                        href={app.job.source_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ display: "inline-flex", alignItems: "center", gap: 4, fontWeight: 600 }}
                      >
                        Application URL <IconExternal size={12} />
                      </a>
                    )}
                  </div>
                </div>
                <div className="row-actions">
                  {app.grounded_facts_used && (
                    <span
                      className={`pill ${
                        app.grounded_facts_used.grounded !== false ? "pill-green" : "pill-amber"
                      }`}
                    >
                      {app.grounded_facts_used.grounded !== false ? (
                        <>
                          <IconCheck size={12} /> Grounded
                        </>
                      ) : (
                        "Check Warnings"
                      )}
                    </span>
                  )}
                  <span className={`pill ${statusBadgeClass(app.status)}`}>
                    {STATUS_LABELS[app.status] || app.status}
                  </span>
                </div>
              </div>

              <div className="timeline" aria-label="Application status timeline">
                {PIPELINE_STEPS.map((st, idx) => {
                  const isCurrent = app.status === st;
                  const isReached = stepIndex >= idx;
                  return (
                    <span
                      key={st}
                      className={`timeline-step ${
                        isCurrent ? "current" : isReached ? "reached" : ""
                      }`}
                    >
                      {STATUS_LABELS[st]}
                    </span>
                  );
                })}
                {(app.status === "rejected" || app.status === "withdrawn") && (
                  <span className="pill pill-red">{STATUS_LABELS[app.status]}</span>
                )}
              </div>

              {app.cv_selection_reason && (
                <p className="muted" style={{ margin: "6px 0 12px", fontSize: 12.8 }}>
                  <strong>CV Rationale:</strong> {app.cv_selection_reason}
                </p>
              )}

              <div className="row-actions">
                <button
                  className="btn btn-primary btn-sm"
                  onClick={() =>
                    void downloadProtectedFile(
                      `/api/applications/${app.id}/download-cv-pdf`,
                      `Application_${app.id}_ATS_CV.pdf`
                    )
                  }
                >
                  <IconDownload size={14} /> ATS CV (PDF)
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() =>
                    void downloadProtectedFile(
                      `/api/applications/${app.id}/download-cover-letter-pdf`,
                      `Application_${app.id}_CoverLetter.pdf`
                    )
                  }
                >
                  <IconDownload size={14} /> Cover Letter (PDF)
                </button>
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={() =>
                    editingId === app.id ? setEditingId(null) : openEditor(app)
                  }
                >
                  <IconFileText size={14} />
                  {editingId === app.id ? "Close Editor" : "Edit Docs"}
                </button>
                {!app.approved_by_user && (
                  <button
                    className="btn btn-success btn-sm"
                    disabled={busy}
                    onClick={() => openEditor(app)}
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
                    Mark Submitted
                  </button>
                )}
                {app.job_id > 0 && app.status !== "submitted" && app.job?.source !== "sample" && (
                  <button
                    className="btn btn-secondary btn-sm"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        const res = await api.runAutoApplyJob(app.job_id, false);
                        await onRefresh();
                        onNotice(
                          res.submitted && res.verified
                            ? `Verified submission for application #${app.id}!`
                            : `Auto-Apply (${res.mode}): ${res.reason || res.status}`
                        );
                      } catch (err) {
                        onError(err instanceof Error ? err.message : "Auto-Apply failed.");
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <IconSparkles size={13} /> Run Auto-Apply
                  </button>
                )}
                <select
                  className="input-inline"
                  style={{ width: "auto", padding: "5px 10px", fontSize: 12.5 }}
                  value={app.status}
                  onChange={(e) => void handleStatusChange(app.id, e.target.value)}
                >
                  <option value="discovered">Discovered</option>
                  <option value="matched">Matched</option>
                  <option value="ready_to_apply">Ready to Apply</option>
                  <option value="pending_approval">Pending Approval</option>
                  <option value="approved">Approved</option>
                  <option value="submitted">Applied / Submitted</option>
                  <option value="assessment">Assessment</option>
                  <option value="interviewing">Interview</option>
                  <option value="offer">Offer</option>
                  <option value="rejected">Rejected</option>
                  <option value="withdrawn">Withdrawn</option>
                </select>
              </div>

              {editingId === app.id && (
                <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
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
                  <div className="split-editor">
                    <div className="field">
                      <label>Customized CV Content (Markdown)</label>
                      <textarea
                        rows={10}
                        className="mono-editor"
                        value={draftCvMd}
                        onChange={(e) => setDraftCvMd(e.target.value)}
                      />
                    </div>
                    <div className="field">
                      <label>Customized Cover Letter</label>
                      <textarea
                        rows={10}
                        value={draftCover}
                        onChange={(e) => setDraftCover(e.target.value)}
                      />
                    </div>
                  </div>
                  <button
                    className="btn btn-success"
                    disabled={busy}
                    onClick={() => void handleSaveAndApprove(app.id)}
                  >
                    <IconCheck size={15} /> Save Edits &amp; Approve Application
                  </button>
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}
