const { supabase, supabaseAnon } = require('../config/supabaseClient')

const cookieOptions = {
  httpOnly: true,       // JS can't read it — blocks XSS token theft
  secure: false,         // set to true in production (requires HTTPS)
  sameSite: 'lax',       // 'none' + secure:true if frontend/backend are on different domains
  path: '/'
}

function setAuthCookies(res, session) {
  res.cookie('access_token', session.access_token, {
    ...cookieOptions,
    maxAge: 60 * 60 * 1000 // 1 hour, matches Supabase's default access token life
  })
  res.cookie('refresh_token', session.refresh_token, {
    ...cookieOptions,
    maxAge: 30 * 24 * 60 * 60 * 1000 // 30 days
  })
}

// POST /api/auth/signup
async function signup(req, res) {
  const { email, password, name } = req.body
  const { data, error } = await supabase.auth.signUp({
    email, password,
    options: { data: { full_name: name } }
  })
  if (error) return res.status(400).json({ error: error.message })

  if (data.session) setAuthCookies(res, data.session)
  res.json({ user: data.user, needsConfirmation: !data.session, access_token: data.session?.access_token || null })
}

// POST /api/auth/signin
async function signin(req, res) {
  const { email, password } = req.body
  const { data, error } = await supabase.auth.signInWithPassword({ email, password })
  if (error) return res.status(401).json({ error: error.message })

  setAuthCookies(res, data.session)
  res.json({ user: data.user, access_token: data.session.access_token })
}

// POST /api/auth/forgot-password — sends Supabase magic reset link to the user's email
async function forgotPassword(req, res) {
  const { email } = req.body
  if (!email) return res.status(400).json({ error: 'Email is required' })

  const { error } = await supabaseAnon.auth.resetPasswordForEmail(email, {
    redirectTo: `${req.headers.origin || 'http://localhost:5500'}/reset-password.html`
  })
  // Always return 200 — never reveal whether the email exists (security best practice)
  if (error) console.error('[forgot-password]', error.message)
  res.json({ message: 'If that email exists, a reset link has been sent.' })
}

// POST /api/auth/refresh
async function refresh(req, res) {
  const refresh_token = req.cookies.refresh_token
  if (!refresh_token) return res.status(401).json({ error: 'No refresh token' })

  const { data, error } = await supabase.auth.refreshSession({ refresh_token })
  if (error) return res.status(401).json({ error: error.message })

  setAuthCookies(res, data.session)
  res.json({ user: data.user })
}

// POST /api/auth/signout
async function signout(req, res) {
  const token = req.cookies.access_token
  if (token) await supabase.auth.admin.signOut(token)

  res.clearCookie('access_token', cookieOptions)
  res.clearCookie('refresh_token', cookieOptions)
  res.json({ message: 'Signed out' })
}

module.exports = { signup, signin, forgotPassword, refresh, signout }
