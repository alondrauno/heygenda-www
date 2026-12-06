# dev variant: never indexed (also robots.txt Disallow and a robots meta tag).
add_header X-Robots-Tag "noindex, nofollow" always;
# No analytics on dev: the site's own origin only (no Google Tag Manager or Google Analytics hosts).
add_header Content-Security-Policy "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'; upgrade-insecure-requests" always;
