// Hey Genda public site: theme, menus, footer year, the use-case gallery, FAQ accordion, templates and article search.
// Analytics (if enabled) is loaded separately by build.py. Loaded synchronously in <head> so the theme is applied
// before the first paint (inline scripts are blocked by the CSP).
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.remove("no-js");
  root.classList.add("js");

  // ---- Theme: System (default), Light or Dark; stored only in this browser (THEME-GUIDELINES).
  var THEME_KEY = "a1.theme";
  var darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  function storedTheme() {
    try { var v = window.localStorage.getItem(THEME_KEY); return v === "light" || v === "dark" ? v : "system"; }
    catch (e) { return "system"; } // storage blocked: follow the system
  }
  function effective(choice) {
    return choice === "system" ? (darkQuery && darkQuery.matches ? "dark" : "light") : choice;
  }
  // Product screenshots: load only the set for the effective theme (the other one when the visitor switches).
  function loadShots(theme) {
    var nodes = document.querySelectorAll(".shot--" + theme + " [data-srcset], .shot--" + theme + " img[data-src]");
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.hasAttribute("data-srcset")) { el.setAttribute("srcset", el.getAttribute("data-srcset")); el.removeAttribute("data-srcset"); }
      if (el.hasAttribute("data-src")) { el.setAttribute("src", el.getAttribute("data-src")); el.removeAttribute("data-src"); }
    }
  }
  function applyTheme(choice) {
    var theme = effective(choice);
    if (document.readyState !== "loading") loadShots(theme);
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-theme-choice", choice);
    root.style.colorScheme = theme;
    var buttons = document.querySelectorAll("[data-theme-choice]");
    for (var i = 0; i < buttons.length; i++) {
      if (buttons[i] !== root) buttons[i].setAttribute("aria-pressed", String(buttons[i].getAttribute("data-theme-choice") === choice));
    }
  }
  applyTheme(storedTheme());
  if (darkQuery) {
    var onSystem = function () { if (storedTheme() === "system") applyTheme("system"); };
    if (darkQuery.addEventListener) darkQuery.addEventListener("change", onSystem);
    else if (darkQuery.addListener) darkQuery.addListener(onSystem);
  }
  // Another tab changed the choice.
  window.addEventListener("storage", function (event) { if (event.key === THEME_KEY) applyTheme(storedTheme()); });
  // Plans: annual / monthly cadence (AL1-SPEC-0023 §3.1). Annual is the default; no reload, no stored choice.
  document.addEventListener("click", function (event) {
    var button = event.target && event.target.closest ? event.target.closest("[data-cadence-choice]") : null;
    if (!button) return;
    var cadence = button.getAttribute("data-cadence-choice");
    var choices = document.querySelectorAll("[data-cadence-choice]");
    for (var i = 0; i < choices.length; i++) choices[i].setAttribute("aria-pressed", String(choices[i].getAttribute("data-cadence-choice") === cadence));
    var prices = document.querySelectorAll("[data-cadence]");
    for (var j = 0; j < prices.length; j++) {
      if (prices[j].getAttribute("data-cadence") === cadence) prices[j].removeAttribute("hidden");
      else prices[j].setAttribute("hidden", "");
    }
  });

  // The Downloads section moved to /downloads/. Fragments never reach the server, so links to the old home page
  // anchor (/#download, /#downloads) are handed over here; without JavaScript the anchor shows a link instead.
  if ((location.pathname === "/" || location.pathname === "/index.html") && /^#downloads?$/i.test(location.hash)) {
    location.replace("/downloads/");
    return;
  }

  document.addEventListener("DOMContentLoaded", function () {
    loadShots(root.getAttribute("data-theme") || "light");
    var header = document.querySelector(".site-header");
    var toggle = document.querySelector(".menu-toggle");
    var nav = document.getElementById("primary-nav");
    var desktop = window.matchMedia("(min-width: 1024px)");

    function isOpen() {
      return toggle.getAttribute("aria-expanded") === "true";
    }

    function setOpen(open, returnFocus) {
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      nav.classList.toggle("is-open", open);
      if (open) {
        var first = nav.querySelector("a, button");
        if (first) first.focus();
      } else if (returnFocus) {
        toggle.focus();
      }
    }

    if (toggle && nav) {
      toggle.addEventListener("click", function () {
        setOpen(!isOpen(), true);
      });

      // Close after choosing a destination, on Escape, and on a click or tap outside the menu.
      nav.addEventListener("click", function (event) {
        if (event.target.closest("a") && isOpen()) setOpen(false, false);
      });
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && isOpen()) setOpen(false, true);
      });
      document.addEventListener("click", function (event) {
        if (isOpen() && !nav.contains(event.target) && !toggle.contains(event.target)) setOpen(false, false);
      });
      // Keep keyboard focus inside the open menu (Tab past the last link returns to the toggle).
      nav.addEventListener("keydown", function (event) {
        if (event.key !== "Tab" || !isOpen()) return;
        var items = nav.querySelectorAll("a, button");
        var last = items[items.length - 1];
        if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          toggle.focus();
        }
      });
      var onBreakpoint = function () {
        if (desktop.matches && isOpen()) setOpen(false, false);
      };
      if (desktop.addEventListener) desktop.addEventListener("change", onBreakpoint);
      else if (desktop.addListener) desktop.addListener(onBreakpoint);
    }

    if (header) {
      var onScroll = function () {
        header.classList.toggle("is-scrolled", window.scrollY > 4);
      };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    }

    var year = document.querySelector("[data-year]");
    if (year) year.textContent = String(new Date().getFullYear());

    setUpThemeSwitch();
    setUpUseCases();
    setUpAccordions();
    setUpDownloads();
    setUpTemplates();
    setUpArticles();
    setUpPrompts();
    setUpClickEvents();
  });

  // Privacy-aware events (Landing V4 §9): only ids and categories, never text, addresses or list contents. They go
  // to Google Tag Manager's queue, which exists only where analytics is configured and loads only after consent.
  function track(event, attrs) {
    if (!Array.isArray(window.dataLayer)) return;
    var payload = { event: event };
    for (var key in attrs) payload[key] = attrs[key];
    window.dataLayer.push(payload);
  }

  function viewport() {
    var w = window.innerWidth;
    return w < 768 ? "mobile" : w < 1024 ? "tablet" : "desktop";
  }

  function reducedMotion() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function setUpThemeSwitch() {
    applyTheme(storedTheme());
    document.addEventListener("click", function (event) {
      var button = event.target.closest && event.target.closest("button[data-theme-choice]");
      if (!button) return;
      var choice = button.getAttribute("data-theme-choice");
      try {
        if (choice === "system") window.localStorage.removeItem(THEME_KEY);
        else window.localStorage.setItem(THEME_KEY, choice);
      } catch (e) { /* storage blocked: the choice lasts for this page only */ }
      applyTheme(choice);
    });
  }

  // The 14 example lists in a gallery of whole cards: 3 per page on wide screens, 2 on tablets, 1 on phones, chosen
  // from the real width of the gallery. Arrows, dots, arrow keys and swipe change the page; nothing rotates by itself.
  // Ticks update the count at once and are kept for this browser session only (never sent anywhere).
  function setUpUseCases() {
    var section = document.getElementById("use-cases");
    if (!section) return;
    var STATE_KEY = "a1.useCases";
    var state = {};
    try { state = JSON.parse(window.sessionStorage.getItem(STATE_KEY) || "{}") || {}; } catch (e) { state = {}; }

    function refresh(card) {
      var done = card.querySelectorAll('input[type="checkbox"]:checked').length;
      card.querySelector("[data-count]").textContent = done + " of 5 done";
      card.querySelector(".uc-progress").value = done;
      return done;
    }
    section.querySelectorAll(".uc-card").forEach(function (card) {
      card.querySelectorAll('input[type="checkbox"]').forEach(function (box) {
        var id = box.getAttribute("data-task");
        if (Object.prototype.hasOwnProperty.call(state, id)) box.checked = !!state[id];
      });
      refresh(card);
    });
    section.addEventListener("change", function (event) {
      var box = event.target;
      if (!box.matches || !box.matches('input[type="checkbox"]')) return;
      state[box.getAttribute("data-task")] = box.checked;
      try { window.sessionStorage.setItem(STATE_KEY, JSON.stringify(state)); } catch (e) { /* session only */ }
      var card = box.closest(".uc-card");
      var done = refresh(card);
      track("use_case_task_toggled", { scenario_id: card.getAttribute("data-scenario"), completed_count: done });
    });
    section.addEventListener("click", function (event) {
      var link = event.target.closest && event.target.closest("[data-scenario-cta]");
      if (link) track("use_case_demo_clicked", { scenario_id: link.getAttribute("data-scenario-cta") });
    });

    var gallery = section.querySelector("[data-gallery]");
    if (gallery) setUpGallery(gallery);
  }

  function setUpGallery(gallery) {
    var viewportEl = gallery.querySelector(".gallery-viewport");
    var trackEl = gallery.querySelector(".gallery-track");
    var cards = Array.prototype.slice.call(trackEl.children);
    var prev = gallery.querySelector("[data-gallery-prev]");
    var next = gallery.querySelector("[data-gallery-next]");
    var dots = gallery.querySelector("[data-gallery-dots]");
    var status = gallery.querySelector("[data-gallery-status]");
    var page = 0, perPage = 1;

    function columns() {
      var width = viewportEl.clientWidth;
      return width >= 960 ? 3 : width >= 600 ? 2 : 1;
    }
    function pages() { return Math.ceil(cards.length / perPage); }
    function render(focusDot) {
      var count = pages();
      page = Math.max(0, Math.min(page, count - 1));
      trackEl.style.setProperty("--per-page", String(perPage));
      var gap = parseFloat(getComputedStyle(trackEl).columnGap) || 0;
      var offset = page * (trackEl.clientWidth + gap);
      trackEl.style.transform = "translateX(" + (-offset) + "px)";
      cards.forEach(function (card, i) {
        var visible = i >= page * perPage && i < (page + 1) * perPage;
        card.toggleAttribute("inert", !visible);
        card.setAttribute("aria-hidden", String(!visible));
      });
      prev.disabled = page === 0;
      next.disabled = page >= count - 1;
      var first = page * perPage + 1, last = Math.min((page + 1) * perPage, cards.length);
      status.textContent = (first === last ? first : first + "–" + last) + " of " + cards.length;
      if (dots.children.length !== count) {
        dots.textContent = "";
        for (var i = 0; i < count; i++) {
          var dot = document.createElement("button");
          dot.type = "button";
          dot.className = "gallery-dot";
          dot.setAttribute("aria-label", "Page " + (i + 1) + " of " + count);
          dot.setAttribute("data-page", String(i));
          dots.appendChild(dot);
        }
      }
      Array.prototype.forEach.call(dots.children, function (dot, i) {
        dot.setAttribute("aria-current", String(i === page));
        if (focusDot && i === page) dot.focus();
      });
    }
    function go(target, focusDot) { page = target; render(focusDot); }
    function layout() {
      var first = page * perPage;
      perPage = columns();
      page = Math.floor(first / perPage);
      render(false);
    }

    prev.addEventListener("click", function () { go(page - 1); });
    next.addEventListener("click", function () { go(page + 1); });
    dots.addEventListener("click", function (event) {
      var dot = event.target.closest && event.target.closest("[data-page]");
      if (dot) go(Number(dot.getAttribute("data-page")), true);
    });
    viewportEl.addEventListener("keydown", function (event) {
      if (event.target !== viewportEl) return;
      if (event.key === "ArrowRight") { event.preventDefault(); go(page + 1); }
      else if (event.key === "ArrowLeft") { event.preventDefault(); go(page - 1); }
      else if (event.key === "Home") { event.preventDefault(); go(0); }
      else if (event.key === "End") { event.preventDefault(); go(pages() - 1); }
    });
    var startX = null, startY = null;
    viewportEl.addEventListener("pointerdown", function (event) {
      if (event.pointerType === "mouse") return;
      startX = event.clientX; startY = event.clientY;
    });
    viewportEl.addEventListener("pointerup", function (event) {
      if (startX === null) return;
      var dx = event.clientX - startX, dy = event.clientY - startY;
      startX = null;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) go(page + (dx < 0 ? 1 : -1));
    });
    viewportEl.addEventListener("pointercancel", function () { startX = null; });
    var timer = null;
    window.addEventListener("resize", function () { clearTimeout(timer); timer = setTimeout(layout, 100); });
    layout();

    if ("IntersectionObserver" in window) {
      var seen = false;
      new IntersectionObserver(function (entries) {
        if (!seen && entries[0].isIntersecting) { seen = true; track("use_case_section_view", { page: "home", viewport_category: viewport() }); }
      }, { threshold: 0.4 }).observe(gallery);
    }
  }

  // FAQ: disclosure buttons; one or more answers can be open.
  function setUpAccordions() {
    document.querySelectorAll("[data-accordion] .acc-button").forEach(function (button) {
      var panel = document.getElementById(button.getAttribute("aria-controls"));
      if (!panel) return;
      button.addEventListener("click", function () {
        var open = button.getAttribute("aria-expanded") !== "true";
        button.setAttribute("aria-expanded", String(open));
        panel.hidden = !open;
      });
    });
  }

  // Downloads: an optional hint for the visitor's platform from coarse browser hints; every option stays visible.
  function setUpDownloads() {
    var page = document.querySelector(".downloads-page");
    if (!page) return;
    var ua = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.userAgent || "";
    var guess = /android/i.test(ua) ? "android" : /windows/i.test(ua) ? "windows" : "";
    var card = guess && document.getElementById(guess);
    if (card && card.getAttribute("data-status") === "available") {
      card.classList.add("is-suggested");
      var label = card.querySelector(".download-suggested");
      if (label) label.hidden = false;
    }
    var source = document.referrer && document.referrer.indexOf(location.origin) === 0 ? "site" : document.referrer ? "external" : "direct";
    track("downloads_page_view", { entry_source: source, viewport_category: viewport() });
  }

  // Filter cards by a search box and optional category chips; announce the count.
  function filterCards(cards, query, category, countEl, noun) {
    var shown = 0;
    cards.forEach(function (card) {
      var text = card.getAttribute("data-search") || "";
      var match = (!query || text.indexOf(query) !== -1) && (!category || card.getAttribute("data-category") === category);
      var item = card.closest("li") || card;
      if (match) { item.removeAttribute("data-hidden-by-filter"); shown++; } else { item.setAttribute("data-hidden-by-filter", ""); }
    });
    if (countEl) countEl.textContent = shown === cards.length ? "" : shown + " of " + cards.length + " " + noun;
    return shown;
  }

  // Templates: search, category, reset, copy checklist. Nothing is sent or imported without the visitor's action.
  function setUpTemplates() {
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-template-card]"));
    if (!cards.length) return;
    var bar = document.querySelector("[data-template-filters]");
    var search = document.querySelector("[data-template-search]");
    var count = document.querySelector("[data-template-count]");
    var category = "";
    if (bar) {
      bar.hidden = false;
      var apply = function () { filterCards(cards, search.value.trim().toLowerCase(), category, count, "templates"); };
      search.addEventListener("input", apply);
      bar.addEventListener("click", function (event) {
        var chip = event.target.closest && event.target.closest("[data-filter]");
        if (!chip) return;
        category = chip.getAttribute("data-filter");
        bar.querySelectorAll("[data-filter]").forEach(function (c) { c.setAttribute("aria-pressed", String(c === chip)); });
        apply();
      });
    }
    cards.forEach(function (card) {
      var id = card.getAttribute("data-template-card");
      var reset = card.querySelector("[data-template-reset]");
      var copy = card.querySelector("[data-copy-template]");
      if (reset) {
        reset.hidden = false;
        reset.addEventListener("click", function () {
          card.querySelectorAll('input[type="checkbox"]').forEach(function (box) { box.checked = false; });
        });
      }
      if (copy && navigator.clipboard) {
        copy.hidden = false;
        copy.addEventListener("click", function () {
          var text = card.querySelector("[data-template-text]").textContent;
          navigator.clipboard.writeText(text).then(function () {
            copy.textContent = "Copied";
            track("template_copied", { template_id: id });
          });
        });
      }
      var details = card.querySelector("details");
      if (details) details.addEventListener("toggle", function () {
        if (details.open) track("template_preview", { template_id: id });
      });
    });
  }

  // Plan for me prompt ideas (AL1-SPEC-0021 §6): copy the exact text, search and filter the library. Nothing is sent
  // anywhere: the events carry the prompt and article ids only, never the text.
  function setUpPrompts() {
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-prompt-card]"));
    if (!cards.length) return;
    var ids = function (card) {
      return { prompt_id: card.getAttribute("data-prompt-card"), article_id: card.getAttribute("data-prompt-article") || "" };
    };
    cards.forEach(function (card) {
      var copy = card.querySelector("[data-copy-prompt]");
      var status = card.querySelector("[data-prompt-status]");
      if (copy && navigator.clipboard) {
        copy.hidden = false;
        copy.addEventListener("click", function () {
          navigator.clipboard.writeText(card.querySelector("[data-prompt-text]").textContent).then(function () {
            status.textContent = "Prompt copied. Paste it into Plan for me.";
            track("prompt_copy", ids(card));
          }, function () {
            status.textContent = "Copying is blocked here: select the prompt and copy it.";
          });
        });
      }
      var cta = card.querySelector("[data-prompt-cta]");
      if (cta) cta.addEventListener("click", function () { track("magic_list_cta_click", ids(card)); });
    });
    var bar = document.querySelector("[data-prompt-filters]");
    var search = document.querySelector("[data-prompt-search]");
    if (!bar || !search) return;
    bar.hidden = false;
    var count = document.querySelector("[data-prompt-count]");
    var empty = document.querySelector("[data-prompt-empty]");
    var category = "";
    var apply = function () {
      var shown = filterCards(cards, search.value.trim().toLowerCase(), category, count, "prompts");
      if (empty) empty.hidden = shown !== 0;
    };
    search.addEventListener("input", apply);
    bar.addEventListener("click", function (event) {
      var chip = event.target.closest && event.target.closest("[data-filter]");
      if (!chip) return;
      category = chip.getAttribute("data-filter");
      bar.querySelectorAll("[data-filter]").forEach(function (c) { c.setAttribute("aria-pressed", String(c === chip)); });
      apply();
    });
  }

  // Articles: search the listed articles (published ones only are built); record which article is read.
  function setUpArticles() {
    var view = document.querySelector("[data-article-view]");
    if (view) track("article_view", { article_slug: view.getAttribute("data-article-view") });
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-article]"));
    var bar = document.querySelector("[data-article-filters]");
    var search = document.querySelector("[data-article-search]");
    if (!cards.length || !bar || !search) return;
    bar.hidden = false;
    var count = document.querySelector("[data-article-count]");
    search.addEventListener("input", function () {
      filterCards(cards, search.value.trim().toLowerCase(), "", count, "articles");
    });
  }

  // Clicks on calls to action: which one and where, never more. A click is not a completed download or install.
  function setUpClickEvents() {
    document.addEventListener("click", function (event) {
      var out = event.target.closest && event.target.closest("[data-outbound-tool]");
      if (out) {
        // To-do discovery pages (AL1-SPEC-0018 §10): which tool and where, never the address itself.
        track("comparison_outbound_click", { tool_id: out.getAttribute("data-outbound-tool"),
          page_id: out.getAttribute("data-resource") || "", section_id: out.getAttribute("data-section") || "" });
        return;
      }
      var imp = event.target.closest && event.target.closest("[data-template-import]");
      if (imp) {
        var props = { template_id: imp.getAttribute("data-template-import") };
        if (imp.hasAttribute("data-template-article")) props.article_id = imp.getAttribute("data-template-article");
        track("template_import_click", props);
        return;
      }
      var el = event.target.closest && event.target.closest("[data-cta], [data-platform-cta], [data-acquire]");
      if (!el) return;
      if (el.hasAttribute("data-resource")) {
        track("resource_cta_clicked", { cta_id: el.getAttribute("data-cta"), page_id: el.getAttribute("data-resource"),
          section_id: el.getAttribute("data-section") || "" });
        return;
      }
      if (el.getAttribute("data-cta") === "template-use") {
        track("template_use", { template_id: el.getAttribute("data-template") });
        return;
      }
      if (el.hasAttribute("data-acquire")) {
        var card = el.closest(".download-card");
        track("download_acquisition_clicked", {
          platform_id: el.getAttribute("data-acquire"),
          release_channel: card && card.querySelector(".download-channel") ? "dev" : "default",
          action_type: el.getAttribute("data-action")
        });
      } else if (el.hasAttribute("data-platform-cta")) {
        track("platform_cta_clicked", { platform_id: el.getAttribute("data-platform-cta") });
      } else {
        var cta = el.getAttribute("data-cta");
        track(cta === "sign-in" ? "auth_started" : "landing_cta_clicked",
          cta === "sign-in" ? { entry_point: "landing_header" } : { cta_id: cta, section_id: el.getAttribute("data-section") || "" });
      }
    });
  }
})();
