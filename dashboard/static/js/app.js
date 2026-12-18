let dashboardData = null;
let cvListData = [];
let portfolioData = null;

function showToast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 4200);
}

function toggleElement(id) {
  const el = document.getElementById(id);
  el.style.display = el.style.display === "none" ? "block" : "none";
}

function escapeHtml(text) {
  if (text === null || text === undefined) return "";
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function getLegacyToken() {
  return window.localStorage.getItem("careerpilot_jwt_token") || "";
}

async function promptLegacySignIn() {
  const email = window.prompt("Sign in to CareerPilot AI — Email:", "kinzaw133@gmail.com");
  if (!email) return false;
  const password = window.prompt("Password:", "CareerPilotDemo123!");
  if (!password) return false;
  const loginRes = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!loginRes.ok) {
    showToast("Invalid login credentials.");
    return false;
  }
  const authData = await loginRes.json();
  window.localStorage.setItem("careerpilot_jwt_token", authData.access_token);
  showToast(`Signed in as ${authData.user?.email || email}`);
  return true;
}

async function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = getLegacyToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  let res = await fetch(url, { ...options, headers });
  if (res.status === 401 && !url.startsWith("/api/auth/")) {
    const signedIn = await promptLegacySignIn();
    if (signedIn) {
      headers.set("Authorization", `Bearer ${getLegacyToken()}`);
      res = await fetch(url, { ...options, headers });
    }
  }
  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = data?.detail || (typeof data === "string" ? data : "Request failed");
    throw new Error(detail);
  }
  return data;
}

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

async function loadHealth() {
  try {
    const h = await apiFetch("/api/health");
    const pills = [
      `<span class="pill ok">DB: ${escapeHtml(h.database.dialect)}</span>`,
      `<span class="pill ${h.integrations.ollama_reachable ? "ok" : "warn"}" title="${escapeHtml(h.integrations.ollama_error || "")}">Ollama: ${h.integrations.ollama_reachable ? escapeHtml(h.integrations.ollama_model) : escapeHtml(h.integrations.ollama_model) + " (Fallback)"}</span>`,
      `<span class="pill ${h.integrations.gmail_enabled ? "ok" : "info"}">Gmail: ${h.integrations.gmail_enabled ? "Connected" : "Local Mode"}</span>`,
      `<span class="pill ${h.integrations.google_calendar_enabled ? "ok" : "info"}">Calendar: ${h.integrations.google_calendar_enabled ? "Connected" : "Local Mode"}</span>`,
      `<span class="pill ok">Approval Gate: ${h.safety.require_application_approval ? "ON" : "Rule-based"}</span>`,
    ];
    document.getElementById("integration-pills").innerHTML = pills.join("");
  } catch (err) {
    showToast("Health check failed: " + err.message);
  }
}

async function loadDashboard() {
  try {
    const [summary, portfolio, rules, scheduler, oauth] = await Promise.all([
      apiFetch("/api/dashboard/summary"),
      apiFetch("/api/portfolio"),
      apiFetch("/api/agents/rules"),
      apiFetch("/api/agents/scheduler"),
      apiFetch("/api/messages/oauth-status"),
    ]);
    dashboardData = summary;
    portfolioData = portfolio;
    cvListData = portfolio.cvs || [];

    const prof = portfolio.profile;
    document.getElementById("candidate-subtitle").textContent =
      `${prof.full_name} • ${prof.headline} • ${prof.location}`;

    renderKPIs(summary.stats);
    renderNotifications(summary.notifications || []);
    renderOverviewTopJobs(summary.matched_jobs);
    renderActivity(summary.recent_activity);
    renderJobs();
    renderApplications(summary.recent_applications);
    renderCVsAndPortfolio(portfolio);
    renderGmailOAuthStatus(oauth);
    renderFilteredMessages();
    renderInterviews(summary.upcoming_interviews);
    renderFollowups(summary.pending_followups);
    populateProfileForm(prof);
    renderRules(rules, scheduler);
  } catch (err) {
    showToast("Error loading dashboard: " + err.message);
  }
}

function renderKPIs(s) {
  const kpis = [
    { label: "Matched Jobs", value: s.total_jobs },
    { label: "High Match (75+)", value: s.high_match_jobs },
    { label: "Avg Compatibility", value: `${s.avg_compatibility_score}%` },
    { label: "Pending App Approvals", value: s.pending_application_approvals },
    { label: "Submitted Apps", value: s.submitted_applications },
    { label: "Urgent Alerts", value: s.urgent_notifications_count || 0 },
    { label: "Pending Emails", value: s.pending_message_approvals },
    { label: "Ignored Promo/Noise", value: s.ignored_non_job_messages || 0 },
  ];
  document.getElementById("kpi-grid").innerHTML = kpis
    .map((k) => `<div class="kpi-card"><div class="kpi-label">${k.label}</div><div class="kpi-value">${k.value}</div></div>`)
    .join("");
}

