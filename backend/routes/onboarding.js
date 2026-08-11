const express = require('express')
const router = express.Router()
const requireAuth = require('../middleware/requireAuth')
const onboardingController = require('../controllers/onboardingController')

// All onboarding routes require a valid session — see middleware/requireAuth.js
router.post('/basics', requireAuth, onboardingController.saveBasics)
router.post('/colors', requireAuth, onboardingController.saveColors)
router.post('/measurements', requireAuth, onboardingController.saveMeasurements)
router.post('/skin-tone', requireAuth, onboardingController.saveSkinTone)

router.post('/family-member', requireAuth, onboardingController.addFamilyMember)
router.get('/family-members', requireAuth, onboardingController.getFamilyMembers)
router.delete('/family-member/:id', requireAuth, onboardingController.deleteFamilyMember)

router.get('/profile', requireAuth, onboardingController.getProfile)
router.post('/complete', requireAuth, onboardingController.completeOnboarding)

module.exports = router
