# Authentication architecture

## Account and role model

RubricFlow has no public registration endpoint. The initial Admin is created with the idempotent bootstrap command, and authenticated Admins can create Annotator and Reviewer accounts. The strict account roles are:

- `admin`: manages accounts and workspaces and accesses only Admin routes. Organization Owner and Admin membership are both held by an authenticated Admin account.
- `annotator`: accesses only Annotator routes.
- `reviewer`: accesses only Reviewer routes.

The API checks the current database record on every authenticated request. Disabling an account therefore blocks an otherwise unexpired access token. Password hashes and refresh-token hashes are never included in response schemas.

## Token lifecycle

Successful login creates a short-lived JWT access token and a cryptographically random opaque refresh token. Browser clients receive both as HttpOnly, SameSite=Lax cookies. The frontend keeps no token in local storage.

Refresh rotates the opaque token on every use. The previous token is revoked and linked to its replacement. Reuse of a revoked token is treated as theft and revokes every active token in the same family. Logout revokes the refresh-token family and removes both cookies. Access tokens are not server-side session records and remain usable until their short expiry unless the account is disabled.

## Annotator inactivity enforcement

Only an authenticated account whose database role is `annotator` has an inactivity limit. The browser records keyboard, click, touch, form, throttled mouse/scroll, and route-navigation activity. At eight idle minutes it presents a blocking, focus-managed warning with a live two-minute countdown. At ten minutes it gives a pending evaluation autosave a bounded opportunity to finish, logs out, clears the session cookies, and redirects to login with an inactivity explanation.

The browser sends meaningful activity to `POST /auth/activity`. Background API traffic, token refresh, polling, and evaluation autosave never call this endpoint and therefore do not extend inactivity. Clicking **Stay signed in** calls the same server continuation endpoint and resets the browser clock only after success.

PostgreSQL stores `last_activity_at` on the rotating refresh-token family. Rotation copies this timestamp without advancing it. An Annotator refresh or continuation at or after ten idle minutes revokes every active token in the family, clears both cookies, returns `401`, and writes an `annotator_idle_timeout` audit event. Admin, Organization Owner/Admin membership, and Reviewer sessions retain the ordinary refresh-token lifetime.

Annotator tabs synchronize activity, warning state, successful continuation, and logout through `BroadcastChannel`. The shared last-activity timestamp also allows a newly opened tab to join the current idle window. Browser local storage contains only this timestamp, never an access token, refresh token, or user data.

## Admin bootstrap

Run migrations first, then set:

- `ADMIN_BOOTSTRAP_EMAIL`
- `ADMIN_BOOTSTRAP_USERNAME`
- `ADMIN_BOOTSTRAP_PASSWORD`

Run `python -m rubricflow_api.bootstrap_admin` in the API environment. Re-running with the same Admin returns successfully without creating another user. Conflicting email or username assignments fail safely.
Remove the bootstrap password from the runtime environment after the initial account is created.

## Environment variables

- `DATABASE_URL`: SQLAlchemy PostgreSQL connection URL.
- `JWT_SIGNING_SECRET`: strong signing secret; required with no application default.
- `JWT_ALGORITHM`: JWT algorithm, default `HS256`.
- `ACCESS_TOKEN_MINUTES`: access-token lifetime, default 15.
- `REFRESH_TOKEN_DAYS`: refresh-token lifetime, default 7.
- `AUTH_COOKIE_SECURE`: must be `true` behind production HTTPS.
- `CORS_ORIGINS`: comma-separated trusted browser origins; do not use `*` with credentials.
- `LOGIN_RATE_LIMIT_ATTEMPTS` and `LOGIN_RATE_LIMIT_WINDOW_SECONDS`: basic per-process login throttling.
- `ADMIN_BOOTSTRAP_*`: initial Admin inputs used only by the bootstrap command.
- `NEXT_PUBLIC_API_URL`: browser-visible API origin.

## Audit events

The API records successful and failed logins, refreshes, refresh-token reuse, Annotator idle expiry, logout, worker creation, and account activation/deactivation. Audit rows contain actor/subject identifiers where applicable, event outcome, timestamp, and client IP. They never contain passwords, JWTs, raw refresh tokens, or token hashes.

## Production security requirements

1. Generate independent, high-entropy database and JWT secrets through a secret manager. Never deploy the example values.
2. Serve the frontend and API only over HTTPS and set `AUTH_COOKIE_SECURE=true`.
3. Restrict `CORS_ORIGINS` to exact trusted origins.
4. Prefer same-site frontend and API deployment. SameSite=Lax mitigates common cross-site requests, but deployments that require cross-site cookies must add a dedicated CSRF-token design before changing SameSite policy.
5. Replace the in-memory login limiter with a shared Redis or gateway limit when running multiple API processes or replicas.
6. Rotate the JWT signing secret using a documented key-rotation procedure. Existing access tokens signed by a removed key will become invalid.
7. Protect audit data with retention controls and access logging, and monitor refresh-token reuse events.
8. Run Alembic migrations before serving traffic and back up PostgreSQL before production schema changes.