function renderNotifications(notifications) {
  const unread = notifications.filter((n) => !n.is_read);
  const html = unread.length
    ? `<div class="card" style="border-color: var(--warn);">
        <div class="card-header">
          <h3>Urgent &amp; Important Recruiter Notifications (${unread.length})</h3>
          <button class="btn btn-sm" onclick="markAllNotificationsRead()">Mark All Read</button>
        </div>
        ${unread.slice(0, 5).map((n) => `
          <div class="log-item" style="display:flex; justify-content:space-between; align-items:center; gap:0.75rem;">
            <div>
              <span class="pill ${n.priority === "urgent" ? "danger" : "warn"}">${escapeHtml(n.priority)}</span>
              <strong style="margin-left:0.4rem;">${escapeHtml(n.title)}</strong>
              <div class="muted">${escapeHtml(n.summary)}</div>
            </div>
            <button class="btn btn-sm" onclick="markNotificationRead(${n.id})">Mark Read</button>
          </div>
        `).join("")}
      </div>`
    : "";
  document.getElementById("notifications-panel").innerHTML = html;
  const inboxBox = document.getElementById("inbox-notifications-box");
  if (inboxBox) inboxBox.innerHTML = html;
}

function renderGmailOAuthStatus(oauth) {
  const el = document.getElementById("gmail-oauth-badge");
  if (!el) return;
  if (oauth.connected) {
    el.innerHTML = `<span class="pill ok">Gmail OAuth 2.0 Connected: ${escapeHtml(oauth.connected_email || oauth.configured_user_email)}</span>`;
  } else {
    el.innerHTML = `OAuth 2.0 Account: <strong>${escapeHtml(oauth.configured_user_email)}</strong> • Mode: ${oauth.gmail_enabled ? "Token setup needed (scripts/google_auth_setup.py)" : "Local Simulation / Ready for OAuth"}`;
  }
}

function scoreBadge(score) {
  if (score === null || score === undefined) return `<span class="pill">Not Analyzed</span>`;
  const cls = score >= 75 ? "ok" : score >= 50 ? "warn" : "danger";
  return `<span class="pill ${cls}">${score}% Match</span>`;
}

function renderOverviewTopJobs(items) {
  const el = document.getElementById("overview-top-jobs");
  if (!items.length) {
    el.innerHTML = `<p class="muted">No jobs discovered yet. Click "Discover & Analyze Jobs" above.</p>`;
    return;
  }
  el.innerHTML = items.slice(0, 6).map(({ job, analysis }) => `
    <div class="log-item">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
        <strong>${escapeHtml(job.title)}</strong>
        ${scoreBadge(analysis?.compatibility_score)}
      </div>
      <div class="muted">${escapeHtml(job.company)} • ${escapeHtml(job.location)} • ${escapeHtml(job.source)}</div>
      ${analysis?.cv_selection_reason ? `<div class="muted" style="margin-top:0.2rem;">CV Match: ${escapeHtml(analysis.cv_selection_reason)}</div>` : ""}
    </div>
  `).join("");
}

function renderActivity(logs) {
  const el = document.getElementById("activity-feed");
  if (!logs.length) {
    el.innerHTML = `<p class="muted">No agent activity recorded yet.</p>`;
    return;
  }
  el.innerHTML = logs.slice(0, 12).map((l) => `
    <div class="log-item">
      <span class="pill ${l.status === "blocked" ? "danger" : l.status === "warning" ? "warn" : "info"}">${escapeHtml(l.agent_name)}</span>
      <span style="margin-left:0.4rem;">${escapeHtml(l.summary)}</span>
    </div>
  `).join("");
}

