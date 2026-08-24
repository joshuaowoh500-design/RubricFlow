export type HealthResponse = {
  status: "ok";
};

export type UserRole = "admin" | "annotator" | "reviewer";

export type AuthenticatedUser = {
  id: string;
  display_name: string;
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

export type ExportStatus = "pending" | "processing" | "completed" | "failed";
export type ExportFormat = "jsonl";
export type ExportFilters = {
  batch_id?: string;
  task_type?: TaskType;
  final_outcome?: "approved" | "rejected" | "submitted";
  submitted_from?: string;
  submitted_to?: string;
};
export type DatasetExport = {
  id: string;
  organization_id: string;
  project_id: string;
  requested_by_user_id: string;
  requester_display_name: string;
  status: ExportStatus;
  format: ExportFormat;
  schema_version: string;
  filters: ExportFilters;
  total_records: number;
  exported_records: number;
  artifact_size_bytes: number | null;
  checksum_algorithm: string | null;
  checksum: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  failed_at: string | null;
  failure_reason: string | null;
  artifact_available: boolean;
};

export type MembershipRole = "owner" | "admin" | "annotator" | "reviewer";
export type ProjectMembershipRole = "admin" | "annotator" | "reviewer";
export type ProjectStatus = "draft" | "active" | "paused" | "completed" | "archived";
export type CompletionPolicy = "all_assigned" | "minimum_required" | "first_valid_submission";
export type RubricStatus = "draft" | "published" | "archived";
export type TaskStatus =
  | "pending"
  | "assigned"
  | "in_progress"
  | "awaiting_review"
  | "returned"
  | "completed"
  | "cancelled";
export type TaskType =
  | "text"
  | "image"
  | "audio"
  | "video"
  | "multimodal"
  | "translation"
  | "preference_comparison";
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

export type WorkforceOrganizationMembership = {
  id: string;
  organization_id: string;
  organization_name: string;
  membership_role: MembershipRole;
  is_active: boolean;
};

export type WorkforceProjectMembership = {
  id: string;
  organization_id: string;
  project_id: string;
  project_name: string;
  project_role: ProjectMembershipRole;
  is_active: boolean;
};

export type WorkforceUser = {
  id: string;
  display_name: string;
  email: string;
  username: string;
  role: UserRole;
  account_status: "active" | "inactive" | "removed";
  is_active: boolean;
  is_verified: boolean;
  created_at: string;
  updated_at: string;
  last_login_at: string | null;
  organization_memberships: WorkforceOrganizationMembership[];
  project_memberships: WorkforceProjectMembership[];
};

export type ProjectMembership = {
  id: string;
  organization_id: string;
  project_id: string;
  user_id: string;
  display_name: string;
  username: string;
  email: string;
  account_role: UserRole;
  project_role: ProjectMembershipRole;
  account_status: "active" | "inactive";
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type Project = {
  id: string;
  organization_id: string;
  name: string;
  slug: string;
  description: string | null;
  project_type: ProjectType;
  status: ProjectStatus;
  required_annotations_per_task: number;
  review_required: boolean;
  completion_policy: CompletionPolicy;
  rejected_evaluations_count_as_valid: boolean;
  created_by_id: string;
  created_at: string;
  updated_at: string;
};

export type ProjectReadinessAction =
  | "settings"
  | "workforce"
  | "rubrics"
  | "tasks"
  | "assignments";

export type ProjectReadinessItem = {
  key: string;
  label: string;
  complete: boolean;
  required: boolean;
  detail: string;
  action: ProjectReadinessAction;
};

export type ProjectReadiness = {
  project_id: string;
  status: ProjectStatus;
  ready_to_activate: boolean;
  blocking_reasons: string[];
  activation_blocking_reasons: string[];
  allowed_transitions: ProjectStatus[];
  active_annotators: number;
  active_reviewers: number;
  published_rubrics: number;
  task_count: number;
  assignment_ready_task_count: number;
  items: ProjectReadinessItem[];
};

export type Rubric = {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  description: string | null;
  instructions: InstructionSnapshot;
  version: number;
  status: RubricStatus;
  created_by_id: string;
  created_at: string;
  updated_at: string;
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
  configuration: CriterionConfiguration;
};

export type Task = {
  id: string;
  organization_id: string;
  project_id: string;
  batch_id: string | null;
  external_id: string;
  task_type: TaskType;
  source_payload: Record<string, unknown>;
  metadata: Record<string, unknown>;
  status: TaskStatus;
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
  task_count?: number;
};

export type Assignment = {
  id: string;
  task_id: string;
  annotator_id: string;
  assigned_by_id?: string;
  status: AssignmentStatus;
  assigned_at: string;
  started_at: string | null;
  submitted_at?: string | null;
  expires_at: string | null;
  created_at?: string;
  updated_at?: string;
};

export type AdminAssignment = Assignment & {
  project_id: string;
  project_name: string;
  task_external_id: string;
  task_status: TaskStatus;
  batch_id: string | null;
  batch_name: string | null;
  annotator_display_name: string;
  annotator_username: string;
  annotator_email: string;
  evaluation_status: EvaluationStatus | null;
  review_status: string | null;
};

export type AssignmentHistoryItem = {
  event_type: string;
  created_at: string;
  actor_id: string | null;
  details: Record<string, unknown> | null;
};

export type AdminAssignmentDetail = AdminAssignment & { history: AssignmentHistoryItem[] };

export type AnnotatorWorkload = {
  annotator_id: string;
  display_name: string;
  username: string;
  email: string;
  active_count: number;
  pending_count: number;
  in_progress_count: number;
  completed_count: number;
};

export type AssignmentQueueItem = Assignment & {
  project_id: string;
  project_name: string;
  external_id: string;
  priority: number;
};

export type EvaluationStatus = "draft" | "in_progress" | "submitted" | "rejected";
export type MediaType = "text" | "image" | "audio" | "video";
export type MediaLayout =
  | "single"
  | "side_by_side"
  | "stacked"
  | "prompt_and_response"
  | "preference_pair";

export type MediaItem = {
  id: string;
  label: string;
  media_type: MediaType;
  url: string | null;
  text: string | null;
  language: string | null;
  role: string | null;
  alt_text: string | null;
  copy_allowed: boolean;
};

export type MediaConfiguration = {
  layout: MediaLayout;
  items: MediaItem[];
};

export type RejectionReasonSnapshot = {
  value: string;
  label: string;
  comment_required: boolean;
};

export type InstructionSnapshot = {
  title: string | null;
  formatted_text: string | null;
  rejection_guidance: string | null;
  playback_notes: string | null;
  rejection_reasons: RejectionReasonSnapshot[];
};

export type CriterionConfiguration = {
  helper_text: string | null;
  render_as: string | null;
  comment_required_options: string[];
  exclusive_options: string[];
  is_final_rationale: boolean;
  max_length: number;
  max_selected: number | null;
};

export type CriterionSnapshot = {
  id: string;
  name: string;
  description: string | null;
  display_order: number;
  criterion_type: CriterionType;
  is_required: boolean;
  minimum_score: number | null;
  maximum_score: number | null;
  allowed_options: string[] | null;
  configuration: CriterionConfiguration;
};

export type RubricSnapshot = {
  id: string;
  name: string;
  description: string | null;
  version: number;
  instructions: InstructionSnapshot;
  criteria: CriterionSnapshot[];
};

export type TaskSnapshot = {
  id: string;
  external_id: string;
  task_type: string;
  batch_id: string | null;
  source_payload: Record<string, unknown>;
  metadata: Record<string, unknown>;
};

export type ResponseValue = {
  numeric_value: number | null;
  boolean_value: boolean | null;
  text_value: string | null;
  selected_options: string[] | null;
};

export type EvaluationResponse = ResponseValue & {
  id: string;
  criterion_id: string;
  criterion_snapshot: CriterionSnapshot;
  response_type: CriterionType;
  created_at: string;
  updated_at: string;
};

export type EvaluationRejection = {
  rejection_reason: string;
  additional_comment: string | null;
  created_at: string;
};

export type Evaluation = {
  id: string;
  organization_id: string;
  project_id: string;
  task_id: string;
  assignment_id: string;
  annotator_id: string;
  rubric_id: string;
  rubric_version: number;
  snapshot_schema_version: number;
  status: EvaluationStatus;
  version: number;
  started_at: string;
  last_saved_at: string | null;
  submitted_at: string | null;
  rejected_at: string | null;
  created_at: string;
  updated_at: string;
  task: TaskSnapshot;
  media: MediaConfiguration;
  rubric: RubricSnapshot;
  responses: EvaluationResponse[];
  rejection: EvaluationRejection | null;
  review_feedback?: Array<{
    id: string;
    criterion_id: string | null;
    comment: string;
    created_at: string;
  }>;
};

export type EvaluationNavigation = {
  previous_assignment_id: string | null;
  next_assignment_id: string | null;
  current_position: number;
  total_assignments: number;
};

export type AdminEvaluationSummary = {
  id: string;
  task_external_id: string;
  task_id: string;
  annotator_id: string;
  annotator_display_name: string;
  annotator_username: string;
  status: EvaluationStatus;
  completed_at: string | null;
  batch_id: string | null;
  batch_name: string | null;
  task_type: TaskType;
  rubric_version: number;
  review_status: ReviewAssignmentStatus | null;
};

export type AdminEvaluationDetail = Evaluation & {
  project_name: string;
  batch_name: string | null;
  annotator_display_name: string;
  annotator_username: string;
  audit_events: Array<{
    event_type: string;
    created_at: string;
    user_id: string | null;
    actor_display_name: string;
  }>;
};

export type ReviewAssignmentStatus = "assigned" | "in_progress" | "completed" | "cancelled";
export type ReviewDecision = "approved" | "rejected" | "returned";

export type ReviewAssignment = {
  id: string;
  organization_id: string;
  project_id: string;
  task_id: string;
  evaluation_id: string;
  annotator_id: string;
  reviewer_id: string;
  assigned_by_id: string | null;
  assignment_method: "manual" | "automatic";
  status: ReviewAssignmentStatus;
  decision: ReviewDecision | null;
  version: number;
  assigned_at: string;
  submission_time: string;
  started_at: string | null;
  completed_at: string | null;
};

export type ReviewQueueItem = ReviewAssignment & {
  priority: number;
  project_name: string;
  rubric_name: string;
  rubric_version: number;
  task_external_id: string;
  annotator_display_name: string;
  annotator_username: string;
};

export type ReviewComment = {
  id: string;
  author_id: string;
  author_display_name: string;
  criterion_id: string | null;
  comment: string;
  created_at: string;
};

export type ReviewHistoryEntry = {
  id: string;
  reviewer_id: string;
  reviewer_display_name: string;
  action: string;
  previous_status: string | null;
  new_status: string;
  comments_snapshot: { comments?: Array<{ criterion_id: string | null; comment: string }> };
  created_at: string;
};

export type ReviewDetail = ReviewAssignment & {
  project_name: string;
  task_external_id: string;
  annotator_display_name: string;
  annotator_username: string;
  reviewer_display_name: string;
  reviewer_username: string;
  evaluation: Evaluation;
  comments: ReviewComment[];
  history: ReviewHistoryEntry[];
};

export type ReviewRecoveryReason =
  | "no_eligible_reviewer"
  | "automatic_assignment_failed"
  | "reviewer_inactive"
  | "reviewer_membership_removed"
  | "reviewer_ineligible"
  | "review_assignment_cancelled"
  | "stale_review_assignment"
  | "awaiting_review_without_active_reviewer";

export type ReviewRecoveryItem = {
  evaluation_id: string;
  organization_id: string;
  project_id: string;
  project_name: string;
  task_id: string;
  task_external_id: string;
  task_status: TaskStatus;
  evaluation_status: EvaluationStatus;
  annotator_id: string;
  annotator_display_name: string;
  annotator_username: string;
  active_review_id: string | null;
  active_review_version: number | null;
  current_reviewer_id: string | null;
  current_reviewer_display_name: string | null;
  previous_reviewer_display_name: string | null;
  review_status: ReviewAssignmentStatus | null;
  recovery_reason: ReviewRecoveryReason;
  recovery_detail: string;
  evaluation_created_at: string;
  last_assignment_attempt: string | null;
  review_cycle: number;
  can_retry_automatic: boolean;
  can_assign_manually: boolean;
  can_reassign: boolean;
};

export type ReviewRecoveryReviewer = {
  reviewer_id: string;
  display_name: string;
  username: string;
  email: string;
  active_review_count: number;
};
