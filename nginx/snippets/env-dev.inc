# dev variant: never indexed (also robots.txt Disallow and a robots meta tag).
add_header X-Robots-Tag "noindex, nofollow" always;
# No Google analytics on dev (no Google Tag Manager or Google Analytics hosts); the API origin takes the cookieless
# visit counts (D-031).
add_header Content-Security-Policy "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self' https://api.heygenda.dev; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests" always;