function renderJobs() {
  if (!dashboardData) return;
  const q = (document.getElementById("job-filter-input")?.value || "").toLowerCase();
  const items = dashboardData.matched_jobs.filter(({ job }) =>
    !q || `${job.title} ${job.company} ${(job.skills_required || []).join(" ")}`.toLowerCase().includes(q)
  );
  const el = document.getElementById("jobs-list");
  if (!items.length) {
    el.innerHTML = `<div class="card"><p class="muted">No matching jobs found.</p></div>`;
    return;
  }
  el.innerHTML = items.map(({ job, analysis, application }) => {
    const matched = (analysis?.matching_skills || []).map((s) => `<span class="chip match">${escapeHtml(s)}</span>`).join("");
    const missing = (analysis?.missing_skills || []).map((s) => `<span class="chip miss">Missing: ${escapeHtml(s)}</span>`).join("");
    const projs = (analysis?.relevant_projects || []).map((p) => `<span class="chip">${escapeHtml(p)}</span>`).join("");
    return `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>${escapeHtml(job.title)} — <span class="muted">${escapeHtml(job.company)}</span></h3>
            <div class="muted">${escapeHtml(job.location)} • ${escapeHtml(job.remote_type)} • ${escapeHtml(job.experience_level)} • Source: ${escapeHtml(job.source)}</div>
          </div>
          <div style="display:flex; gap:0.45rem; align-items:center;">
            ${scoreBadge(analysis?.compatibility_score)}
            <span class="pill">${escapeHtml(job.status)}</span>
          </div>
        </div>
        <p class="muted" style="margin-bottom:0.6rem;">${escapeHtml((job.description || "").slice(0, 320))}${(job.description || "").length > 320 ? "..." : ""}</p>
        ${analysis ? `
          <div class="chip-list">${matched}${missing}</div>
          ${projs ? `<div class="chip-list"><span class="muted">Projects:</span>${projs}</div>` : ""}
          <p class="muted" style="margin:0.45rem 0;"><strong>CV Intelligence:</strong> ${escapeHtml(analysis.cv_selection_reason || analysis.reasoning)}</p>
          ${analysis.outdated_cv_warning ? `<p class="pill warn">${escapeHtml(analysis.outdated_cv_warning)}</p>` : ""}
        ` : ""}
        <div class="action-bar" style="margin-top:0.7rem; margin-bottom:0;">
          <button class="btn btn-sm" onclick="analyzeJob(${job.id})">Re-Analyze</button>
          ${application
            ? `<span class="pill ok">Application #${application.id}: ${escapeHtml(application.status)}</span>`
            : `<button class="btn btn-sm btn-primary" onclick="prepareApplication(${job.id})">Prepare Application</button>`}
          ${job.source_url ? `<a class="btn btn-sm" href="${escapeHtml(job.source_url)}" target="_blank" rel="noopener">Open Posting</a>` : ""}
          <button class="btn btn-sm btn-danger" onclick="archiveJob(${job.id})">Archive</button>
        </div>
      </div>
    `;
  }).join("");
}

function renderApplications(apps) {
  const el = document.getElementById("applications-list");
  if (!apps.length) {
    el.innerHTML = `<div class="card"><p class="muted">No applications drafted yet. Prepare an application from the Matched Jobs tab.</p></div>`;
    return;
  }
  el.innerHTML = apps.map((app) => {
    const cvOptions = cvListData.map((cv) =>
      `<option value="${cv.id}" ${cv.id === app.selected_cv_id ? "selected" : ""}>${escapeHtml(cv.title)} (v${cv.version_number}${cv.is_latest ? "" : " - OUTDATED"})</option>`
    ).join("");
    const recProjs = (app.recommended_projects || []).map((p) =>
      `<span class="chip match">${escapeHtml(p.name)}</span>`
    ).join("");
    const links = (app.portfolio_links_included || []).map((u) =>
      `<a class="chip" href="${escapeHtml(u)}" target="_blank" rel="noopener">${escapeHtml(u)}</a>`
    ).join("");

    return `
      <div class="card">
        <div class="card-header">
          <div>
            <h3>App #${app.id}: ${escapeHtml(app.job?.title || "Job #" + app.job_id)} — <span class="muted">${escapeHtml(app.job?.company || "")}</span></h3>
            <div class="muted">${escapeHtml(app.cv_selection_reason || "")}</div>
          </div>
          <div>
            <span class="pill ${app.status === "submitted" ? "ok" : app.status === "pending_approval" ? "warn" : "info"}">${escapeHtml(app.status)}</span>
            ${app.approved_by_user ? `<span class="pill ok">Approved</span>` : `<span class="pill warn">Unapproved</span>`}
          </div>
        </div>

        <div class="form-row">
          <div>
            <label>Selected CV Attachment (Manual Override Supported)</label>
            <div style="display:flex; gap:0.5rem;">
              <select id="app-cv-select-${app.id}">${cvOptions}</select>
              <button class="btn btn-sm" onclick="overrideApplicationCV(${app.id})">Select CV</button>
            </div>
          </div>
          <div>
            <label>Recommended Projects &amp; Portfolio Links</label>
            <div class="chip-list">${recProjs}${links}</div>
          </div>
        </div>

        <div class="form-row">
          <div>
            <label>Customized Cover Letter (Editable)</label>
            <textarea id="app-cover-${app.id}">${escapeHtml(app.cover_letter)}</textarea>
          </div>
          <div>
            <label>Customized CV Summary Markdown (Editable)</label>
            <textarea id="app-cv-md-${app.id}">${escapeHtml(app.customized_cv_markdown)}</textarea>
          </div>
        </div>

        <div style="margin-bottom:0.75rem;">
          <label>Application Answers (JSON)</label>
          <textarea id="app-answers-${app.id}" style="min-height:80px; font-family:monospace;">${escapeHtml(JSON.stringify(app.application_answers || {}, null, 2))}</textarea>
        </div>

        <div class="action-bar" style="margin-bottom:0;">
          ${app.status !== "submitted" && app.status !== "withdrawn" ? `
            <button class="btn btn-sm btn-primary" onclick="approveApplication(${app.id})">Approve &amp; Save Edits</button>
            <button class="btn btn-sm btn-success" onclick="submitApplication(${app.id})">Submit Application</button>
            <button class="btn btn-sm btn-danger" onclick="rejectApplication(${app.id})">Reject</button>
          ` : `
            <button class="btn btn-sm" onclick="updateAppStatus(${app.id}, 'interviewing')">Mark Interviewing</button>
            <button class="btn btn-sm btn-success" onclick="updateAppStatus(${app.id}, 'offer')">Mark Offer</button>
            <button class="btn btn-sm btn-danger" onclick="updateAppStatus(${app.id}, 'rejected')">Mark Rejected</button>
          `}
          <button class="btn btn-sm" onclick="viewAppCommunications(${app.id})">Communication Timeline</button>
        </div>
        <div id="app-comm-timeline-${app.id}" style="margin-top:0.65rem;"></div>
      </div>
    `;
  }).join("");
}

function renderCVsAndPortfolio(portfolio) {
  const cvs = portfolio.cvs || [];
  const replaceSel = document.getElementById("cv-replace-select");
  replaceSel.innerHTML = `<option value="">-- New CV / Auto group --</option>` + cvs.map((cv) =>
    `<option value="${cv.id}">${escapeHtml(cv.title)} (v${cv.version_number})</option>`
  ).join("");

  document.getElementById("cv-list").innerHTML = cvs.map((cv) => `
    <div class="log-item">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
        <div>
          <strong>${escapeHtml(cv.title)}</strong>
          <span class="pill info">v${cv.version_number}</span>
          <span class="pill ${cv.is_latest ? "ok" : "warn"}">${cv.is_latest ? "Latest" : "Outdated"}</span>
          ${cv.is_default ? `<span class="pill ok">Default</span>` : ""}
        </div>
        <div style="display:flex; gap:0.4rem;">
          <a class="btn btn-sm" href="/api/cv/${cv.id}/download">Download Original (${escapeHtml(cv.file_format)})</a>
          <button class="btn btn-sm" onclick="setDefaultCV(${cv.id})">Set Default</button>
          <button class="btn btn-sm btn-danger" onclick="archiveCV(${cv.id})">Archive</button>
        </div>
      </div>
      <div class="muted" style="margin-top:0.25rem;">Focus: ${escapeHtml(cv.role_focus)} • File: ${escapeHtml(cv.original_filename)} • Skills: ${(cv.skills || []).slice(0, 10).map(escapeHtml).join(", ")}</div>
    </div>
  `).join("") || `<p class="muted">No CVs uploaded yet.</p>`;

  document.getElementById("portfolio-links-box").innerHTML = `
    <div class="chip-list">
      <a class="pill info" href="${escapeHtml(portfolio.portfolio_url)}" target="_blank" rel="noopener">Portfolio: ${escapeHtml(portfolio.portfolio_url)}</a>
      <a class="pill info" href="${escapeHtml(portfolio.github_profile_url)}" target="_blank" rel="noopener">GitHub: ${escapeHtml(portfolio.github_profile_url)}</a>
    </div>
  `;

  document.getElementById("github-repos-list").innerHTML = (portfolio.repositories || []).map((r) => `
    <div class="log-item">
      <div style="display:flex; justify-content:space-between;">
        <a href="${escapeHtml(r.html_url)}" target="_blank" rel="noopener"><strong>${escapeHtml(r.repo_name)}</strong></a>
        <span class="pill">${escapeHtml(r.primary_language || "Multi")}</span>
      </div>
      <div class="muted">${escapeHtml(r.description)}</div>
      ${r.homepage_url ? `<div class="muted">Live Demo: <a href="${escapeHtml(r.homepage_url)}" target="_blank" rel="noopener">${escapeHtml(r.homepage_url)}</a></div>` : ""}
    </div>
  `).join("") || `<p class="muted">No repositories cached yet. Click Sync GitHub API.</p>`;
}

function renderFilteredMessages() {
  if (!dashboardData) return;
  const cat = document.getElementById("msg-filter-category")?.value || "";
  const mode = document.getElementById("msg-filter-status")?.value || "job_related";
  let msgs = dashboardData.recent_messages || [];
  if (mode === "job_related") {
    msgs = msgs.filter((m) => m.is_job_related);
  } else if (mode === "draft_pending_approval") {
    msgs = msgs.filter((m) => m.is_job_related && m.status === "draft_pending_approval");
  } else if (mode === "sent") {
    msgs = msgs.filter((m) => m.status === "sent");
  }
  if (cat) {
    msgs = msgs.filter((m) => m.classification === cat);
  }
  renderMessages(msgs);
}

function renderMessages(msgs) {
  const el = document.getElementById("messages-list");
  if (!msgs.length) {
    el.innerHTML = `<p class="muted">No messages match the current filter.</p>`;
    return;
  }
  el.innerHTML = msgs.map((m) => {
    const slotButtons = (m.proposed_slots || []).slice(0, 3).map((s) =>
      `<button class="btn btn-sm" onclick="confirmInterviewFromMsg(${m.id}, '${escapeHtml(s.start)}', '${escapeHtml(s.end)}')">Confirm: ${escapeHtml(s.label)}</button>`
    ).join("");
    return `
      <div class="card" style="background:#0f172a;">
        <div class="card-header">
          <div>
            <strong>${escapeHtml(m.subject)}</strong>
            <div class="muted">From: ${escapeHtml(m.sender_name)} &lt;${escapeHtml(m.sender_email)}&gt;</div>
            ${m.thread_summary ? `<div class="muted">${escapeHtml(m.thread_summary)}</div>` : ""}
          </div>
          <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
            <span class="pill ${m.urgency === "urgent" ? "danger" : m.urgency === "high" ? "warn" : "info"}">${escapeHtml(m.urgency)}</span>
            <span class="pill info">${escapeHtml(m.classification)}</span>
            <span class="pill ${m.status === "sent" ? "ok" : m.status === "ignored" ? "muted" : "warn"}">${escapeHtml(m.status)}</span>
          </div>
        </div>
        <p class="muted" style="margin-bottom:0.5rem;">${escapeHtml(m.body)}</p>
        ${m.ai_reasoning ? `<div class="muted" style="margin-bottom:0.4rem;"><strong>AI Analysis:</strong> ${escapeHtml(m.ai_reasoning)} ${m.suggested_followup_days ? `(Suggested follow-up: ${m.suggested_followup_days}d)` : ""}</div>` : ""}
        ${m.attached_cv ? `<div class="pill ok" style="margin-bottom:0.5rem;">Prepared CV Attachment: ${escapeHtml(m.attached_cv.title)}</div>` : ""}
        ${(m.attached_portfolio_links || []).length ? `<div class="chip-list">${m.attached_portfolio_links.map(u => `<span class="chip">${escapeHtml(u)}</span>`).join("")}</div>` : ""}
        ${slotButtons ? `<div class="action-bar" style="margin:0.45rem 0;">${slotButtons}</div>` : ""}
        ${m.is_job_related ? `
          <label>Editable Reply Draft</label>
          <textarea id="msg-reply-${m.id}">${escapeHtml(m.draft_reply)}</textarea>
          <div class="action-bar" style="margin-top:0.55rem; margin-bottom:0;">
            <button class="btn btn-sm" onclick="viewMessageThread(${m.id})">View Thread</button>
            ${m.status !== "sent" && m.status !== "ignored" ? `
              <button class="btn btn-sm" onclick="redraftMessage(${m.id})">AI Re-Draft</button>
              <button class="btn btn-sm btn-success" onclick="approveSendMessage(${m.id})">Approve &amp; Send</button>
              <button class="btn btn-sm btn-danger" onclick="dismissMessage(${m.id})">Dismiss</button>
            ` : `<span class="muted">Completed (${escapeHtml(m.status)}${m.auto_sent ? " - routine auto" : ""})</span>`}
          </div>
        ` : `<div class="muted">Ignored as non-job/promotional: ${escapeHtml(m.relevance_reason)}</div>`}
      </div>
    `;
  }).join("");
}

function renderInterviews(items) {
  const el = document.getElementById("interviews-list");
  if (!items.length) {
    el.innerHTML = `<p class="muted">No interviews scheduled or proposed yet.</p>`;
    return;
  }
  el.innerHTML = items.map((iv) => `
    <div class="log-item">
      <div style="display:flex; justify-content:space-between;">
        <strong>${escapeHtml(iv.title)}</strong>
        <span class="pill ${iv.status === "scheduled" ? "ok" : "warn"}">${escapeHtml(iv.status)}</span>
      </div>
      <div class="muted">${iv.scheduled_start ? new Date(iv.scheduled_start).toLocaleString() : "Slots proposed (" + (iv.proposed_slots || []).length + ")"} • ${escapeHtml(iv.timezone)}</div>
    </div>
  `).join("");
}

function renderFollowups(items) {
  const el = document.getElementById("followups-list");
  if (!items.length) {
    el.innerHTML = `<div class="card"><p class="muted">No pending follow-up reminders.</p></div>`;
    return;
  }
  el.innerHTML = items.map((fu) => `
    <div class="card">
      <div class="card-header">
        <div>
          <h3>${escapeHtml(fu.subject)}</h3>
          <div class="muted">Application #${fu.application_id} • ${fu.days_since_activity} days since last activity</div>
        </div>
        <span class="pill ${fu.status === "sent" ? "ok" : "warn"}">${escapeHtml(fu.status)}</span>
      </div>
      <textarea id="fu-msg-${fu.id}">${escapeHtml(fu.draft_message)}</textarea>
      <div class="action-bar" style="margin-top:0.6rem; margin-bottom:0;">
        ${fu.status === "pending_approval" ? `
          <button class="btn btn-sm btn-success" onclick="approveSendFollowup(${fu.id})">Approve &amp; Send Follow-up</button>
          <button class="btn btn-sm btn-danger" onclick="dismissFollowup(${fu.id})">Dismiss</button>
        ` : ""}
      </div>
    </div>
  `).join("");
}

function populateProfileForm(p) {
  document.getElementById("pf-name").value = p.full_name || "";
  document.getElementById("pf-headline").value = p.headline || "";
  document.getElementById("pf-email").value = p.email || "";
  document.getElementById("pf-phone").value = p.phone || "";
  document.getElementById("pf-location").value = p.location || "";
  document.getElementById("pf-github").value = p.github_username || "";
  document.getElementById("pf-portfolio").value = p.portfolio_url || "";
  document.getElementById("pf-summary").value = p.summary || "";
  document.getElementById("pf-skills").value = (p.skills || []).join(", ");
  document.getElementById("pf-projects").value = JSON.stringify(p.projects || [], null, 2);
  document.getElementById("pf-meta-json").value = JSON.stringify(
    {
      education: p.education || [],
      certifications: p.certifications || [],
      experience: p.experience || [],
      preferences: p.preferences || {},
    },
    null,
    2
  );
}

function renderRules(rules, scheduler) {
  document.getElementById("rules-list").innerHTML = rules.map((r) => `
    <div class="log-item">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <strong>${escapeHtml(r.rule_name)}</strong>
        <button class="btn btn-sm ${r.enabled ? "btn-success" : ""}" onclick="toggleRule('${escapeHtml(r.rule_name)}', ${!r.enabled})">
          ${r.enabled ? "Enabled" : "Disabled"}
        </button>
      </div>
      <div class="muted">${escapeHtml(r.description)}</div>
      <div class="muted">Approval required: ${r.require_approval ? "YES" : "NO"} • Min Score: ${r.min_compatibility_score}% • Daily Cap: ${r.max_daily_actions}</div>
    </div>
  `).join("");

  document.getElementById("scheduler-status-box").innerHTML =
    `Running: <strong>${scheduler.running}</strong> • Jobs registered: ${(scheduler.jobs || []).length}`;
}

async function runOrchestration(workflow) {
  try {
    showToast(`Running LangGraph workflow: ${workflow}...`);
    const res = await apiFetch("/api/agents/orchestrate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ workflow }),
    });
    showToast(`Completed ${workflow} (${res.steps_completed.join(" → ")})`);
    await loadDashboard();
  } catch (err) {
    showToast("Orchestration failed: " + err.message);
  }
}

async function triggerDiscover() {
  try {
    const query = document.getElementById("discover-query").value;
    const sources = document.getElementById("discover-sources").value.split(",").map((s) => s.trim()).filter(Boolean);
    const res = await apiFetch("/api/jobs/discover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, sources, auto_analyze: true }),
    });
    showToast(`Discovered ${res.discovered_new} new jobs; analyzed ${res.analyzed_count}.`);
    await loadDashboard();
  } catch (err) {
    showToast("Discovery failed: " + err.message);
  }
}

async function submitManualJob() {
  try {
    const payload = {
      title: document.getElementById("mj-title").value,
      company: document.getElementById("mj-company").value,
      location: document.getElementById("mj-location").value,
      description: document.getElementById("mj-desc").value,
      skills_required: document.getElementById("mj-skills").value.split(",").map((s) => s.trim()).filter(Boolean),
    };
    const created = await apiFetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    await apiFetch(`/api/jobs/${created.job.id}/analyze`, { method: "POST" });
    showToast("Job added and analyzed!");
    await loadDashboard();
  } catch (err) {
    showToast("Add job failed: " + err.message);
  }
}

async function analyzeJob(id) {
  await apiFetch(`/api/jobs/${id}/analyze`, { method: "POST" });
  showToast(`Job #${id} analyzed.`);
  await loadDashboard();
}

async function prepareApplication(jobId) {
  try {
    await apiFetch("/api/applications/prepare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: jobId }),
    });
    showToast(`Application draft prepared for job #${jobId} (pending approval).`);
    await loadDashboard();
  } catch (err) {
    showToast(err.message);
  }
}

