#!/bin/sh
set -eu

api_url="${RUBRICFLOW_API_URL:-http://localhost:8000}"
admin_email="${ADMIN_BOOTSTRAP_EMAIL:-admin@example.com}"
admin_password="${ADMIN_BOOTSTRAP_PASSWORD:-replace-before-running-bootstrap}"
cookie_dir="$(mktemp -d)"
trap 'rm -rf "$cookie_dir"' EXIT
admin_cookie="$cookie_dir/admin"
annotator_cookie="$cookie_dir/annotator"
reviewer_cookie="$cookie_dir/reviewer"
suffix="$(date +%s)"

request() {
  cookie="$1"
  method="$2"
  path="$3"
  data="${4:-}"
  if [ -n "$data" ]; then
    curl --fail --silent --show-error --cookie "$cookie" --cookie-jar "$cookie" \
      --request "$method" --header 'Content-Type: application/json' --data "$data" \
      "$api_url$path"
  else
    curl --fail --silent --show-error --cookie "$cookie" --cookie-jar "$cookie" \
      --request "$method" "$api_url$path"
  fi
}

request "$admin_cookie" POST /auth/login \
  "{\"email\":\"$admin_email\",\"password\":\"$admin_password\"}" > /dev/null

organization="$(request "$admin_cookie" POST /admin/organizations \
  "{\"name\":\"Phase Five CI $suffix\",\"slug\":\"phase-five-ci-$suffix\"}")"
organization_id="$(printf '%s' "$organization" | jq --raw-output .id)"
project="$(request "$admin_cookie" POST "/admin/organizations/$organization_id/projects" \
  "{\"name\":\"Review CI\",\"slug\":\"review-ci\",\"project_type\":\"text_evaluation\"}")"
project_id="$(printf '%s' "$project" | jq --raw-output .id)"
rubric="$(request "$admin_cookie" POST "/admin/projects/$project_id/rubrics" \
  '{"name":"Review CI rubric","version":1}')"
rubric_id="$(printf '%s' "$rubric" | jq --raw-output .id)"
criterion="$(request "$admin_cookie" POST "/admin/projects/$project_id/rubrics/$rubric_id/criteria" \
  '{"name":"Rationale","display_order":0,"criterion_type":"text","is_required":true,"configuration":{"is_final_rationale":true}}')"
criterion_id="$(printf '%s' "$criterion" | jq --raw-output .id)"
request "$admin_cookie" POST "/admin/rubrics/$rubric_id/publish" > /dev/null

annotator_email="phase-five-annotator-$suffix@example.com"
reviewer_email="phase-five-reviewer-$suffix@example.com"
worker_password='PhaseFiveWorker1!'
annotator="$(request "$admin_cookie" POST /admin/annotators \
  "{\"email\":\"$annotator_email\",\"username\":\"phase-five-annotator-$suffix\",\"password\":\"$worker_password\"}")"
reviewer="$(request "$admin_cookie" POST /admin/reviewers \
  "{\"email\":\"$reviewer_email\",\"username\":\"phase-five-reviewer-$suffix\",\"password\":\"$worker_password\"}")"
annotator_id="$(printf '%s' "$annotator" | jq --raw-output .id)"
reviewer_id="$(printf '%s' "$reviewer" | jq --raw-output .id)"
request "$admin_cookie" POST "/admin/organizations/$organization_id/members" \
  "{\"user_id\":\"$annotator_id\",\"membership_role\":\"annotator\"}" > /dev/null
request "$admin_cookie" POST "/admin/organizations/$organization_id/members" \
  "{\"user_id\":\"$reviewer_id\",\"membership_role\":\"reviewer\"}" > /dev/null
request "$admin_cookie" POST "/admin/projects/$project_id/members" \
  "{\"user_id\":\"$annotator_id\",\"project_role\":\"annotator\"}" > /dev/null
request "$admin_cookie" POST "/admin/projects/$project_id/members" \
  "{\"user_id\":\"$reviewer_id\",\"project_role\":\"reviewer\"}" > /dev/null

task="$(request "$admin_cookie" POST "/admin/projects/$project_id/tasks" \
  '{"external_id":"phase-five-review-task","task_type":"text","source_payload":{"prompt":"Review me"},"priority":10}')"
