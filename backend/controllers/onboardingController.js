const { supabase } = require('../config/supabaseClient')

const HEX_REGEX = /^#[0-9A-Fa-f]{6}$/
const ALLOWED_RELATIONSHIPS = ['Spouse', 'Child', 'Sibling']

// ─────────────────────────────────────────────────────────────────────────────
// STEP 1 — Basics: name, age, gender
// POST /api/onboarding/basics
// Body: { full_name, age, gender }
// ─────────────────────────────────────────────────────────────────────────────
async function saveBasics(req, res) {
  const { full_name, age, gender } = req.body

  if (!full_name || !gender) {
    return res.status(400).json({ error: 'full_name and gender are required' })
  }
  if (age !== undefined && (age < 1 || age > 120)) {
    return res.status(400).json({ error: 'Age must be between 1 and 120' })
  }

  const { error } = await supabase
    .from('user_profiles')
    .upsert({
      user_id:   req.user.id,
      full_name: full_name.trim(),
      age:       age ? parseInt(age) : null,
      gender:    gender.trim(),
      updated_at: new Date().toISOString()
    }, { onConflict: 'user_id' })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Basics saved' })
}

// ─────────────────────────────────────────────────────────────────────────────
// STEP 2 — Color Palette: favourite & avoided colors (hex codes, max 5 each)
// POST /api/onboarding/colors
// Body: { favorite_colors: ['#hex1', ...], avoid_colors: ['#hex1', ...] }
// ─────────────────────────────────────────────────────────────────────────────
async function saveColors(req, res) {
  const { favorite_colors = [], avoid_colors = [] } = req.body

  if (!Array.isArray(favorite_colors) || !Array.isArray(avoid_colors)) {
    return res.status(400).json({ error: 'favorite_colors and avoid_colors must be arrays' })
  }
  if (favorite_colors.length > 5 || avoid_colors.length > 5) {
    return res.status(400).json({ error: 'Maximum 5 colors allowed per palette' })
  }
  if ([...favorite_colors, ...avoid_colors].some(c => !HEX_REGEX.test(c))) {
    return res.status(400).json({ error: 'All colors must be valid hex codes (e.g. #FF5733)' })
  }

  const { error } = await supabase
    .from('user_profiles')
    .upsert({
      user_id:         req.user.id,
      favorite_colors: favorite_colors,   // TEXT[] — stored as exact hex strings
      avoid_colors:    avoid_colors,
      updated_at:      new Date().toISOString()
    }, { onConflict: 'user_id' })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Color palette saved' })
}

// ─────────────────────────────────────────────────────────────────────────────
// STEP 3 — Measurements: height (cm), waist / chest / inseam (inches)
// POST /api/onboarding/measurements
// Body: { height_cm, waist_in, chest_in, inseam_in }
// ─────────────────────────────────────────────────────────────────────────────
async function saveMeasurements(req, res) {
  const { height_cm, waist_in, chest_in, inseam_in } = req.body

  const inRange = (v, min, max) => v === null || v === undefined || (v >= min && v <= max)

  if (!inRange(height_cm, 120, 220)) return res.status(400).json({ error: 'Height must be 120–220 cm' })
  if (!inRange(waist_in,  20,  60))  return res.status(400).json({ error: 'Waist must be 20–60 in' })
  if (!inRange(chest_in,  26,  62))  return res.status(400).json({ error: 'Chest must be 26–62 in' })
  if (!inRange(inseam_in, 24,  38))  return res.status(400).json({ error: 'Inseam must be 24–38 in' })

  const { error } = await supabase
    .from('user_profiles')
    .upsert({
      user_id:   req.user.id,
      height_cm: height_cm ? parseFloat(height_cm) : null,
      waist_in:  waist_in  ? parseFloat(waist_in)  : null,
      chest_in:  chest_in  ? parseFloat(chest_in)  : null,
      inseam_in: inseam_in ? parseFloat(inseam_in) : null,
      updated_at: new Date().toISOString()
    }, { onConflict: 'user_id' })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Measurements saved' })
}