async function archiveJob(id) {
  await apiFetch(`/api/jobs/${id}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status: "archived" }),
  });
  await loadDashboard();
}

async function overrideApplicationCV(appId) {
  const cvId = Number(document.getElementById(`app-cv-select-${appId}`).value);
  await apiFetch(`/api/applications/${appId}/select-cv`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cv_id: cvId }),
  });
  showToast(`Updated CV attachment for application #${appId}.`);
  await loadDashboard();
}

async function approveApplication(appId) {
  try {
    const answers = JSON.parse(document.getElementById(`app-answers-${appId}`).value || "{}");
    await apiFetch(`/api/applications/${appId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        cover_letter: document.getElementById(`app-cover-${appId}`).value,
        customized_cv_markdown: document.getElementById(`app-cv-md-${appId}`).value,
        application_answers: answers,
        selected_cv_id: Number(document.getElementById(`app-cv-select-${appId}`).value),
      }),
    });
    showToast(`Application #${appId} approved and edits saved!`);
    await loadDashboard();
  } catch (err) {
    showToast("Approval failed: " + err.message);
  }
}

async function submitApplication(appId) {
  try {
    await apiFetch(`/api/applications/${appId}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acknowledge_outdated_cv: false }),
    });
    showToast(`Application #${appId} submitted!`);
    await loadDashboard();
  } catch (err) {
    showToast("Submission blocked: " + err.message);
  }
}

async function rejectApplication(appId) {
  await apiFetch(`/api/applications/${appId}/reject`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason: "Withdrawn via dashboard" }),
  });
  await loadDashboard();
}

