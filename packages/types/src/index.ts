export type HealthResponse = {
  status: "ok";
};

export type UserRole = "admin" | "annotator";

export type AuthenticatedUser = {
  id: string;
  email: string;
  username: string;
  role: UserRole;
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string | null;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: AuthenticatedUser;
};

export type Page<T> = {
  items: T[];
  page: number;
  page_size: number;
  total: number;
  pages: number;
};

export type MembershipRole = "owner" | "admin" | "annotator";
export type ProjectStatus = "draft" | "active" | "paused" | "completed" | "archived";
export type ProjectType =
  | "text_evaluation"
  | "image_evaluation"
  | "audio_evaluation"
  | "video_evaluation"
  | "multimodal_evaluation"
  | "translation_evaluation"
  | "search_quality"
  | "safety_evaluation"
  | "preference_evaluation";
export type CriterionType =
  | "numeric_score"
  | "single_select"
  | "multi_select"
  | "boolean"
  | "text"
  | "rejection_reason";
export type AssignmentStatus =
  | "assigned"
  | "in_progress"
  | "submitted"
  | "returned"
  | "approved"
  | "cancelled"
  | "expired";

export type Organization = {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  created_by_id: string;
};

export type OrganizationMembership = {
  id: string;
  organization_id: string;
  user_id: string;
  membership_role: MembershipRole;
  is_active: boolean;
  created_at: string;
};

export type Project = {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  project_type: ProjectType;
  status: ProjectStatus;
  created_by_id: string;
  created_at: string;
  updated_at: string;
};

export type Rubric = {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  description: string | null;
  version: number;
  is_active: boolean;
};

export type RubricCriterion = {
  id: string;
  rubric_id: string;
  name: string;
  description: string | null;
  display_order: number;
  criterion_type: CriterionType;
  is_required: boolean;
  minimum_score: number | null;
  maximum_score: number | null;
  allowed_options: string[] | null;
};

export type Task = {
  id: string;
  organization_id: string;
  project_id: string;
  batch_id: string | null;
  external_id: string;
  task_type: string;
  source_payload: Record<string, unknown>;
  metadata: Record<string, unknown>;
  status: string;
  priority: number;
  created_at: string;
};

export type TaskBatch = {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  status: "draft" | "active" | "completed" | "archived";
  created_at: string;
};

export type Assignment = {
  id: string;
  task_id: string;
  annotator_id: string;
  status: AssignmentStatus;
  assigned_at: string;
  started_at: string | null;
  expires_at: string | null;
};

export type AssignmentQueueItem = Assignment & {
  project_id: string;
  project_name: string;
  external_id: string;
  priority: number;
};
