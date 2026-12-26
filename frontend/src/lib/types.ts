export interface UserInfo {
  id: number;
  email: string;
  full_name: string;
  role?: string;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
}

export interface ProfileData {
  id: number;
  user_id: number;
  full_name: string;
  headline: string;
  profession: string;
  email: string;
  phone: string;
  location: string;
  work_preference: string;
  salary_expectation: string;
  experience_years: number;
  desired_roles: string[];
  github_username: string;
  portfolio_url: string;
  summary: string;
  skills: string[];
  experience: Array<Record<string, unknown>>;
  education: Array<Record<string, unknown>>;
  certifications: Array<Record<string, unknown>>;
  projects: Array<Record<string, unknown>>;
  preferences: Record<string, unknown>;
  links: Record<string, string>;
  onboarding_completed: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
  profile: ProfileData;
}

export interface CVDocument {
  id: number;
  version_group: string;
  version_number: number;
  title: string;
  role_focus: string;
  original_filename: string;
  file_format: string;
  file_size_bytes: number;
  skills: string[];
  projects: Array<Record<string, unknown>>;
  is_latest: boolean;
  is_default: boolean;
  is_archived: boolean;
  replaced_by_id: number | null;
  notes: string;
  uploaded_at: string;
  updated_at: string;
}

export interface GitHubRepo {
  id: number;
  github_username: string;
  repo_name: string;
  full_name: string;
  html_url: string;
  homepage_url: string;
  description: string;
  primary_language: string;
  languages: string[];
  topics: string[];
  stars_count: number;
  forks_count: number;
  is_fork: boolean;
  pushed_at: string | null;
  synced_at: string;
}

export interface JobRecord {
  id: number;
  external_hash: string;
  source: string;
  source_url: string;
  title: string;
  company: string;
  location: string;
  remote_type: string;
  experience_level: string;
  employment_type: string;
  salary_range: string | null;
  description: string;
  requirements: string[];
  skills_required: string[];
  status: string;
  posted_at: string | null;
  deadline_at: string | null;
  discovered_at: string;
}

export interface JobAnalysis {
  id: number;
  job_id: number;
  profile_id: number;
  recommended_cv_id: number | null;
  compatibility_score: number;
  recommendation: string;
  cv_selection_reason: string;
  outdated_cv_warning: string;
  matching_skills: string[];
  missing_skills: string[];
  relevant_projects: string[];
  strengths: string[];
  gaps: string[];
  job_requirements?: {
    required_skills?: string[];
    responsibilities?: string[];
    qualifications?: string[];
    experience_level?: string;
  };
  score_breakdown?: {
    base_points?: number;
    skill_points?: number;
    skill_match_pct?: number;
    level_adjustment?: number;
    role_alignment_points?: number;
    work_mode_adjustment?: number;
    matched_skill_count?: number;
    total_required_skills?: number;
    final_score?: number;
  };
  improvement_suggestions?: string[];
  reasoning: string;
  model_used: string;
  analyzed_at: string;
}

export interface CVExtractedProfile {
  cv_id: number;
  title: string;
  original_filename: string;
  full_name: string;
  headline: string;
  profession: string;
  email: string;
  phone: string;
  location: string;
  github_username: string;
  portfolio_url: string;
  links: Record<string, string>;
  summary: string;
  skills: string[];
  education: Array<Record<string, unknown>>;
  certifications: Array<Record<string, unknown>>;
  experience: Array<Record<string, unknown>>;
  projects: Array<Record<string, unknown>>;
}

export interface CustomCVPreview {
  job_id: number;
  job_title: string;
  company: string;
  job_category?: string;
  available_categories?: string[];
  model_used?: string;
  existing_application_id: number | null;
  selected_cv_id: number | null;
  selected_cv_title: string | null;
  cv_selection_reason: string;
  outdated_warning: string;
  customized_cv_markdown: string;
  cover_letter: string;
  application_answers: Record<string, string>;
  prioritized_projects: Array<{
    name: string;
    role?: string;
    tech_stack?: string[];
    matched_stack?: string[];
    is_priority?: boolean;
  }>;
  matching_skills: string[];
  missing_skills: string[];
  portfolio_links_included: string[];
  grounding: {
    grounded?: boolean;
    warnings?: string[];
    verified_skills?: string[];
    verified_projects?: string[];
  };
  analysis: {
    compatibility_score?: number;
    recommendation?: string;
    job_requirements?: Record<string, unknown>;
    score_breakdown?: Record<string, number>;
    improvement_suggestions?: string[];
    reasoning?: string;
  };
}

export interface JobWithDetails {
  job: JobRecord;
  analysis: JobAnalysis | null;
  application: {
    id: number;
    status: string;
    selected_cv_id: number | null;
    approved_by_user: boolean;
    submitted_at: string | null;
  } | null;
}

