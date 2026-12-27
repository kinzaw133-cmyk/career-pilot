import type {
  AgentActivityItem,
  ApplicationRecord,
  AuthResponse,
  AutoApplyResult,
  AutomationRule,
  CVDocument,
  CVExtractedProfile,
  CustomCVPreview,
  DashboardSummary,
  EmailNotification,
  FollowUpRecord,
  GitHubRepo,
  GoogleOAuthStatus,
  InterviewRecord,
  JobWithDetails,
  ProfileData,
  RecruiterMessage,
  SchedulerStatus,
} from "./types";

function isLocalBrowserHost(): boolean {
  if (typeof window === "undefined") {
    return false;
  }
  const host = window.location.hostname;
  return host === "localhost" || host === "127.0.0.1" || host === "::1";
}

function isLocalApiUrl(url: string): boolean {
  try {
    const parsed = new URL(url);
    return (
      parsed.hostname === "localhost" ||
      parsed.hostname === "127.0.0.1" ||
      parsed.hostname === "::1"
    );
  } catch {
    return false;
  }
}

function getApiBase(): string {
  if (process.env.NEXT_PUBLIC_USE_API_PROXY === "true") {
    return "";
  }
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/$/, "");
  if (typeof window !== "undefined") {
    if (isLocalBrowserHost()) {
      return configured || "http://127.0.0.1:8000";
    }
    // Production/deployed browsers always use the same-origin /api/* proxy (BACKEND_API_URL).
    return "";
  }
  if (process.env.NODE_ENV === "production") {
    return "";
  }
  return configured && !isLocalApiUrl(configured)
    ? configured
    : configured || "http://127.0.0.1:8000";
}

export function normalizeGithubUsername(raw: string): string {
  let val = (raw || "").trim();
  if (!val) return "";
  val = val.split(/[?#]/, 1)[0].trim().replace(/\/+$/, "");
  const lower = val.toLowerCase();
  const marker = "github.com/";
  const idx = lower.indexOf(marker);
  if (idx !== -1) {
    val = val.slice(idx + marker.length).replace(/^\/+/, "");
  }
  if (val.includes("/")) {
    val = val.split("/", 1)[0].trim();
  }
  return val.replace(/^@+/, "").trim();
}

function timeoutForUrl(url: string): number {
  if (
    url.includes("/preview") ||
    url.includes("/orchestrate") ||
    url.includes("/discover") ||
    url.includes("/upload") ||
    url.includes("/replace") ||
    url.includes("/auto-apply")
  ) {
    return 120_000;
  }
  return 30_000;
}

async function performFetch(
  url: string,
  init: RequestInit,
  timeoutMs?: number
): Promise<Response> {
  const controller = new AbortController();
  const limitMs = timeoutMs ?? timeoutForUrl(url);
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, limitMs);

  const onCallerAbort = () => controller.abort();
  if (init.signal) {
    if (init.signal.aborted) {
      clearTimeout(timer);
      controller.abort();
    } else {
      init.signal.addEventListener("abort", onCallerAbort, { once: true });
    }
  }

  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err) {
    if (timedOut || (err instanceof Error && err.name === "AbortError")) {
      throw new Error(
        `Request timed out after ${Math.round(limitMs / 1000)}s. Please try again or check that the backend is responsive.`
      );
    }
    const apiBase = getApiBase();
    const target =
      apiBase || (typeof window !== "undefined" ? window.location.origin : "same-origin");
    const host = typeof window !== "undefined" ? window.location.hostname : "";
    const isRemoteFrontend = host !== "" && host !== "localhost" && host !== "127.0.0.1";

    if (isRemoteFrontend) {
      throw new Error(
        "CareerPilot is temporarily unable to reach the server. Please try again in a moment."
      );
    }
    throw new Error(
      `Cannot connect to CareerPilot backend at ${target}. Make sure the FastAPI server is running (python main.py).`
    );
  } finally {
    clearTimeout(timer);
    if (init.signal) {
      init.signal.removeEventListener("abort", onCallerAbort);
    }
  }
}

