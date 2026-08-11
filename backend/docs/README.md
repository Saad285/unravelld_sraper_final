# Unravelld Backend & Auth — Progress Log & Technical Report

This document exists so that anyone (including future-you) can pick this project back
up after months away and understand: what exists, why it's built this way, what broke
during development, how each issue was diagnosed, and how it was fixed. It is written
chronologically — read top to bottom to relive the debugging session, or jump to
**"Architecture Reference"** for a pure snapshot of how things work today.

Last updated: 2026-08-11

---

## 1. System Overview

**Stack**

| Layer | Technology |
|---|---|
| Auth & Database | [Supabase](https://supabase.com) (Postgres + Supabase Auth, Google OAuth provider enabled) |
| Backend API | Node.js + Express 5 |
| Backend ↔ Supabase | `@supabase/supabase-js` v2, using the **service-role (secret) key** — bypasses Row Level Security, server-only |
| Frontend (auth/onboarding UI) | Static HTML/CSS/vanilla JS (no build step), served locally via VS Code **Live Server** |
| Frontend ↔ Supabase (Google OAuth only) | `@supabase/supabase-js` v2 loaded via CDN in the browser, using the **anon/public key** |
| Frontend ↔ Backend (everything else) | `fetch()` calls to `http://localhost:3000/api/...` |
| Main frontend shell | A Next.js app also exists at `frontend/` but is currently an empty scaffold — the actual auth/onboarding UI (`frontend/auth_onboarding_ui/`) is static HTML sitting inside it, not yet wired into Next's routing |

**Why two different Supabase keys are used in two different places** is important enough
to repeat here: the **secret/service-role key** (`sb_secret_...`) can bypass every
security rule in the database and must only ever run on the server (`backend/.env`,
loaded via `config/supabaseClient.js`). The **anon/public key** (`sb_publishable_...`)
is safe to ship to the browser because it's still constrained by Supabase's Row Level
Security policies — that's the one `frontend/auth_onboarding_ui/config.js` uses for the
client-side Google sign-in flow.

**Why there are two separate auth paths (email/password vs Google)**

- Email/password: browser → `fetch()` → Express backend → Supabase (service-role key).
  The backend sets httpOnly cookies (`access_token`, `refresh_token`) and also returns
  the access token in the JSON response so the frontend can additionally store it in
  `localStorage` as `ss_token` (needed because cookies don't survive a `file://` origin,
  see §2.1).
- Google OAuth: browser → Supabase directly (via `supabase-js`, anon key) → Google →
  back to Supabase → back to the browser with a session. The backend is not involved in
  this handshake at all; the frontend just takes the resulting `session.access_token`
  and stores it the same way (`localStorage.ss_token`), so both paths end up
  interchangeable from the onboarding page's point of view.

---

## 2. Chronological Issue Log

Each entry: what was observed → root cause → fix. Kept in the order things actually
surfaced during development, because later issues sometimes only make sense in light of
earlier ones.

### 2.1 — Videos not rendering, and Google login dumping to "Cannot GET /" with a raw token in the URL

**Symptom:** Opening `auth.html` by double-clicking it (`file://` in the browser) — the
background videos never appeared, and clicking "Continue with Google" eventually landed
on `localhost:3000/#access_token=...` showing a bare "Cannot GET /" page from Express.

**Root causes (two separate bugs, same symptom cluster):**
1. `onboarding.html`/`auth.html` use WebGL (`water_overlay.js`) to sample the background
   video as a texture. Browsers block WebGL from reading local video files loaded over
   `file://` — this is a browser security restriction, not a code bug. The project's own
   `auth_onboarding_ui/README.md` already documented this requirement, it just hadn't
   been followed.
2. Supabase's OAuth redirect (`redirectTo`) cannot reliably target a `file://` URL. When
   it can't honor the requested redirect, Supabase falls back to the project's
   **Site URL**, which was set to `http://localhost:3000` — the *backend* API server, not
   the frontend. Express has no route registered at `/` (only `/api/auth/*` and
   `/api/onboarding/*`), hence "Cannot GET /". The access token was sitting exposed in
   the URL fragment because no `supabase-js` client was ever running on that page to
   catch and clear it — normally the SDK strips it automatically once processed.

**Fix:** Serve the frontend over real HTTP (VS Code Live Server, port 5500) instead of
`file://`. See §3 for exact run instructions.

### 2.2 — Client-side code shipping the Supabase secret key

**Symptom (found during review, not reported by the user):** `auth.html` had the
Supabase **service-role/secret key** hardcoded directly in a `<script>` tag, used to
construct the client-side `supabase-js` client for Google sign-in.

**Why this matters:** that key bypasses Row Level Security entirely — anyone opening
"View Source" on the page would get full read/write access to every table in the
database, not just auth. The file was also tracked in its own nested git repo
(`frontend/auth_onboarding_ui`, remote referenced in its README as
`github.com/Saad285/unravelld_ui`), so the key was at risk of being exposed publicly
too.

**Fix:**
- Created `frontend/auth_onboarding_ui/config.js` (gitignored) holding
  `window.SUPABASE_URL` / `window.SUPABASE_ANON_KEY`, loaded via a `<script>` tag before
  `auth.html`'s inline script. `auth.html` now reads from `window.SUPABASE_*` instead of
  hardcoded literals.
- Added `config.example.js` (committed) as a template for anyone cloning the repo.
- Added a `.gitignore` in that folder excluding `config.js`.
- Swapped the key itself for the **anon/public** key — the correct key for browser code.
- Added `SUPABASE_ANON_KEY` to `backend/.env` too, since `routes/auth.js`
  (`forgot-password`) was silently falling back to the *secret* key whenever the anon
  key env var was missing.
- **Outstanding action for the project owner:** rotate the exposed secret key in the
  Supabase dashboard, since it lived in a client-side file for an unknown period before
  this fix.

### 2.3 — "Failed to fetch" on email/password sign-in (after moving to Live Server)

**Symptom:** Once serving via Live Server, Google's flow progressed further, but
signing in with a valid, existing email/password now failed client-side with a generic
`Failed to fetch`.

**Root cause:** `backend/server.js`'s CORS allowlist only matched
`^http://localhost(:\d+)?$`. VS Code Live Server's default host is `127.0.0.1`, not
`localhost` — a *different origin* as far as the browser's CORS enforcement is
concerned. The preflight/request was silently blocked before it ever reached Express,
which is exactly the failure mode `fetch()` reports as "Failed to fetch" (no HTTP
response to show a status code for).

**Fix:** Widened the regex to
`^http://(localhost|127\.0\.0\.1)(:\d+)?$` in `server.js`.

### 2.4 — Google sign-in "worked" (redirected to Google, came back) but landed back on the login screen instead of onboarding

**Root cause:** `supabase-js` fires an `INITIAL_SESSION` event — not `SIGNED_IN` — when
it detects a session from the URL hash on page load (which is exactly what happens
right after the Google redirect completes). `auth.html`'s `onAuthStateChange` listener
only checked for `event === 'SIGNED_IN'`, so it silently ignored the real session and
never redirected to `onboarding.html`.

**Fix:** Listen for both `SIGNED_IN` and `INITIAL_SESSION`, and added a
`sbClient.auth.getSession()` fallback call on load in case the event fires before the
listener is attached (a known race in some browsers/timings).

### 2.5 — `bad_oauth_state` error, redirected to `localhost:3000/?error=...`

**Root cause, two contributing factors:**
1. **Site URL** in Supabase (Authentication → URL Configuration) was still set to
   `http://localhost:3000`. This field is *separate* from the "Redirect URLs" allowlist
   — Supabase falls back to it for error pages and whenever it can't otherwise determine
   where to send the user, which is why every failure kept surfacing on the backend's
   "Cannot GET /" page regardless of what the frontend requested.
2. One of the configured Redirect URLs used a single `*` wildcard
   (`http://127.0.0.1:5500/*`), which in Supabase's matching syntax only matches **one**
   path segment. The actual page lives several segments deep
   (`/frontend/auth_onboarding_ui/auth.html`), so it never matched. `**` matches across
   multiple segments and was already correctly used for the `localhost:5500` entry.
3. The underlying `bad_oauth_state` error itself (state/CSRF token issued at the start
   of the OAuth flow not found when Google redirected back) was most likely caused by
   testing across two different origins that a browser treats as separate storage
   contexts — `127.0.0.1:5500` vs `localhost:5500` — where the state saved under one
   origin isn't visible when the flow resumes on the other.

**Fix:** Standardized on **`http://localhost:5500`** everywhere — set as the Supabase
Site URL, used consistently as the Live Server host, and matched by the existing
`http://localhost:5500/**` Redirect URL entry. Also advised removing/cleaning the
now-unneeded `127.0.0.1` and `localhost:3000` entries to reduce future confusion.

### 2.6 — Loading `auth.html` skips straight to `onboarding.html`

This turned out to be **expected behavior**, not a bug: once §2.4's fix landed, any page
load of `auth.html` checks for an *existing* Supabase session via `getSession()`. If
Google sign-in had already succeeded earlier in that browser (session persisted in
`localStorage` by `supabase-js`, `persistSession: true` by default), the page correctly
recognizes the user as already authenticated and forwards them on — exactly what should
happen for a returning logged-in user. To force the login screen again during testing:
clear `localStorage` (`localStorage.clear()` in DevTools console) or use an
Incognito/Private window.

### 2.7 — Session lifetime differs by sign-in method (flagged, not yet fixed)

Investigated while answering "how long does a login last":

- **Google OAuth sessions:** effectively indefinite. `supabase-js` auto-refreshes
  (`autoRefreshToken: true` by default) using the persisted refresh token, silently, in
  the background, for as long as the browser storage isn't cleared.
- **Email/password sessions:** the backend issues an `access_token` cookie valid for
  **1 hour** and a `refresh_token` cookie valid for **30 days** (`authController.js`),
  but **nothing in the frontend ever calls `POST /api/auth/refresh`**. In practice this
  means an email/password user's session silently stops working after exactly one hour
  — `ss_token` is still sitting in `localStorage` looking valid, but every subsequent
  API call will start returning 401s with no obvious explanation to the user.

**Status:** identified, not yet fixed. Proposed fix (not yet implemented): have the
frontend call `/api/auth/refresh` proactively before the hour is up, or transparently
retry once via `/api/auth/refresh` whenever a request comes back 401.

### 2.8 — Backend refactor to a layered/clean architecture

The backend originally had all Supabase calls, validation, and route handlers written
inline inside `routes/auth.js` and `routes/onboarding.js`, with the Supabase client
re-instantiated separately in three different files (`routes/auth.js` twice,
`routes/onboarding.js` once), plus a fourth, **dead**, unused copy of an auth-checking
middleware in `middleware/requireAuth.js` that referenced an environment variable
(`SUPABASE_SERVICE_ROLE_KEY`) that doesn't even exist in `.env` — it was never imported
anywhere; `routes/onboarding.js` had its own working copy defined inline instead.

**What changed:**

```
backend/
  config/
    supabaseClient.js        NEW — single source of the `supabase` (service-role)
                              and `supabaseAnon` clients, previously duplicated 3x
  controllers/
    authController.js        NEW — signup, signin, forgotPassword, refresh, signout
    onboardingController.js  NEW — saveBasics, saveColors, saveMeasurements,
                              saveSkinTone, addFamilyMember, getFamilyMembers,
                              deleteFamilyMember, getProfile, completeOnboarding
  middleware/
    requireAuth.js           REPLACED — the dead/broken copy was deleted; the one
                              real implementation (previously inline in
                              routes/onboarding.js) now lives here as the single
                              source of truth
  routes/
    auth.js                  SLIMMED — now only maps HTTP verb + path → controller
                              function, no business logic
    onboarding.js             SLIMMED — same, plus applies requireAuth per-route
  server.js                  UNCHANGED
```

**Why this structure:** standard layered separation — `routes` describe *what
endpoints exist*, `controllers` describe *what each endpoint does*, `middleware`
describes *cross-cutting checks* (auth), and `config` centralizes *how we talk to
external services*. Nothing outside of this reorganization changed: every validation
rule, status code, response shape, and endpoint path is identical to before.

**How it was verified:** every new/changed file was checked with `node --check`
(syntax), then the server was actually booted and hit with real requests:
- `POST /api/auth/signin` with bad credentials → `401` (unchanged)
- `GET /api/onboarding/family-members` with no token → `401 {"error":"Not authenticated"}` (unchanged)
- `GET /` → `404 Cannot GET /` (unchanged — confirms no new root route was accidentally added)

---

## 3. How To Run Everything (current, correct procedure)

1. **Backend:**
   ```
   cd backend
   node server.js
   ```
   Listens on `http://localhost:3000`. Restart it after any `.env` or code change — it
   is not hot-reloaded.

2. **Frontend (auth/onboarding UI):** in VS Code, right-click
   `frontend/auth_onboarding_ui/auth.html` directly (not the repo root) → **"Open with
   Live Server."** Confirm the browser address bar shows
   `http://localhost:5500/frontend/auth_onboarding_ui/auth.html` — use `localhost`, not
   `127.0.0.1` (see §2.5 for why this matters).

3. **Supabase Dashboard settings that must match the above:**
   - **Authentication → URL Configuration → Site URL:** `http://localhost:5500`
   - **Authentication → URL Configuration → Redirect URLs:** must include
     `http://localhost:5500/**` (double-star wildcard, matches any path under that
     host/port)

4. **Secrets that must be filled in locally (never committed):**
   - `backend/.env` — `SUPABASE_URL`, `SUPABASE_KEY` (secret/service-role),
     `SUPABASE_ANON_KEY`
   - `frontend/auth_onboarding_ui/config.js` — `SUPABASE_URL`, `SUPABASE_ANON_KEY`
     (anon/public key only — see §2.2 for why the secret key must never go here)

---

## 4. Architecture Reference

### 4.1 Backend endpoints

| Method | Path | Controller function | Auth required |
|---|---|---|---|
| POST | `/api/auth/signup` | `authController.signup` | No |
| POST | `/api/auth/signin` | `authController.signin` | No |
| POST | `/api/auth/forgot-password` | `authController.forgotPassword` | No |
| POST | `/api/auth/refresh` | `authController.refresh` | Refresh token cookie |
| POST | `/api/auth/signout` | `authController.signout` | Access token cookie |
| POST | `/api/onboarding/basics` | `onboardingController.saveBasics` | Yes |
| POST | `/api/onboarding/colors` | `onboardingController.saveColors` | Yes |
| POST | `/api/onboarding/measurements` | `onboardingController.saveMeasurements` | Yes |
| POST | `/api/onboarding/skin-tone` | `onboardingController.saveSkinTone` | Yes |
| POST | `/api/onboarding/family-member` | `onboardingController.addFamilyMember` | Yes |
| GET | `/api/onboarding/family-members` | `onboardingController.getFamilyMembers` | Yes |
| DELETE | `/api/onboarding/family-member/:id` | `onboardingController.deleteFamilyMember` | Yes |
| GET | `/api/onboarding/profile` | `onboardingController.getProfile` | Yes |
| POST | `/api/onboarding/complete` | `onboardingController.completeOnboarding` | Yes |

"Auth required" is enforced by `middleware/requireAuth.js`, which accepts a token from
either the `access_token` httpOnly cookie (same-origin requests) or an
`Authorization: Bearer <token>` header (used by the frontend today, since Live Server
and the backend are different origins/ports and cookies don't reliably cross that
boundary in this setup).

### 4.2 Where things live

```
backend/
  .env                        Secrets — gitignored at repo root
  server.js                   Express app entrypoint, CORS + middleware wiring, port 3000
  config/supabaseClient.js    Supabase client instances (service-role + anon)
  middleware/requireAuth.js   Auth-gate for onboarding routes
  controllers/authController.js
  controllers/onboardingController.js
  routes/auth.js
  routes/onboarding.js
  docs/README.md              This file

frontend/
  auth_onboarding_ui/
    auth.html                 Login / signup / forgot-password views + Google OAuth
    onboarding.html            5-step onboarding wizard
    config.js                  Gitignored — Supabase URL + anon key for browser use
    config.example.js          Committed template for config.js
    .gitignore                 Excludes config.js
    auth-videos/                Background video loops (bg_1..bg_7.mp4)
    auth_particles.js, water_overlay.js   WebGL background effects
```

---

## 5. Open Items / Known Gaps

- Email/password sessions expire after 1 hour with no automatic refresh (§2.7) —
  needs a fix.
- The Supabase **secret** key was exposed client-side for an unknown period before
  §2.2's fix; it should be rotated in the Supabase dashboard if that hasn't happened
  yet.
- The Next.js app at `frontend/` is an empty scaffold — the static
  `auth_onboarding_ui` currently lives inside it but isn't integrated as actual Next
  pages/routes. Decide whether to keep it standalone (served via Live Server, as now)
  or migrate it into the Next app properly.
- Supabase Redirect URLs list still has leftover unused entries
  (`http://localhost:3000`, `http://localhost:3000/auth/callback`,
  `http://127.0.0.1:5500/*`, and an exact-path onboarding entry) that can be deleted
  now that everything is standardized on `http://localhost:5500/**`.