export interface ApplicationRecord {
  id: number;
  job_id: number;
  profile_id: number;
  selected_cv_id: number | null;
  status: string;
  cv_selection_reason: string;
  manual_cv_override: boolean;
  customized_cv_markdown: string;
  cover_letter: string;
  application_answers: Record<string, string>;
  recommended_projects: Array<Record<string, unknown>>;
  portfolio_links_included: string[];
  grounded_facts_used?: {
    grounded?: boolean;
    warnings?: string[];
    verified_skills?: string[];
    verified_projects?: string[];
  };
  submission_method: string;
  approval_required: boolean;
  approved_by_user: boolean;
  approved_at: string | null;
  submitted_at: string | null;
  deadline_at: string | null;
  last_contact_at: string | null;
  notes: string;
  created_at: string;
  updated_at: string;
  job: JobRecord | null;
  selected_cv: CVDocument | null;
}

export interface RecruiterMessage {
  id: number;
  application_id: number | null;
  attached_cv_id: number | null;
  gmail_thread_id: string | null;
  direction: string;
  sender_name: string;
  sender_email: string;
  recipient_email: string;
  subject: string;
  body: string;
  is_job_related: boolean;
  relevance_reason: string;
  classification: string;
  urgency: string;
  requires_attention: boolean;
  requested_documents: string[];
  attached_portfolio_links: string[];
  thread_summary: string;
  ai_reasoning: string;
  suggested_followup_days: number | null;
  draft_reply: string;
  proposed_slots: Array<{ label?: string; start?: string; end?: string }>;
  status: string;
  approved_by_user: boolean;
  auto_sent: boolean;
  received_at: string;
  sent_at: string | null;
  attached_cv: CVDocument | null;
}

export interface EmailNotification {
  id: number;
  message_id: number;
  application_id: number | null;
  priority: string;
  category: string;
  title: string;
  summary: string;
  requires_attention: boolean;
  is_read: boolean;
  is_resolved: boolean;
  created_at: string;
}

export interface InterviewRecord {
  id: number;
  application_id: number;
  job_id: number;
  calendar_event_id: string | null;
  title: string;
  interviewer_name: string;
  interviewer_email: string;
  meeting_link: string;
  scheduled_start: string | null;
  scheduled_end: string | null;
  timezone: string;
  proposed_slots: Array<{ label?: string; start?: string; end?: string }>;
  status: string;
  notes: string;
  created_at: string;
  job: JobRecord | null;
}

export interface FollowUpRecord {
  id: number;
  application_id: number;
  due_at: string;
  days_since_activity: number;
  subject: string;
  draft_message: string;
  status: string;
  approved_by_user: boolean;
  sent_at: string | null;
  created_at: string;
}

export interface AutomationRule {
  id: number;
  rule_name: string;
  description: string;
  enabled: boolean;
  require_approval: boolean;
  min_compatibility_score: number;
  max_daily_actions: number;
  allowed_sources: string[];
  config: Record<string, unknown>;
  updated_at: string;
}

export interface AgentActivityItem {
  id: number;
  agent_name: string;
  action: string;
  status: string;
  entity_type?: string | null;
  entity_id?: number | null;
  summary: string;
  created_at: string;
}

export interface SchedulerStatus {
  running: boolean;
  state: "running" | "paused" | "stopped" | string;
  jobs: Array<{
    id: string;
    name: string;
    next_run_time: string | null;
  }>;
}

export interface AutoApplyResult {
  ok: boolean;
  application_id?: number;
  job_id?: number;
  mode: string;
  submitted: boolean;
  verified: boolean;
  blocked?: boolean;
  status: string;
  confirmation_url?: string;
  confirmation_text?: string;
  uploaded_cv?: boolean;
  filled_fields?: string[];
  reason?: string;
}

export interface GoogleOAuthStatus {
  provider: string;
  connected: boolean;
  account_email: string;
  scopes: string[];
  updated_at: string | null;
  oauth_client_configured: boolean;
}

export interface DashboardSummary {
  stats: {
    total_jobs: number;
    analyzed_jobs: number;
    high_match_jobs: number;
    avg_compatibility_score: number;
    total_applications: number;
    pending_application_approvals: number;
    submitted_applications: number;
    interviewing_applications: number;
    offers_count: number;
    rejected_count: number;
    total_messages: number;
    ignored_non_job_messages: number;
    pending_message_approvals: number;
    interview_invites_count: number;
    unread_notifications_count: number;
    urgent_notifications_count: number;
    upcoming_interviews_count: number;
    pending_followups_count: number;
  };
  matched_jobs: JobWithDetails[];
  recent_applications: ApplicationRecord[];
  recent_messages: RecruiterMessage[];
  notifications: EmailNotification[];
  upcoming_interviews: InterviewRecord[];
  pending_followups: FollowUpRecord[];
  recent_activity: Array<{
    id: number;
    agent_name: string;
    action: string;
    status: string;
    summary: string;
    created_at: string;
  }>;
}