task_id="$(printf '%s' "$task" | jq --raw-output .id)"
assignment="$(request "$admin_cookie" POST "/admin/tasks/$task_id/assignments" \
  "{\"annotator_id\":\"$annotator_id\"}")"
assignment_id="$(printf '%s' "$assignment" | jq --raw-output .id)"

request "$annotator_cookie" POST /auth/login \
  "{\"email\":\"$annotator_email\",\"password\":\"$worker_password\"}" > /dev/null
evaluation="$(request "$annotator_cookie" POST "/annotator/assignments/$assignment_id/evaluation")"
evaluation_id="$(printf '%s' "$evaluation" | jq --raw-output .id)"
evaluation_version="$(printf '%s' "$evaluation" | jq --raw-output .version)"
saved="$(request "$annotator_cookie" PUT "/annotator/evaluations/$evaluation_id/responses" \
  "{\"version\":$evaluation_version,\"responses\":[{\"criterion_id\":\"$criterion_id\",\"text_value\":\"Complete CI rationale\"}]}")"
saved_version="$(printf '%s' "$saved" | jq --raw-output .version)"
request "$annotator_cookie" POST "/annotator/evaluations/$evaluation_id/submit" \
  "{\"version\":$saved_version}" > /dev/null

request "$reviewer_cookie" POST /auth/login \
  "{\"email\":\"$reviewer_email\",\"password\":\"$worker_password\"}" > /dev/null
queue="$(request "$reviewer_cookie" GET '/reviewer/reviews?queue=pending')"
test "$(printf '%s' "$queue" | jq --raw-output .total)" = "1"
review_id="$(printf '%s' "$queue" | jq --raw-output '.items[0].id')"
review_version="$(printf '%s' "$queue" | jq --raw-output '.items[0].version')"
started="$(request "$reviewer_cookie" POST "/reviewer/reviews/$review_id/start" \
  "{\"version\":$review_version}")"
started_version="$(printf '%s' "$started" | jq --raw-output .version)"
for request_number in 1 2; do
  (
    curl --silent --show-error --cookie "$reviewer_cookie" \
      --request POST --header 'Content-Type: application/json' \
      --data "{\"version\":$started_version,\"comments\":[{\"comment\":\"CI approval\"}]}" \
      --output "$cookie_dir/decision-$request_number.json" --write-out '%{http_code}\n' \
      "$api_url/reviewer/reviews/$review_id/approve" \
      > "$cookie_dir/decision-$request_number.status"
  ) &
done
wait
test "$(cat "$cookie_dir"/decision-*.status | sort)" = "$(printf '200\n409')"
test "$(jq --slurp '[.[] | select(.decision == "approved")] | length' \
  "$cookie_dir"/decision-*.json)" = "1"

tasks="$(request "$admin_cookie" GET "/admin/projects/$project_id/tasks?external_id=phase-five-review-task")"
test "$(printf '%s' "$tasks" | jq --raw-output '.items[0].status')" = "completed"

set_review_required() {
  request "$admin_cookie" PATCH "/admin/projects/$project_id/settings" \
    "{\"required_annotations_per_task\":1,\"review_required\":$1,\"completion_policy\":\"all_assigned\",\"rejected_evaluations_count_as_valid\":false}" \
    > /dev/null
}

submit_without_automatic_review() {
  external_id="$1"
  task="$(request "$admin_cookie" POST "/admin/projects/$project_id/tasks" \
    "{\"external_id\":\"$external_id\",\"task_type\":\"text\",\"source_payload\":{\"prompt\":\"Concurrency check\"},\"priority\":10}")"
  task_id="$(printf '%s' "$task" | jq --raw-output .id)"
  assignment="$(request "$admin_cookie" POST "/admin/tasks/$task_id/assignments" \
    "{\"annotator_id\":\"$annotator_id\"}")"
  assignment_id="$(printf '%s' "$assignment" | jq --raw-output .id)"
  evaluation="$(request "$annotator_cookie" POST "/annotator/assignments/$assignment_id/evaluation")"
  evaluation_id="$(printf '%s' "$evaluation" | jq --raw-output .id)"
  evaluation_version="$(printf '%s' "$evaluation" | jq --raw-output .version)"
  saved="$(request "$annotator_cookie" PUT "/annotator/evaluations/$evaluation_id/responses" \
    "{\"version\":$evaluation_version,\"responses\":[{\"criterion_id\":\"$criterion_id\",\"text_value\":\"Concurrency rationale\"}]}")"
  saved_version="$(printf '%s' "$saved" | jq --raw-output .version)"
  request "$annotator_cookie" POST "/annotator/evaluations/$evaluation_id/submit" \
    "{\"version\":$saved_version}" > /dev/null
  printf '%s' "$evaluation_id"
}

