/**
 * Draws the screens once before they are opened. The first drawing of a screen makes the graphics card translate its shaders
 * (about 180 ms for a lesson); done here, it does not hold the first frames of the screen itself.
 * The screens stay closed for the rest of the app: only the class "is-warming" shows them, all but transparent.
 */
(function (root) {
  "use strict";

  const PAGES_AFTER_MS = 1500; // the entrance of Trang chủ is over
  const BETWEEN_MS = 400; // two screens in one frame would be felt
  const frames = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

  async function drawOnce(el) {
    el.setAttribute("aria-hidden", "true"); // nor may a screen reader find it
    el.inert = el.classList.contains("page"); // the Tab key must not land there. A lesson makes only its sample inert
    el.classList.add("is-warming");
    await frames();
    el.classList.remove("is-warming");
    el.inert = false;
    el.removeAttribute("aria-hidden");
  }

  /** A sample question in the closed lesson screen. A real lesson opened meanwhile writes over it and stays. */
  async function lesson() {
    const body = document.getElementById("arenaBody");
    if (body.firstElementChild) return;
    const question = { question: "Câu mẫu để vẽ trước màn bài học?", options: ["Một", "Hai", "Ba", "Bốn"], is_review: true };
    body.innerHTML = quizCardHtml({ question, state: "open" }, {}, { tagHtml: '<span class="lesson-tag">Môn</span>', dayLabel: "Ngày 1", pos: 1, total: 10 });
    const sample = body.firstElementChild;
    sample.inert = true; // the sample alone: a real lesson opened meanwhile must take the keyboard
    await drawOnce(document.getElementById("studyModal"));
    if (sample.isConnected) body.replaceChildren();
  }

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  /** Trang chủ stands open with nothing over it. The mood question is waited for; whoever went on to another page needs no warming. */
  async function restingAtHome(snap) {
    for (;;) {
      if (!FocusDeskSession.isCurrent(snap) || (window._currentTabName || "home") !== "home") return false;
      if (!document.hidden && !document.querySelector(".desk-host, .modal-backdrop:not(.hidden)")) return true;
      await wait(PAGES_AFTER_MS);
    }
  }

  /** Luyện tập and Ghi chú with the person's own data, while Trang chủ stands still. */
  async function pages() {
    const snap = FocusDeskSession.snapshot();
    await wait(PAGES_AFTER_MS);
    if (!(await restingAtHome(snap)) || !state.subjects.some((s) => s.id === state.activeSubjectId)) return;
    if (!railDrawn()) { // someone who was there already has it drawn
      await loadPathPage({ preserveHint: true });
      if (window._currentTabName !== "path") pathPageLeft(); // nothing goes on watching a closed page
      if (!(await restingAtHome(snap))) return;
      await FocusDeskSession.continueIfCurrent(snap, () => drawOnce(document.getElementById("page-path")));
      await wait(BETWEEN_MS);
      if (!(await restingAtHome(snap))) return;
    }
    renderYearHeatmap();
    await FocusDeskSession.continueIfCurrent(snap, () => drawOnce(document.getElementById("page-notes")));
  }

  /** Góc học, once it is built (views/profile-page.js): one part at a time, the rest of the page stays hidden meanwhile. */
  async function corner(parts) {
    const snap = FocusDeskSession.snapshot();
    for (const part of parts) {
      await wait(BETWEEN_MS);
      if (!(await restingAtHome(snap))) return;
      part.forEach((el) => { el.style.visibility = "visible"; });
      await FocusDeskSession.continueIfCurrent(snap, () => drawOnce(document.getElementById("page-profile")));
      part.forEach((el) => { el.style.visibility = ""; });
    }
  }

  root.FocusDeskWarm = { lesson, pages, corner };
})(window);