const TOKEN_STORAGE_KEY = "careerpilot_jwt_token";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  requireAuth: boolean = true
): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (requireAuth) {
    const token = getStoredToken();
    if (token) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  const apiBase = getApiBase();
  const resp = await performFetch(`${apiBase}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 401 && requireAuth) {
    setStoredToken(null);
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("careerpilot:unauthorized"));
    }
    throw new Error("Session expired or unauthorized. Please sign in again.");
  }

  if (!resp.ok) {
    const contentType = resp.headers.get("content-type") || "";
    const host = typeof window !== "undefined" ? window.location.hostname : "";
    const isRemoteFrontend = host !== "" && host !== "localhost" && host !== "127.0.0.1";
    if (
      isRemoteFrontend &&
      !apiBase &&
      (resp.status === 404 || resp.status >= 502) &&
      contentType.includes("text/html")
    ) {
      throw new Error(
        "CareerPilot API server is not connected yet. Please try again once the backend service is live."
      );
    }
    let detail = `HTTP ${resp.status}`;
    try {
      const errJson = await resp.json();
      detail = errJson?.detail || JSON.stringify(errJson);
    } catch {
      detail = contentType.includes("text/html")
        ? `Request failed (HTTP ${resp.status})`
        : await resp.text();
    }
    throw new Error(detail || `Request failed (${resp.status})`);
  }

  return (await resp.json()) as T;
}

export async function downloadProtectedFile(path: string, fallbackName: string): Promise<void> {
  const token = getStoredToken();
  const resp = await performFetch(`${getApiBase()}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!resp.ok) {
    let detail = `Download failed (HTTP ${resp.status})`;
    try {
      const err = await resp.json();
      detail = err?.detail || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  const blob = await resp.blob();
  const cd = resp.headers.get("content-disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || fallbackName;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  health: () =>
    apiRequest<{
      status: string;
      integrations: Record<string, unknown>;
      safety: Record<string, unknown>;
    }>("/api/health", {}, false),

  register: (payload: Record<string, unknown>) =>
    apiRequest<AuthResponse>(
      "/api/auth/register",
      { method: "POST", body: JSON.stringify(payload) },
      false
    ),

  login: (email: string, password: string) =>
    apiRequest<AuthResponse>(
      "/api/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
      false
    ),

  me: () => apiRequest<AuthResponse>("/api/auth/me"),

  completeOnboarding: (payload: Record<string, unknown>) =>
    apiRequest<ProfileData>("/api/auth/onboarding", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProfile: () => apiRequest<ProfileData>("/api/profile"),
  updateProfile: (payload: Record<string, unknown>) =>
    apiRequest<ProfileData>("/api/profile", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getDashboardSummary: () => apiRequest<DashboardSummary>("/api/dashboard/summary"),

  listJobs: (params?: {
    status?: string;
    remote_type?: string;
    min_score?: number;
    search?: string;
    profession?: string;
    location?: string;
  }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.remote_type) qs.set("remote_type", params.remote_type);
    if (params?.min_score !== undefined) qs.set("min_score", String(params.min_score));
    if (params?.search) qs.set("search", params.search);
    if (params?.profession) qs.set("profession", params.profession);
    if (params?.location) qs.set("location", params.location);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return apiRequest<JobWithDetails[]>(`/api/jobs${suffix}`);
  },

  createJob: (payload: Record<string, unknown>) =>
    apiRequest<JobWithDetails>("/api/jobs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  discoverJobs: (payload: {
    sources?: string[];
    query: string;
    remote_only: boolean;
    limit_per_source?: number;
    auto_analyze?: boolean;
  }) =>
    apiRequest<{
      discovered_new: number;
      total_processed: number;
      analyzed_count: number;
      job_ids: number[];
      errors: string[];
    }>("/api/jobs/discover", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  analyzeJob: (jobId: number) =>
    apiRequest(`/api/jobs/${jobId}/analyze`, { method: "POST" }),

  updateJobStatus: (jobId: number, status: string) =>
    apiRequest(`/api/jobs/${jobId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  orchestrate: (payload: {
    workflow?: string;
    query?: string;
    sources?: string[];
    min_score?: number;
    max_applications?: number;
  }) =>
    apiRequest<{
      workflow_run_id: string;
      steps_completed: string[];
      discovered_job_ids: number[];
      prepared_application_ids: number[];
    }>("/api/agents/orchestrate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listCVs: () => apiRequest<CVDocument[]>("/api/cv?include_archived=false"),
  uploadCV: (formData: FormData) =>
    apiRequest<CVDocument>("/api/cv/upload", {
      method: "POST",
      body: formData,
    }),
  replaceCV: (cvId: number, formData: FormData) =>
    apiRequest<CVDocument>(`/api/cv/${cvId}/replace`, {
      method: "POST",
      body: formData,
    }),
  setDefaultCV: (cvId: number) =>
    apiRequest<CVDocument>(`/api/cv/${cvId}`, {
      method: "PATCH",
      body: JSON.stringify({ is_default: true }),
    }),
  getExtractedProfile: (cvId: number) =>
    apiRequest<CVExtractedProfile>(`/api/cv/${cvId}/extracted-profile`),
  applyCvToProfile: (cvId: number, payload: Record<string, unknown>) =>
    apiRequest<ProfileData>(`/api/cv/${cvId}/apply-to-profile`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  previewCustomCV: (
    jobId: number,
    options?: {
      preferredCvId?: number;
      roleCategory?: string;
      regenerate?: boolean;
    }
  ) =>
    apiRequest<CustomCVPreview>("/api/applications/preview", {
      method: "POST",
      body: JSON.stringify({
        job_id: jobId,
        preferred_cv_id: options?.preferredCvId ?? null,
        role_category: options?.roleCategory ?? null,
        regenerate: options?.regenerate ?? false,
      }),
    }),
  getPortfolio: () =>
    apiRequest<{
      portfolio_url: string;
      github_profile_url: string;
      repositories: GitHubRepo[];
      cvs: CVDocument[];
    }>("/api/portfolio"),
  syncGitHub: (username?: string) =>
    apiRequest<{ synced_from_github: boolean; upserted_count?: number; error?: string }>(
      `/api/portfolio/github/sync${username ? `?username=${encodeURIComponent(username)}` : ""}`,
      { method: "POST" }
    ),

  listApplications: () => apiRequest<ApplicationRecord[]>("/api/applications"),
  prepareApplication: (
    jobId: number,
    options?: {
      preferredCvId?: number;
      roleCategory?: string;
      customizedCvMarkdown?: string;
      coverLetter?: string;
      applicationAnswers?: Record<string, string>;
    }
  ) =>
    apiRequest<ApplicationRecord>("/api/applications/prepare", {
      method: "POST",
      body: JSON.stringify({
        job_id: jobId,
        preferred_cv_id: options?.preferredCvId ?? null,
        role_category: options?.roleCategory ?? null,
        customized_cv_markdown: options?.customizedCvMarkdown ?? null,
        cover_letter: options?.coverLetter ?? null,
        application_answers: options?.applicationAnswers ?? null,
      }),
    }),
  selectApplicationCV: (appId: number, cvId: number) =>
    apiRequest<ApplicationRecord>(`/api/applications/${appId}/select-cv`, {
      method: "PATCH",
      body: JSON.stringify({ cv_id: cvId, reason: "Selected manually via dashboard" }),
    }),
  approveApplication: (
    appId: number,
    payload: {
      customized_cv_markdown?: string;
      cover_letter?: string;
      notes?: string;
    }
  ) =>
    apiRequest<ApplicationRecord>(`/api/applications/${appId}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  submitApplication: (appId: number, acknowledgeOutdated = false) =>
    apiRequest<ApplicationRecord>(`/api/applications/${appId}/submit`, {
      method: "POST",
      body: JSON.stringify({ acknowledge_outdated_cv: acknowledgeOutdated }),
    }),
  updateApplicationStatus: (appId: number, status: string) =>
    apiRequest<ApplicationRecord>(`/api/applications/${appId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  listMessages: () => apiRequest<RecruiterMessage[]>("/api/messages"),
  syncInbox: () => apiRequest<{ mode: string; note: string }>("/api/messages/sync", { method: "POST" }),
  ingestMessage: (payload: Record<string, unknown>) =>
    apiRequest<RecruiterMessage>("/api/messages/ingest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getMessageThread: (msgId: number) =>
    apiRequest<RecruiterMessage[]>(`/api/messages/${msgId}/thread`),
  approveSendMessage: (msgId: number, editedReply?: string) =>
    apiRequest<RecruiterMessage>(`/api/messages/${msgId}/approve-send`, {
      method: "POST",
      body: JSON.stringify({ edited_reply: editedReply, attach_cv: true }),
    }),
  dismissMessage: (msgId: number) =>
    apiRequest<RecruiterMessage>(`/api/messages/${msgId}/dismiss`, { method: "POST" }),
  confirmInterviewFromMessage: (
    msgId: number,
    slotStart: string,
    slotEnd: string,
    syncToCalendar = true
  ) =>
    apiRequest(`/api/messages/${msgId}/confirm-interview`, {
      method: "POST",
      body: JSON.stringify({
        slot_start: slotStart,
        slot_end: slotEnd,
        sync_to_calendar: syncToCalendar,
      }),
    }),

  listNotifications: () => apiRequest<EmailNotification[]>("/api/notifications"),
  markAllNotificationsRead: () =>
    apiRequest("/api/notifications/mark-all-read", { method: "POST" }),

  listInterviews: () => apiRequest<InterviewRecord[]>("/api/interviews"),
  getAvailability: () =>
    apiRequest<{ source: string; slots: Array<{ label: string; start: string; end: string }> }>(
      "/api/interviews/availability"
    ),

  listFollowUps: () => apiRequest<FollowUpRecord[]>("/api/followups"),
  scanFollowUps: () => apiRequest("/api/followups/scan", { method: "POST" }),
  approveSendFollowUp: (fuId: number, editedMessage?: string) =>
    apiRequest<FollowUpRecord>(`/api/followups/${fuId}/approve-send`, {
      method: "POST",
      body: JSON.stringify({ edited_message: editedMessage }),
    }),

  listRules: () => apiRequest<AutomationRule[]>("/api/agents/rules"),
  updateRule: (ruleName: string, payload: Partial<AutomationRule>) =>
    apiRequest<AutomationRule>(`/api/agents/rules/${ruleName}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  getAgentRuns: (limit = 40, agentName?: string) => {
    const qs = new URLSearchParams({ limit: String(limit) });
    if (agentName) qs.set("agent_name", agentName);
    return apiRequest<AgentActivityItem[]>(`/api/agents/runs?${qs.toString()}`);
  },
  getSchedulerStatus: () => apiRequest<SchedulerStatus>("/api/agents/scheduler"),
  controlScheduler: (action: "start" | "pause" | "resume" | "stop") =>
    apiRequest<SchedulerStatus>(`/api/agents/scheduler/${action}`, { method: "POST" }),
  recheckSavedJobs: () =>
    apiRequest<{ checked: number; expired: number }>("/api/agents/scheduler/recheck-saved", {
      method: "POST",
    }),
  runAutoApplyBatch: (maxJobs = 3) =>
    apiRequest<{
      mode: string;
      processed: number;
      prepared_count: number;
      submitted_count: number;
      blocked_count: number;
      results: AutoApplyResult[];
    }>(`/api/agents/auto-apply/run?max_jobs=${maxJobs}`, { method: "POST" }),
  runAutoApplyJob: (jobId: number, openBrowserPreview = false) =>
    apiRequest<AutoApplyResult>(
      `/api/applications/auto-apply/${jobId}?open_browser_preview=${openBrowserPreview}`,
      { method: "POST" }
    ),

  getGoogleOAuthStatus: () => apiRequest<GoogleOAuthStatus>("/api/oauth/google/status"),
  getGoogleAuthorizeUrl: () =>
    apiRequest<{ authorization_url: string; state: string; redirect_uri: string }>(
      "/api/oauth/google/authorize-url"
    ),
  disconnectGoogleOAuth: () =>
    apiRequest<{ disconnected: boolean }>("/api/oauth/google/disconnect", {
      method: "DELETE",
    }),

  // Extended Intelligent Agents, Analytics, Notifications & Privacy Controls
  getJobEligibility: (jobId: number) =>
    apiRequest<{
      status: string;
      pakistan_eligible: boolean;
      worldwide_remote_confirmed: boolean;
      salary_note: string;
      summary: string;
      checks: { passes: string[]; cautions: string[]; blockers: string[] };
    }>(`/api/jobs/${jobId}/eligibility`),
  researchCompany: (jobId: number) =>
    apiRequest<{
      company: string;
      official_website: string;
      overview: string;
      industry: string;
      products_and_services: string;
      reputation_summary: string;
      recent_news: string;
      verified_source: string;
    }>(`/api/jobs/${jobId}/research`, { method: "POST" }),

  getAnswerBank: () =>
    apiRequest<{ items: Array<{ question: string; answer: string; category: string }> }>(
      "/api/applications/answers/bank"
    ),
  saveAnswerBankItem: (question: string, answer: string, category?: string) =>
    apiRequest<{ question: string; answer: string; category: string }>(
      "/api/applications/answers/bank",
      { method: "POST", body: JSON.stringify({ question, answer, category }) }
    ),
  generateAnswers: (questions: string[], jobId?: number) =>
    apiRequest<{
      answers: Array<{
        question: string;
        category: string;
        answer: string;
        source: string;
      }>;
      answer_bank_count: number;
    }>("/api/applications/answers/generate", {
      method: "POST",
      body: JSON.stringify({ questions, job_id: jobId ?? null, use_answer_bank: true }),
    }),

  getInterviewPrep: (jobId: number) =>
    apiRequest<{
      job_id: number;
      job_title: string;
      company: string;
      questions: Array<{
        id: string;
        category: string;
        question: string;
        suggested_answer: string;
      }>;
      practiced_ids: string[];
      progress_pct: number;
    }>(`/api/interviews/prep/${jobId}`),
  evaluateMockAnswer: (
    jobId: number,
    questionId: string,
    question: string,
    userAnswer: string
  ) =>
    apiRequest<{
      score: number;
      word_count: number;
      strengths: string[];
      improvements: string[];
      practiced_ids: string[];
    }>(`/api/interviews/prep/${jobId}/evaluate`, {
      method: "POST",
      body: JSON.stringify({
        question_id: questionId,
        question,
        user_answer: userAnswer,
      }),
    }),

  getCareerAnalytics: () =>
    apiRequest<{
      summary: {
        jobs_discovered: number;
        jobs_matched: number;
        applications_prepared: number;
        applications_submitted: number;
        assessments_received: number;
        interviews_received: number;
        rejections: number;
        offers: number;
        response_rate_pct: number;
        interview_conversion_rate_pct: number;
      };
      by_source: Array<{
        source: string;
        jobs: number;
        avg_score: number;
        applications: number;
        submitted: number;
        interviews: number;
      }>;
      by_cv_version: Array<{
        cv_id: number;
        label: string;
        is_latest: boolean;
        applications: number;
        submitted: number;
        interviews: number;
        rejections: number;
        offers: number;
      }>;
      failed_applications: Array<{
        application_id: number;
        job_title: string;
        company: string;
        status: string;
        reason: string;
      }>;
      recent_errors_and_blocks: Array<{
        id: number;
        agent_name: string;
        action: string;
        status: string;
        summary: string;
        created_at: string | null;
      }>;
    }>("/api/analytics"),

  getNotificationPrefs: () =>
    apiRequest<Record<string, boolean>>("/api/notifications/preferences"),
  updateNotificationPrefs: (payload: Record<string, boolean>) =>
    apiRequest<Record<string, boolean>>("/api/notifications/preferences", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  pauseAllAutomation: () =>
    apiRequest<{ paused_all: boolean; rules_updated: number }>(
      "/api/agents/automation/pause-all",
      { method: "POST" }
    ),
  resumeSafeAutomation: () =>
    apiRequest<{ resumed_safe: boolean }>("/api/agents/automation/resume-all", {
      method: "POST",
    }),
  getHealthMonitor: () =>
    apiRequest<{
      oauth: GoogleOAuthStatus;
      scheduler: SchedulerStatus;
      recent_failures_count: number;
      recent_failures: Array<{
        id: number;
        agent_name: string;
        status: string;
        summary: string;
        created_at: string | null;
      }>;
    }>("/api/agents/health-monitor"),
  purgeApplicationData: () =>
    apiRequest<{ purged: boolean; deleted_counts: Record<string, number> }>(
      "/api/applications/data/purge?confirm=true",
      { method: "DELETE" }
    ),
};
