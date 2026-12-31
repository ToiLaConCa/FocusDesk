/**
 * FocusDeskGuide - The "(i)" reading/note guide and the 3-step intro tour (CONTRACT C39).
 * Uses two <dialog> elements in index.html (#guideDialog and #tourDialog) opened with showModal().
 */
(function (root) {
  "use strict";

  const TOUR_TITLES = [
    "Offline hoàn toàn",
    "Nạp tài liệu hoặc note tay",
    "Ôn theo lịch SM-2",
  ];

  const calm = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function deepActiveElement() {
    let el = document.activeElement;
    while (el && el.shadowRoot && el.shadowRoot.activeElement) {
      el = el.shadowRoot.activeElement;
    }
    return el;
  }

  function restoreFocus(opener) {
    if (opener && opener.isConnected && typeof opener.focus === "function") {
      opener.focus({ preventScroll: true });
    }
  }

  function openDialog(dialog) {
    const opener = deepActiveElement();
    const wasInert = dialog.inert;
    dialog.inert = false;
    dialog.returnValue = "";
    dialog.showModal();
    return new Promise((resolve) => {
      dialog.addEventListener("close", () => {
        if (document.querySelector("body > .desk-host")) {
          dialog.inert = wasInert;
        }
        restoreFocus(opener);
        resolve(dialog.returnValue);
      }, { once: true });
    });
  }

  function animateStep(el) {
    if (!el || calm() || typeof el.animate !== "function") return;
    el.animate(
      [{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }],
      { duration: 220, easing: "cubic-bezier(0.16, 1, 0.3, 1)" }
    );
  }

  function open() {
    const dialog = document.getElementById("guideDialog");
    if (!dialog || dialog.open) return Promise.resolve();

    const body = dialog.querySelector(".guide-body");
    if (body) body.scrollTop = 0;

    const closeBtn = dialog.querySelector("[data-guide-close]");
    const done = openDialog(dialog);
    if (closeBtn) closeBtn.focus({ preventScroll: true });
    return done;
  }

  function tour() {
    const dialog = document.getElementById("tourDialog");
    if (!dialog || dialog.open) return Promise.resolve();

    const badgeEl = document.getElementById("tourStepBadge");
    const titleEl = document.getElementById("tourTitle");
    const nextBtn = document.getElementById("tourNextBtn");
    const steps = [...dialog.querySelectorAll("[data-tour-step]")];
    const dots = [...dialog.querySelectorAll(".tour-dot")];
    let step = 0;

    function render(animate) {
      if (badgeEl) badgeEl.textContent = `Bước ${step + 1}/${TOUR_TITLES.length}`;
      if (titleEl) titleEl.textContent = TOUR_TITLES[step];
      steps.forEach((el, idx) => {
        const active = idx === step;
        el.hidden = !active;
        if (active && animate) animateStep(el);
      });
      dots.forEach((dot, idx) => dot.classList.toggle("active", idx === step));
      if (nextBtn) nextBtn.textContent = step === TOUR_TITLES.length - 1 ? "Bắt đầu" : "Tiếp";
    }

    render(false);
    const done = openDialog(dialog);
    if (nextBtn) nextBtn.focus({ preventScroll: true });

    if (nextBtn) {
      nextBtn.onclick = () => {
        if (step < TOUR_TITLES.length - 1) {
          step += 1;
          render(true);
        } else {
          dialog.close("done");
        }
      };
    }
    return done;
  }

  function bind() {
    const guideDialog = document.getElementById("guideDialog");
    if (guideDialog) {
      guideDialog.querySelectorAll("[data-guide-close]").forEach((btn) => {
        btn.addEventListener("click", () => guideDialog.close("close"));
      });
      const replayBtn = document.getElementById("guideReplayTourBtn");
      if (replayBtn) {
        replayBtn.addEventListener("click", () => tour());
      }
    }

    const tourDialog = document.getElementById("tourDialog");
    if (tourDialog) {
      tourDialog.querySelectorAll("[data-tour-skip]").forEach((btn) => {
        btn.addEventListener("click", () => tourDialog.close("skip"));
      });
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bind, { once: true });
  } else {
    bind();
  }

  root.FocusDeskGuide = { open, tour };
})(window);