async function updateAppStatus(appId, status) {
  await apiFetch(`/api/applications/${appId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  await loadDashboard();
}

async function uploadCV(event) {
  event.preventDefault();
  try {
    const fileInput = document.getElementById("cv-file");
    const form = new FormData();
    form.append("file", fileInput.files[0]);
    const title = document.getElementById("cv-title").value.trim();
    if (title) form.append("title", title);
    form.append("role_focus", document.getElementById("cv-role-focus").value.trim());
    form.append("is_default", document.getElementById("cv-is-default").checked ? "true" : "false");

    const replaceId = document.getElementById("cv-replace-select").value;
    const endpoint = replaceId ? `/api/cv/${replaceId}/replace` : "/api/cv/upload";
    await apiFetch(endpoint, { method: "POST", body: form });
    showToast("CV uploaded, parsed, and original preserved!");
    event.target.reset();
    await loadDashboard();
  } catch (err) {
    showToast("CV upload failed: " + err.message);
  }
}

async function setDefaultCV(cvId) {
  await apiFetch(`/api/cv/${cvId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_default: true }),
  });
  await loadDashboard();
}

async function archiveCV(cvId) {
  await apiFetch(`/api/cv/${cvId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ is_archived: true }),
  });
  await loadDashboard();
}

async function syncGitHub() {
  try {
    const res = await apiFetch("/api/portfolio/github/sync", { method: "POST" });
    showToast(res.synced_from_github ? `Synced ${res.upserted_count} GitHub repos!` : `GitHub offline; ${res.cached_count} cached repos available.`);
    await loadDashboard();
  } catch (err) {
    showToast("GitHub sync error: " + err.message);
  }
}

async function syncInbox() {
  const res = await apiFetch("/api/messages/sync", { method: "POST" });
  showToast(`Inbox sync (${res.mode}): processed ${res.processed_message_ids.length} message(s).`);
  await loadDashboard();
}

async function ingestTestMessage() {
  await apiFetch("/api/messages/ingest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      sender_name: document.getElementById("msg-sender-name").value,
      sender_email: document.getElementById("msg-sender-email").value,
      subject: document.getElementById("msg-subject").value,
      body: document.getElementById("msg-body").value,
      auto_draft: true,
    }),
  });
  showToast("Recruiter message ingested & draft prepared!");
  await loadDashboard();
}

async function redraftMessage(id) {
  await apiFetch(`/api/messages/${id}/draft-reply`, { method: "POST" });
  await loadDashboard();
}

async function approveSendMessage(id) {
  const edited_reply = document.getElementById(`msg-reply-${id}`).value;
  await apiFetch(`/api/messages/${id}/approve-send`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ edited_reply }),
  });
  showToast(`Reply #${id} approved and sent!`);
  await loadDashboard();
}

async function dismissMessage(id) {
  await apiFetch(`/api/messages/${id}/dismiss`, { method: "POST" });
  await loadDashboard();
}

async function viewMessageThread(id) {
  const thread = await apiFetch(`/api/messages/${id}/thread`);
  document.getElementById("thread-history-box").innerHTML = `
    <div class="card" style="background:#0f172a; border-color:var(--primary);">
      <div class="card-header">
        <h4>Conversation Thread History (${thread.length} messages)</h4>
        <button class="btn btn-sm" onclick="document.getElementById('thread-history-box').innerHTML=''">Close</button>
      </div>
      ${thread.map((t) => `
        <div class="log-item">
          <span class="pill info">${escapeHtml(t.direction)}</span>
          <strong>${escapeHtml(t.subject)}</strong> — <span class="muted">${escapeHtml(t.sender_email)}</span>
          <div class="muted">${escapeHtml(t.body)}</div>
        </div>
      `).join("")}
    </div>
  `;
}

async function confirmInterviewFromMsg(msgId, slotStart, slotEnd) {
  try {
    const res = await apiFetch(`/api/messages/${msgId}/confirm-interview`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slot_start: slotStart, slot_end: slotEnd, sync_to_calendar: true }),
    });
    showToast(`Interview scheduled (${res.calendar_synced ? "synced to Google Calendar" : "local schedule"})!`);
    await loadDashboard();
  } catch (err) {
    showToast("Could not schedule slot: " + err.message);
  }
}

