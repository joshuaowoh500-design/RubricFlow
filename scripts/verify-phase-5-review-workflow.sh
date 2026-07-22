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
