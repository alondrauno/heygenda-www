// Cookieless visit counts for the Hey Genda website (D-031). Runs for every visitor, before and without any consent
// choice, because it stores nothing and identifies no one:
//
// - no cookie, no localStorage or sessionStorage, no identifier of any kind;
// - one "view" when the page opens and one "leave" with the seconds the page was visible, sent to our own API with
//   navigator.sendBeacon (heygenda-backend POST /v1/web/visits);
// - only the path (no query), the referring site, campaign tags (utm_source, utm_medium, utm_campaign) and the kind
//   of screen (phone, tablet, desktop) are sent;
// - nothing is sent when the browser sends Global Privacy Control or Do Not Track.
//
// The API turns the request into a visitor token for the day that cannot be linked to other days (see the privacy
// policy). Loaded with data-endpoint from the build; without it, or without sendBeacon, nothing happens.
(function () {
  "use strict";
  var script = document.currentScript;
  var endpoint = script && script.getAttribute("data-endpoint");
  if (!endpoint || !navigator.sendBeacon) return;
  if (navigator.globalPrivacyControl === true || navigator.doNotTrack === "1") return;
  // Only on the site the endpoint belongs to (api.heygenda.dev counts heygenda.dev): local previews, test servers and
  // copies of the pages send nothing, because the API would refuse them anyway.
  var site;
  try { site = new URL(endpoint).hostname.replace(/^api\./, ""); } catch (e) { return; }
  if (location.hostname !== site && location.hostname !== "www." + site) return;

  var path = location.pathname;
  var params = new URLSearchParams(location.search);
  function tag(name) {
    var v = params.get(name);
    return v ? v.slice(0, 60) : "";
  }
  function device() {
    var w = window.innerWidth || 1024;
    return w < 600 ? "phone" : w < 1024 ? "tablet" : "desktop";
  }
  function send(body) {
    try {
      navigator.sendBeacon(endpoint, new Blob([JSON.stringify(body)], { type: "text/plain" }));
    } catch (e) { /* counting is best effort */ }
  }

  send({ k: "view", p: path, r: document.referrer || "", us: tag("utm_source"), um: tag("utm_medium"),
    uc: tag("utm_campaign"), d: device() });

  // Visible time only: a page left open in a background tab does not count as reading.
  var visibleMs = 0;
  var since = document.visibilityState === "visible" ? Date.now() : 0;
  var left = false;
  function pause() {
    if (since) { visibleMs += Date.now() - since; since = 0; }
  }
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") { if (!since) since = Date.now(); left = false; }
    else pause();
  });
  window.addEventListener("pagehide", function () {
    pause();
    if (left) return;
    left = true;
    send({ k: "leave", p: path, t: Math.min(1800, Math.round(visibleMs / 1000)) });
    visibleMs = 0;
  });
})();