set_review_required false
membership_race_evaluation_id="$(submit_without_automatic_review phase-five-membership-race)"
set_review_required true

docker compose exec --no-TTY db psql --username rubricflow --dbname rubricflow \
  --set ON_ERROR_STOP=1 <<'SQL' > /dev/null
CREATE OR REPLACE FUNCTION phase_five_pause_review_insert()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  PERFORM pg_sleep(2);
  RETURN NEW;
END;
$$;
CREATE TRIGGER phase_five_pause_review_insert
BEFORE INSERT ON review_assignments
FOR EACH ROW EXECUTE FUNCTION phase_five_pause_review_insert();
SQL

(
  request "$admin_cookie" POST \
    "/admin/evaluations/$membership_race_evaluation_id/review-assignment" \
    "{\"reviewer_id\":\"$reviewer_id\"}" \
    > "$cookie_dir/membership-race-assignment.json"
) &
membership_assignment_pid=$!
sleep 1
request "$admin_cookie" DELETE \
  "/admin/organizations/$organization_id/members/$reviewer_id" > /dev/null
wait "$membership_assignment_pid"

membership_active_reviews="$(docker compose exec --no-TTY db psql \
  --username rubricflow --dbname rubricflow --tuples-only --no-align \
  --command "SELECT count(*) FROM review_assignments WHERE evaluation_id = '$membership_race_evaluation_id' AND status IN ('assigned', 'in_progress');")"
test "$membership_active_reviews" = "0"
membership_is_active="$(docker compose exec --no-TTY db psql \
  --username rubricflow --dbname rubricflow --tuples-only --no-align \
  --command "SELECT is_active FROM organization_memberships WHERE organization_id = '$organization_id' AND user_id = '$reviewer_id';")"
test "$membership_is_active" = "f"

request "$admin_cookie" POST "/admin/organizations/$organization_id/members" \
  "{\"user_id\":\"$reviewer_id\",\"membership_role\":\"reviewer\"}" > /dev/null
request "$admin_cookie" POST "/admin/projects/$project_id/members" \
  "{\"user_id\":\"$reviewer_id\",\"project_role\":\"reviewer\"}" > /dev/null

set_review_required false
account_race_evaluation_id="$(submit_without_automatic_review phase-five-account-race)"
set_review_required true

(
  request "$admin_cookie" POST \
    "/admin/evaluations/$account_race_evaluation_id/review-assignment" \
    "{\"reviewer_id\":\"$reviewer_id\"}" \
    > "$cookie_dir/account-race-assignment.json"
) &
account_assignment_pid=$!
sleep 1
request "$admin_cookie" PATCH "/admin/users/$reviewer_id/status" \
  '{"is_active":false}' > /dev/null
wait "$account_assignment_pid"

account_active_reviews="$(docker compose exec --no-TTY db psql \
  --username rubricflow --dbname rubricflow --tuples-only --no-align \
  --command "SELECT count(*) FROM review_assignments WHERE evaluation_id = '$account_race_evaluation_id' AND status IN ('assigned', 'in_progress');")"
test "$account_active_reviews" = "0"
reviewer_is_active="$(docker compose exec --no-TTY db psql \
  --username rubricflow --dbname rubricflow --tuples-only --no-align \
  --command "SELECT is_active FROM users WHERE id = '$reviewer_id';")"
test "$reviewer_is_active" = "f"

docker compose exec --no-TTY db psql --username rubricflow --dbname rubricflow \
  --set ON_ERROR_STOP=1 <<'SQL' > /dev/null
DROP TRIGGER phase_five_pause_review_insert ON review_assignments;
DROP FUNCTION phase_five_pause_review_insert();
SQL
