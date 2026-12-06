(function () {
  "use strict";

  var rootEl = document.documentElement;
  var rootPrefix = rootEl.getAttribute("data-root") || "";
  var searchIndex = Array.isArray(window.WIKI_SEARCH_INDEX) ? window.WIKI_SEARCH_INDEX : [];
  var bySlug = Object.create(null);
  searchIndex.forEach(function (item) {
    bySlug[item.slug] = item;
  });

  var SHIELD_RANK = { base: 1, route: 2, meta: 3 };

  /* ------------------------------------------------------------------------
     Theme Toggle
     ------------------------------------------------------------------------ */
  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", function () {
      var cur = rootEl.getAttribute("data-theme") === "dark" ? "dark" : "light";
      var next = cur === "dark" ? "light" : "dark";
      rootEl.setAttribute("data-theme", next);
      try {
        localStorage.setItem("7dl-wiki-theme", next);
      } catch (e) {}
    });
  }

  /* ------------------------------------------------------------------------
     Spoiler Shield
     ------------------------------------------------------------------------ */
  function setSpoilerOpen(spoilerEl, open) {
    var btn = spoilerEl.querySelector(".wiki-spoiler-toggle");
    var body = spoilerEl.querySelector(".wiki-spoiler-body");
    var state = spoilerEl.querySelector(".wiki-spoiler-state");
    if (!btn || !body) return;
    spoilerEl.setAttribute("data-spoiler-open", open ? "true" : "false");
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    body.hidden = !open;
    if (state) {
      state.textContent = open ? "Скрыть" : "Показать";
    }
  }

  function applySpoilerShield(level) {
    if (!SHIELD_RANK[level]) level = "base";
    rootEl.setAttribute("data-spoiler-shield", level);
    try {
      localStorage.setItem("7dl-wiki-spoiler-shield", level);
    } catch (e) {}

    document.querySelectorAll(".shield-btn").forEach(function (btn) {
      btn.classList.toggle("is-active", btn.getAttribute("data-shield-set") === level);
    });

    var allowedRank = SHIELD_RANK[level];
    document.querySelectorAll(".wiki-spoiler").forEach(function (sp) {
      var spLevel = sp.getAttribute("data-spoiler-level") || "route";
      var spRank = SHIELD_RANK[spLevel] || 2;
      // Only auto-reveal route/meta spoilers when user raises the shield;
      // base spoilers or <= shield rank open automatically when shield >= route.
      var shouldOpen = level === "base" ? false : spRank <= allowedRank;
      setSpoilerOpen(sp, shouldOpen);
    });
  }

  document.querySelectorAll(".wiki-spoiler-toggle").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var box = btn.closest(".wiki-spoiler");
      if (!box) return;
      var isOpen = box.getAttribute("data-spoiler-open") === "true";
      setSpoilerOpen(box, !isOpen);
    });
  });

  document.querySelectorAll(".shield-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applySpoilerShield(btn.getAttribute("data-shield-set") || "base");
    });
  });

  applySpoilerShield(rootEl.getAttribute("data-spoiler-shield") || "base");

  /* ------------------------------------------------------------------------
     Fandom Tabber & Infobox Image Tabs
     ------------------------------------------------------------------------ */
  document.querySelectorAll(".wiki-tabs").forEach(function (tabsWrap) {
    var buttons = tabsWrap.querySelectorAll(":scope > .wiki-tab-buttons .wiki-tab-btn");
    var panels = tabsWrap.querySelectorAll(":scope > .wiki-tab-panels > .wiki-tab-panel");
    buttons.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var targetId = btn.getAttribute("data-tab-target");
        buttons.forEach(function (b) {
          var active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", active ? "true" : "false");
        });
        panels.forEach(function (p) {
          var active = p.id === targetId;
          p.classList.toggle("is-active", active);
          p.hidden = !active;
        });
      });
    });
  });

  document.querySelectorAll(".pi-media-tabs").forEach(function (wrap) {
    var btns = wrap.querySelectorAll(".pi-image-tab-btn");
    var panels = wrap.querySelectorAll(".pi-media[data-pi-img-panel]");
    btns.forEach(function (btn) {
      btn.addEventListener("click", function () {
        var idx = btn.getAttribute("data-pi-img-idx");
        btns.forEach(function (b) {
          b.classList.toggle("is-active", b === btn);
        });
        panels.forEach(function (p) {
          p.classList.toggle("is-hidden", p.getAttribute("data-pi-img-panel") !== idx);
        });
      });
    });
  });

  /* ------------------------------------------------------------------------
     TOC & Navbox Collapsibles
     ------------------------------------------------------------------------ */
  var tocToggle = document.querySelector(".toc-toggle");
  var tocList = document.querySelector(".toc-list");
  if (tocToggle && tocList) {
    tocToggle.addEventListener("click", function () {
      var collapsed = tocList.classList.toggle("is-collapsed");
      tocToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      tocToggle.textContent = collapsed ? "[показать]" : "[скрыть]";
    });
  }

  document.querySelectorAll(".navbox-toggle").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var nb = btn.closest(".wiki-navbox");
      var body = nb ? nb.querySelector(".navbox-body") : null;
      if (!body) return;
      var collapsed = body.classList.toggle("is-collapsed");
      btn.setAttribute("aria-expanded", collapsed ? "false" : "true");
      btn.textContent = collapsed ? "[развернуть]" : "[свернуть]";
    });
  });

  /* ------------------------------------------------------------------------
     Mobile Nav & Dropdown Menus
     ------------------------------------------------------------------------ */
  var mobileNavBtn = document.getElementById("mobile-nav-toggle");
  var communityNav = document.getElementById("community-nav");
  if (mobileNavBtn && communityNav) {
    mobileNavBtn.addEventListener("click", function () {
      var open = communityNav.classList.toggle("is-open");
      mobileNavBtn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  document.querySelectorAll(".nav-dropdown-btn").forEach(function (btn) {
    btn.addEventListener("click", function (ev) {
      ev.stopPropagation();
      var item = btn.closest(".nav-item");
      if (!item) return;
      var wasOpen = item.classList.contains("is-open");
      document.querySelectorAll(".nav-item.is-open").forEach(function (other) {
        other.classList.remove("is-open");
      });
      if (!wasOpen) {
        item.classList.add("is-open");
        btn.setAttribute("aria-expanded", "true");
      } else {
        btn.setAttribute("aria-expanded", "false");
      }
    });
  });

  document.addEventListener("click", function () {
    document.querySelectorAll(".nav-item.is-open").forEach(function (item) {
      item.classList.remove("is-open");
      var b = item.querySelector(".nav-dropdown-btn");
      if (b) b.setAttribute("aria-expanded", "false");
    });
  });

  /* ------------------------------------------------------------------------
     Instant Client-Side Search
     ------------------------------------------------------------------------ */
  var searchInput = document.getElementById("wiki-search-input");
  var searchDropdown = document.getElementById("wiki-search-results");
  var selectedIdx = -1;

  function scoreItem(item, q) {
    var title = (item.title || "").toLowerCase();
    var aliases = (item.aliases || []).join(" ").toLowerCase();
    var cats = (item.categories || []).join(" ").toLowerCase();
    var headings = (item.headings || []).join(" ").toLowerCase();
    var body = ((item.summary || "") + " " + (item.excerpt || "")).toLowerCase();

    if (title === q) return 100;
    if (title.indexOf(q) === 0) return 80;
    if (title.indexOf(q) !== -1) return 60;
    if (aliases.indexOf(q) !== -1) return 50;
    if (headings.indexOf(q) !== -1) return 35;
    if (cats.indexOf(q) !== -1) return 25;
    if (body.indexOf(q) !== -1) return 10;
    return 0;
  }

  function closeSearch() {
    if (!searchDropdown || !searchInput) return;
    searchDropdown.hidden = true;
    searchInput.setAttribute("aria-expanded", "false");
    selectedIdx = -1;
  }

  function renderSearch(query) {
    if (!searchDropdown || !searchInput) return;
    var q = query.trim().toLowerCase();
    if (!q) {
      closeSearch();
      return;
    }

    var matches = searchIndex
      .map(function (item) {
        return { item: item, score: scoreItem(item, q) };
      })
      .filter(function (entry) {
        return entry.score > 0;
      })
      .sort(function (a, b) {
        return b.score - a.score;
      })
      .slice(0, 8);

    searchDropdown.innerHTML = "";
    selectedIdx = -1;

    if (!matches.length) {
      var empty = document.createElement("div");
      empty.className = "search-empty";
      empty.textContent = "Ничего не найдено по запросу «" + query.trim() + "».";
      searchDropdown.appendChild(empty);
    } else {
      matches.forEach(function (entry) {
        var it = entry.item;
        var a = document.createElement("a");
        a.className = "search-result-item";
        a.href = rootPrefix + "wiki/" + it.slug + ".html";

        var top = document.createElement("div");
        top.className = "search-res-top";

        var t = document.createElement("span");
        t.className = "search-res-title";
        t.textContent = it.title;

        var m = document.createElement("span");
        m.className = "search-res-meta";
        m.textContent = it.section_name + " • " + it.spoiler_badge;

        top.appendChild(t);
        top.appendChild(m);

        var snip = document.createElement("div");
        snip.className = "search-res-snippet";
        snip.textContent = it.summary || it.excerpt || "";

        a.appendChild(top);
        a.appendChild(snip);
        searchDropdown.appendChild(a);
      });
    }

    searchDropdown.hidden = false;
    searchInput.setAttribute("aria-expanded", "true");
  }

  if (searchInput && searchDropdown) {
    searchInput.addEventListener("input", function () {
      renderSearch(searchInput.value);
    });

    searchInput.addEventListener("focus", function () {
      if (searchInput.value.trim()) renderSearch(searchInput.value);
    });

    searchInput.addEventListener("keydown", function (ev) {
      var items = searchDropdown.querySelectorAll(".search-result-item");
      if (ev.key === "Escape") {
        closeSearch();
        searchInput.blur();
        return;
      }
      if (!items.length || searchDropdown.hidden) return;
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        selectedIdx = (selectedIdx + 1) % items.length;
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        selectedIdx = (selectedIdx - 1 + items.length) % items.length;
      } else if (ev.key === "Enter" && selectedIdx >= 0) {
        ev.preventDefault();
        items[selectedIdx].click();
        return;
      } else {
        return;
      }
      items.forEach(function (el, idx) {
        el.classList.toggle("is-selected", idx === selectedIdx);
      });
    });

    document.addEventListener("click", function (ev) {
      if (!ev.target.closest(".topbar-search")) {
        closeSearch();
      }
    });

    document.addEventListener("keydown", function (ev) {
      var tag = ev.target && ev.target.tagName;
      var editing = tag === "INPUT" || tag === "TEXTAREA" || ev.target.isContentEditable;
      if ((ev.key === "/" && !editing) || ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k")) {
        ev.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    });
  }

  /* ------------------------------------------------------------------------
     Wikilink Hover Preview Popover
     ------------------------------------------------------------------------ */
  var previewEl = document.getElementById("wiki-link-preview");
  var previewTimer = null;

  function hidePreview() {
    clearTimeout(previewTimer);
    if (previewEl) previewEl.hidden = true;
  }

  function showPreviewFor(linkEl) {
    if (!previewEl) return;
    var slug = linkEl.getAttribute("data-preview-slug");
    var data = slug ? bySlug[slug] : null;
    if (!data) return;

    previewEl.innerHTML = "";

    var meta = document.createElement("div");
    meta.className = "preview-meta";
    var secSpan = document.createElement("span");
    secSpan.textContent = data.type_label || data.section_name;
    var spSpan = document.createElement("span");
    spSpan.textContent = data.spoiler_badge || "";
    meta.appendChild(secSpan);
    meta.appendChild(spSpan);

    var title = document.createElement("div");
    title.className = "preview-title";
    title.textContent = data.title;

    var summary = document.createElement("p");
    summary.className = "preview-summary";
    summary.textContent = data.summary || data.excerpt || "";

    previewEl.appendChild(meta);
    previewEl.appendChild(title);
    previewEl.appendChild(summary);
    previewEl.hidden = false;

    var rect = linkEl.getBoundingClientRect();
    var popW = previewEl.offsetWidth || 310;
    var popH = previewEl.offsetHeight || 120;
    var left = Math.min(Math.max(12, rect.left), window.innerWidth - popW - 12);
    var top = rect.bottom + 8;
    if (top + popH > window.innerHeight - 12) {
      top = Math.max(12, rect.top - popH - 8);
    }
    previewEl.style.left = left + "px";
    previewEl.style.top = top + "px";
  }

  if (previewEl && window.matchMedia && window.matchMedia("(hover: hover)").matches) {
    document.addEventListener("mouseover", function (ev) {
      var link = ev.target.closest("a.wikilink[data-preview-slug]");
      if (!link) return;
      clearTimeout(previewTimer);
      previewTimer = setTimeout(function () {
        showPreviewFor(link);
      }, 220);
    });
    document.addEventListener("mouseout", function (ev) {
      if (ev.target.closest("a.wikilink[data-preview-slug]")) {
        hidePreview();
      }
    });
    window.addEventListener("scroll", hidePreview, { passive: true });
  }

  /* ------------------------------------------------------------------------
     Active Heading Highlight in Right-Rail TOC
     ------------------------------------------------------------------------ */
  var railLinks = document.querySelectorAll(".rail-toc-nav a[data-toc-target]");
  if (railLinks.length && "IntersectionObserver" in window) {
    var linkMap = Object.create(null);
    var headings = [];
    railLinks.forEach(function (a) {
      var id = a.getAttribute("data-toc-target");
      var h = id ? document.getElementById(id) : null;
      if (h) {
        linkMap[id] = a;
        headings.push(h);
      }
    });

    if (headings.length) {
      var observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              railLinks.forEach(function (a) {
                a.classList.remove("is-active");
              });
              var active = linkMap[entry.target.id];
              if (active) active.classList.add("is-active");
            }
          });
        },
        { rootMargin: "-70px 0px -75% 0px", threshold: 0 }
      );
      headings.forEach(function (h) {
        observer.observe(h);
      });
    }
  }
})();
