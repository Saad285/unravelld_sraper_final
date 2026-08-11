require('dotenv').config()
const express = require('express')
const cors = require('cors')
const cookieParser = require('cookie-parser')
const authRoutes = require('./routes/auth')
const onboardingRoutes = require('./routes/onboarding')

const app = express()

app.use(cors({
  origin: (origin, callback) => {
    // Allow: Live Server (5500) on either localhost or 127.0.0.1, any localhost/127.0.0.1 port, and direct file:// opens (origin = null)
    const allowed = !origin || origin === 'null' || /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin)
    allowed ? callback(null, true) : callback(new Error('CORS blocked'))
  },
  credentials: true
}))
app.use(express.json())
app.use(cookieParser())

app.use('/api/auth', authRoutes)
app.use('/api/onboarding', onboardingRoutes)

app.listen(3000, () => console.log('Server running on port 3000'))