// ─────────────────────────────────────────────────────────────────────────────
// STEP 4 — Skin Tone: upload selfie → extract dominant skin hex
// POST /api/onboarding/skin-tone  (multipart — handled via base64 for simplicity)
// Body: { skin_tone_hex }  (frontend passes extracted hex after local analysis,
//        or we store the raw upload URL if you plug in Supabase Storage later)
// ─────────────────────────────────────────────────────────────────────────────
async function saveSkinTone(req, res) {
  const { skin_tone_hex } = req.body

  if (skin_tone_hex && !HEX_REGEX.test(skin_tone_hex)) {
    return res.status(400).json({ error: 'skin_tone_hex must be a valid hex code' })
  }

  const { error } = await supabase
    .from('user_profiles')
    .upsert({
      user_id:       req.user.id,
      skin_tone_hex: skin_tone_hex || null,
      updated_at:    new Date().toISOString()
    }, { onConflict: 'user_id' })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Skin tone saved' })
}

// ─────────────────────────────────────────────────────────────────────────────
// STEP 5 — Family Members
// POST /api/onboarding/family-member
// Body: { name, relationship }  (relationship: Spouse | Child | Sibling)
// ─────────────────────────────────────────────────────────────────────────────
async function addFamilyMember(req, res) {
  const { name, relationship } = req.body

  if (!name || !relationship) {
    return res.status(400).json({ error: 'name and relationship are required' })
  }
  if (!ALLOWED_RELATIONSHIPS.includes(relationship)) {
    return res.status(400).json({ error: `relationship must be one of: ${ALLOWED_RELATIONSHIPS.join(', ')}` })
  }

  const { data, error } = await supabase
    .from('family_members')
    .insert({
      user_id:      req.user.id,
      name:         name.trim(),
      relationship: relationship,
    })
    .select()
    .single()

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Family member added', member: data })
}

// GET /api/onboarding/family-members — fetch all members for current user
async function getFamilyMembers(req, res) {
  const { data, error } = await supabase
    .from('family_members')
    .select('*')
    .eq('user_id', req.user.id)
    .order('created_at', { ascending: true })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ members: data })
}

// DELETE /api/onboarding/family-member/:id — remove a member
async function deleteFamilyMember(req, res) {
  const { error } = await supabase
    .from('family_members')
    .delete()
    .eq('id', req.params.id)
    .eq('user_id', req.user.id)   // ensure users can only delete their own members

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Family member removed' })
}

// ─────────────────────────────────────────────────────────────────────────────
// GET /api/onboarding/profile — fetch full profile for the logged-in user
// ─────────────────────────────────────────────────────────────────────────────
async function getProfile(req, res) {
  const { data: profile, error: pe } = await supabase
    .from('user_profiles')
    .select('*')
    .eq('user_id', req.user.id)
    .single()

  const { data: members, error: me } = await supabase
    .from('family_members')
    .select('*')
    .eq('user_id', req.user.id)
    .order('created_at', { ascending: true })

  if (pe && pe.code !== 'PGRST116') return res.status(500).json({ error: pe.message })
  if (me) return res.status(500).json({ error: me.message })

  res.json({ profile: profile || null, family_members: members || [] })
}

// ─────────────────────────────────────────────────────────────────────────────
// COMPLETE — mark onboarding as finished
// POST /api/onboarding/complete
// ─────────────────────────────────────────────────────────────────────────────
async function completeOnboarding(req, res) {
  const { error } = await supabase
    .from('user_profiles')
    .upsert({
      user_id:             req.user.id,
      onboarding_complete: true,
      updated_at:          new Date().toISOString()
    }, { onConflict: 'user_id' })

  if (error) return res.status(500).json({ error: error.message })
  res.json({ message: 'Onboarding complete' })
}

module.exports = {
  saveBasics,
  saveColors,
  saveMeasurements,
  saveSkinTone,
  addFamilyMember,
  getFamilyMembers,
  deleteFamilyMember,
  getProfile,
  completeOnboarding
}
