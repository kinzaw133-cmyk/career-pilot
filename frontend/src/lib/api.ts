import type {
  ApplicationRecord,
  AuthResponse,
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
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_USE_API_PROXY === "true"
    ? ""
    : process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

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

async function performFetch(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    const target =
      API_BASE || (typeof window !== "undefined" ? window.location.origin : "same-origin");
    const host = typeof window !== "undefined" ? window.location.hostname : "";
    const isRemoteFrontend = host !== "" && host !== "localhost" && host !== "127.0.0.1";
    const targetsLocalhost =
      target.includes("127.0.0.1") || target.includes("localhost");

    if (isRemoteFrontend && targetsLocalhost) {
      throw new Error(
        `Cannot reach CareerPilot backend at ${target}. Make sure the local FastAPI server is running (python main.py) with local network permission enabled in your browser, OR deploy your FastAPI backend and set NEXT_PUBLIC_API_URL in Vercel Environment Variables.`
      );
    }
    throw new Error(
      `Cannot connect to CareerPilot backend at ${target}. Make sure the FastAPI server is running (python main.py).`
    );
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

  const resp = await performFetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 401 && requireAuth) {
    setStoredToken(null);
    throw new Error("Session expired or unauthorized. Please sign in again.");
  }

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errJson = await resp.json();
      detail = errJson?.detail || JSON.stringify(errJson);
    } catch {
      detail = await resp.text();
    }
    throw new Error(detail || `Request failed (${resp.status})`);
  }

  return (await resp.json()) as T;
}

export async function downloadProtectedFile(path: string, fallbackName: string): Promise<void> {
  const token = getStoredToken();
  const resp = await performFetch(`${API_BASE}${path}`, {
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

  getGoogleOAuthStatus: () => apiRequest<GoogleOAuthStatus>("/api/oauth/google/status"),
  getGoogleAuthorizeUrl: () =>
    apiRequest<{ authorization_url: string; state: string; redirect_uri: string }>(
      "/api/oauth/google/authorize-url"
    ),
  disconnectGoogleOAuth: () =>
    apiRequest<{ disconnected: boolean }>("/api/oauth/google/disconnect", {
      method: "DELETE",
    }),
};
