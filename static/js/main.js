(function () {
  "use strict";

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function getCsrfToken() {
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (match) return decodeURIComponent(match[1]);
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : "";
  }

  window.BuildBack = {
    getCsrfToken,
    reducedMotion,
  };

  // Sticky header transparency over hero -> solid on scroll
  const header = document.getElementById("site-header");
  if (header && header.classList.contains("site-header--hero")) {
    const syncHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 36);
    };
    syncHeader();
    window.addEventListener("scroll", syncHeader, { passive: true });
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
        { threshold: 0.12 }
      );
      reveals.forEach((el) => revealObserver.observe(el));
    }
  }

  // Active nav highlight for Home section anchors via IntersectionObserver
  const sectionLinks = document.querySelectorAll("[data-section-link]");
  const homeNavLink = document.querySelector("[data-nav-home]");
  if (sectionLinks.length && "IntersectionObserver" in window) {
    const tracked = [];
    sectionLinks.forEach((link) => {
      const id = link.getAttribute("data-section-link");
      const sec = id ? document.getElementById(id) : null;
      if (sec) tracked.push({ sec, link });
    });

    if (tracked.length) {
      const sectionObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            const match = tracked.find((t) => t.sec === entry.target);
            if (!match) return;
            if (entry.isIntersecting) {
              sectionLinks.forEach((l) => l.classList.remove("is-active"));
              if (homeNavLink) homeNavLink.classList.remove("is-active");
              match.link.classList.add("is-active");
            } else {
              match.link.classList.remove("is-active");
              const anyActive = Array.from(sectionLinks).some((l) => l.classList.contains("is-active"));
              if (!anyActive && homeNavLink && window.location.pathname === "/") {
                homeNavLink.classList.add("is-active");
              }
            }
          });
        },
        { rootMargin: "-35% 0px -45% 0px", threshold: 0.05 }
      );
      tracked.forEach(({ sec }) => sectionObserver.observe(sec));
    }
  }

  // Count-up animation for hero stats bar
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
      const duration = 900;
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
        { threshold: 0.3 }
      );
      countEls.forEach((el) => statObs.observe(el));
    } else {
      countEls.forEach(animateCount);
    }
  }

  // Arrow nudge helper for keyboard focus
  document.querySelectorAll(".arrow-link").forEach((el) => {
    el.addEventListener("mouseenter", () => el.classList.add("is-nudged"));
    el.addEventListener("mouseleave", () => el.classList.remove("is-nudged"));
  });
})();