async function viewAppCommunications(appId) {
  const hist = await apiFetch(`/api/applications/${appId}/communications`);
  document.getElementById(`app-comm-timeline-${appId}`).innerHTML = `
    <div class="card" style="background:#0f172a;">
      <strong>Communication History:</strong> ${hist.messages.length} email(s), ${hist.interviews.length} interview(s), ${hist.followups.length} follow-up(s)
      ${hist.messages.map((m) => `<div class="log-item">[${escapeHtml(m.classification)}] ${escapeHtml(m.subject)} (${escapeHtml(m.status)})</div>`).join("")}
    </div>
  `;
}

async function markNotificationRead(id) {
  await apiFetch(`/api/notifications/${id}/read`, { method: "POST" });
  await loadDashboard();
}

async function markAllNotificationsRead() {
  await apiFetch("/api/notifications/mark-all-read", { method: "POST" });
  await loadDashboard();
}

async function checkAvailability() {
  const avail = await apiFetch("/api/interviews/availability");
  document.getElementById("availability-slots-box").innerHTML = `
    <div class="muted" style="margin-bottom:0.35rem;">Open slots (${escapeHtml(avail.source)}, tz=${escapeHtml(avail.timezone)}):</div>
    <div class="chip-list">${avail.slots.map((s) => `<span class="chip match">${escapeHtml(s.label)}</span>`).join("")}</div>
  `;
}

