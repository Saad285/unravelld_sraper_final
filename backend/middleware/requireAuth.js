const { supabase } = require('../config/supabaseClient')

// All onboarding routes require a valid session.
// Accepts the token from either the httpOnly access_token cookie (same-origin
// requests) or an Authorization: Bearer header (used when the frontend is
// served from a different origin/port, or opened via file://, where cookies
// don't survive the boundary).
async function requireAuth(req, res, next) {
  const token =
    req.cookies.access_token ||
    (req.headers.authorization?.startsWith('Bearer ')
      ? req.headers.authorization.slice(7)
      : null)

  if (!token) return res.status(401).json({ error: 'Not authenticated' })

  const { data, error } = await supabase.auth.getUser(token)
  if (error || !data.user) return res.status(401).json({ error: 'Invalid or expired session' })

  req.user = data.user
  next()
}

module.exports = requireAuth
