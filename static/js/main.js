(function () {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function getCsrfToken() {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (match) return decodeURIComponent(match[1]);
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  function getCurrency() {
    return (document.body && document.body.dataset && document.body.dataset.currency) || "₹";
  }

  window.BuildBack = {
    getCsrfToken,
    getCurrency,
    reducedMotion,
  };

  // Apply dynamic chart bar widths cleanly without inline style template interpolation
  document.querySelectorAll("[data-width-pct]").forEach((el) => {
    const pct = parseFloat(el.dataset.widthPct);
    if (!Number.isNaN(pct)) {
      el.style.width = `${Math.max(0, Math.min(100, pct))}%`;
    }
  });

  // Topbar shadow on scroll
  const header = document.getElementById("site-header");
  if (header) {
    const syncHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 12);
    };
    syncHeader();
    window.addEventListener("scroll", syncHeader, { passive: true });
  }

  // Quick search icon button -> focus Browse input or navigate to Browse
  const quickSearchBtn = document.getElementById("quick-search-btn");
  if (quickSearchBtn) {
    quickSearchBtn.addEventListener("click", () => {
      const browseInput = document.getElementById("filter-q");
      if (browseInput) {
        browseInput.focus();
        browseInput.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "center" });
      } else if (quickSearchBtn.dataset.browseUrl) {
        window.location.href = quickSearchBtn.dataset.browseUrl;
      }
    });
  }

  // Mobile slide-in menu
  const menuToggle = document.getElementById("menu-toggle");
  const menuClose = document.getElementById("menu-close");
  const drawer = document.getElementById("mobile-drawer");
  const backdrop = document.getElementById("mobile-backdrop");

  function setDrawerOpen(open) {
    if (!drawer || !backdrop || !menuToggle) return;
    drawer.classList.toggle("is-open", open);
    drawer.setAttribute("aria-hidden", open ? "false" : "true");
    menuToggle.setAttribute("aria-expanded", open ? "true" : "false");
    backdrop.hidden = !open;
    document.body.style.overflow = open ? "hidden" : "";
    if (open && menuClose) menuClose.focus();
  }

  if (menuToggle && drawer) {
    menuToggle.addEventListener("click", () => setDrawerOpen(true));
    if (menuClose) menuClose.addEventListener("click", () => setDrawerOpen(false));
    if (backdrop) backdrop.addEventListener("click", () => setDrawerOpen(false));
    drawer.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setDrawerOpen(false));
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && drawer.classList.contains("is-open")) {
        setDrawerOpen(false);
        menuToggle.focus();
      }
    });
  }

  // User dropdown menu
  const userBtn = document.getElementById("user-menu-btn");
  const userDropdown = document.getElementById("user-dropdown");
  if (userBtn && userDropdown) {
    userBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = userDropdown.hidden;
      userDropdown.hidden = !willOpen;
      userBtn.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    document.addEventListener("click", () => {
      if (!userDropdown.hidden) {
        userDropdown.hidden = true;
        userBtn.setAttribute("aria-expanded", "false");
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !userDropdown.hidden) {
        userDropdown.hidden = true;
        userBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  // Dismiss flash messages
  document.querySelectorAll(".flash-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const flash = btn.closest(".flash");
      if (flash) flash.remove();
    });
  });

  // Policy placeholder links in footer
  document.querySelectorAll("[data-policy-note]").forEach((link) => {
    link.addEventListener("click", (e) => {
      e.preventDefault();
      window.alert(link.getAttribute("data-policy-note"));
    });
  });

  // Smooth scroll for same-page hash anchors
  document.querySelectorAll('a[href*="#"]').forEach((anchor) => {
    anchor.addEventListener("click", (e) => {
      const url = new URL(anchor.href, window.location.origin);
      if (url.pathname !== window.location.pathname || !url.hash) return;
      const target = document.querySelector(url.hash);
      if (!target) return;
      e.preventDefault();
      target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth" });
    });
  });

  // Fade-up reveal via IntersectionObserver
  const reveals = document.querySelectorAll(".reveal");
  if (reveals.length) {
    if (reducedMotion || !("IntersectionObserver" in window)) {
      reveals.forEach((el) => el.classList.add("is-visible"));
    } else {
      const revealObserver = new IntersectionObserver(
        (entries, observer) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              observer.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.1 }
      );
      reveals.forEach((el) => revealObserver.observe(el));
    }
  }

  // Count-up animation on KPI numbers
  const countEls = document.querySelectorAll("[data-countup]");
  if (countEls.length) {
    const animateCount = (el) => {
      if (el.dataset.counted === "1") return;
      el.dataset.counted = "1";
      const target = parseInt(el.dataset.countup, 10) || 0;
      const suffix = el.dataset.suffix || "";
      if (reducedMotion || target <= 0) {
        el.textContent = `${target}${suffix}`;
        return;
      }
      const duration = 700;
      const start = performance.now();
      const tick = (now) => {
        const progress = Math.min((now - start) / duration, 1);
        const eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = `${Math.round(target * eased)}${suffix}`;
        if (progress < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    };

    if ("IntersectionObserver" in window) {
      const statObs = new IntersectionObserver(
        (entries, obs) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              animateCount(entry.target);
              obs.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.25 }
      );
      countEls.forEach((el) => statObs.observe(el));
    } else {
      countEls.forEach(animateCount);
    }
  }
})();