async function scanFollowups() {
  const res = await apiFetch("/api/followups/scan", { method: "POST" });
  showToast(`Follow-up scan prepared ${res.created_count} reminder(s).`);
  await loadDashboard();
}

async function approveSendFollowup(id) {
  const edited_message = document.getElementById(`fu-msg-${id}`).value;
  await apiFetch(`/api/followups/${id}/approve-send`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ edited_message }),
  });
  showToast(`Follow-up #${id} approved and sent!`);
  await loadDashboard();
}

async function dismissFollowup(id) {
  await apiFetch(`/api/followups/${id}/dismiss`, { method: "POST" });
  await loadDashboard();
}

async function saveProfile() {
  try {
    const projects = JSON.parse(document.getElementById("pf-projects").value || "[]");
    const meta = JSON.parse(document.getElementById("pf-meta-json").value || "{}");
    const payload = {
      full_name: document.getElementById("pf-name").value,
      headline: document.getElementById("pf-headline").value,
      email: document.getElementById("pf-email").value,
      phone: document.getElementById("pf-phone").value,
      location: document.getElementById("pf-location").value,
      github_username: document.getElementById("pf-github").value,
      portfolio_url: document.getElementById("pf-portfolio").value,
      summary: document.getElementById("pf-summary").value,
      skills: document.getElementById("pf-skills").value.split(",").map((s) => s.trim()).filter(Boolean),
      projects,
      education: meta.education,
      certifications: meta.certifications,
      experience: meta.experience,
      preferences: meta.preferences,
    };
    await apiFetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    showToast("Profile Knowledge Base saved!");
    await loadDashboard();
  } catch (err) {
    showToast("Save profile failed: " + err.message);
  }
}

async function resetProfile() {
  await apiFetch("/api/profile/reset", { method: "POST" });
  showToast("Profile reset to verified baseline.");
  await loadDashboard();
}

async function toggleRule(ruleName, enabled) {
  await apiFetch(`/api/agents/rules/${ruleName}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
  showToast(`Rule '${ruleName}' ${enabled ? "enabled" : "disabled"}.`);
  await loadDashboard();
}

loadHealth();
loadDashboard();
