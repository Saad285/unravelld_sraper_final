// Copy this file to config.js and fill in your real values.
// config.js is gitignored — it's the one that actually gets loaded by auth.html.
//
// Get these from: Supabase Dashboard -> Settings -> API
//   SUPABASE_URL        -> "Project URL"
//   SUPABASE_ANON_KEY    -> "anon" / "publishable" key (starts with sb_publishable_ or is a long JWT)
//
// NEVER put the "service_role" / "secret" key (sb_secret_...) here — that key
// bypasses all database security rules and must only ever be used in backend
// code (see backend/.env), never in a file served to the browser.

window.SUPABASE_URL = 'https://YOUR_PROJECT_REF.supabase.co';
window.SUPABASE_ANON_KEY = 'YOUR_ANON_PUBLIC_KEY';
