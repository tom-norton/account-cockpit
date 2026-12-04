"""Every threshold and point value the rules score uses, in one place.

The score is deliberately transparent: a CSM can read this file (or the
"How the score works" panel in the app) and predict exactly why an account
is on today's list. Tuning happens here, never inline in scoring.py.
"""

# Usage trend: last 4 complete weeks vs the 4 weeks before that.
USAGE_DROP_SEVERE = -0.30      # <= -30% -> severe decline
USAGE_DROP_MODERATE = -0.15    # <= -15% -> moderate decline
POINTS_USAGE_SEVERE = 30
POINTS_USAGE_MODERATE = 15

# Seat utilisation: avg weekly active users (last 4 weeks) / contracted seats.
UTILISATION_LOW = 0.40
UTILISATION_SOFT = 0.60
POINTS_UTILISATION_LOW = 15
POINTS_UTILISATION_SOFT = 8
UTILISATION_EXPANSION = 0.95   # at or above -> expansion opportunity
POINTS_EXPANSION = 15

# New customers who haven't adopted yet: tenure under this many days
# with utilisation under ONBOARDING_UTILISATION.
ONBOARDING_WINDOW_DAYS = 120
ONBOARDING_UTILISATION = 0.50
POINTS_ONBOARDING_DRIFT = 25

# Support load.
POINTS_OPEN_P1 = 30
OPEN_TICKETS_HEAVY = 3
POINTS_TICKETS_HEAVY = 10

# Renewal window.
RENEWAL_NEAR_DAYS = 60
RENEWAL_UPCOMING_DAYS = 120
POINTS_RENEWAL_NEAR = 20
POINTS_RENEWAL_UPCOMING = 10

# CSM sentiment (the human read on the account).
SENTIMENTS = ["Positive", "Neutral", "Concerned"]
POINTS_SENTIMENT = {"Positive": 0, "Neutral": 5, "Concerned": 25}

# Coverage: days since the CSM last logged a touch.
NO_TOUCH_DAYS = 45
POINTS_NO_TOUCH = 10

# Tiers.
TIER_ACT = "Act today"
TIER_WATCH = "Watch"
TIER_HEALTHY = "Healthy"
TIER_ACT_MIN = 40
TIER_WATCH_MIN = 20

# Exec check-in is reserved for larger accounts.
EXEC_ARR_MIN = 100_000

SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]
