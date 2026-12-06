# Repeated in every location that sets its own headers (nginx drops inherited add_header otherwise).
# The Content-Security-Policy is per variant (env-dev.inc, env-prod.inc): only prod allows Google Tag Manager.
add_header X-Content-Type-Options "nosniff" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), interest-cohort=()" always;
add_header X-Frame-Options "DENY" always;
