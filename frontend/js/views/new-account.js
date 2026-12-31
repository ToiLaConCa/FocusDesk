/**
 * FocusDeskNewAccount - The installed app while there is nothing to study: no course yet, or no document in any.
 * Approved by Fish on 26/12/2026: every tab says the one thing that is missing and has the one button for it. Trang chủ is
 * the desk of the first start at the step that was skipped, Luyện tập the real map on day 1 with a sign, Ghi chú three sketches.
 */
(function (root) {
  "use strict";

  const PAGE = document.documentElement;
  const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SHEETS = [
    ["Lịch học", "Ngày nào học, ô ngày đó cháy.", -1.4, Array.from({ length: 40 }, (_, k) => {
      const lit = [23, 24, 25, 26, 33, 34, 35, 36].includes(k) ? (k > 33 ? "hot" : "warm") : "";
      return `<rect class="${lit}" x="${(k % 10) * 18 + 10}" y="${Math.floor(k / 10) * 22 + 10}" width="13" height="17" rx="4" stroke-width="2.5"/>`;
    }).join("")],
    ["Ghi chú", "Bạn viết, hoặc lưu lại từ câu đang làm.", 1, '<path class="line" d="M14 22h168M14 48h168M14 74h120"/><path d="M22 17q8-12 14 0t14 0 14 0 14 0M22 43q8-12 14 0t14 0 14 0 14 0 14 0 14 0M22 69q8-12 14 0t14 0 14 0"/><path class="warm" d="M150 96l-13 5 3-14 26-31q5-5 10-1t1 10Z"/><path d="M160 63l11 9"/>'],
    ["Câu hay sai", "App hỏi lại đúng những câu này.", -0.8, '<path class="pink" d="M12 14h172v26H12ZM12 52h172v26H12Z"/><path class="red" stroke-width="5.5" d="M24 21l12 12M36 21L24 33M24 59l12 12M36 59L24 71"/><path d="M50 27q8-11 14 0t14 0 14 0 14 0 14 0M50 65q8-11 14 0t14 0 14 0"/><path class="red" d="M150 65h18M150 27h18"/>'],
  ];
  let desk = null;
  let feeding = false; // the desk has taken a document: it tells how that goes, and leaves by itself
  let leaving = false; // the wall of fire is up: the desk stays until it is gone

  /** null = there is something to study, or it is not known; `{}` = no course; a course = it has no document yet. */
  function missing() {
    if (!FocusDeskDesktop.on || !state.bootstrap || !Array.isArray(state.subjects)) return null;
    if (state.subjects.some((s) => s.doc_count > 0 || s.question_count > 0)) return null;
    if (Object.values(activeUploadJobs).some((job) => !["ready", "failed"].includes(job.status))) return null;
    return state.subjects.find((s) => s.id === state.activeSubjectId) || state.subjects[0] || {};
  }

  const label = (what) => (what.id ? "Thêm tài liệu đầu tiên" : "Thêm môn đầu tiên");

  function removeDesk() {
    const open = desk;
    desk = null;
    feeding = leaving = false;
    PAGE.classList.remove("desk-home");
    open?.close();
  }

  function mountDesk(what) {
    if (desk || document.querySelector("body > .desk-host")) return; // the opening or the greeting still covers the app
    const here = FocusDeskOpening.inside(document.getElementById("page-home"), what, {
      feeds() { feeding = true; },
      leaves() {
        leaving = true;
        here.host.classList.add("leaving");
        PAGE.classList.remove("desk-home");
      },
      closed() {
        if (desk !== here) return;
        desk = null;
        feeding = leaving = false;
        PAGE.classList.remove("desk-home");
        update();
      },
    });
    desk = here;
    PAGE.classList.add("desk-home");
  }

  /** What is there to study may have changed, or another tab was opened. */
  function update() {
    const what = missing();
    PAGE.classList.toggle("new-account", what !== null);
    PAGE.classList.toggle("new-notes", what !== null && Boolean(state.game?.days) && !state.game.days.some((d) => d.count));
    if (what) document.querySelectorAll(".first-step").forEach((button) => { button.textContent = label(what); });
    if (desk && !what && !feeding && !leaving) removeDesk(); // a document came in some other way
    if (what && (window._currentTabName || "home") === "home") mountDesk(what);
  }

  /** Every opening of a tab begins its scene again, also a tap on the open one. */
  function opened(tab) {
    if (leaving) return;
    removeDesk();
    update();
    if (tab === "notes" && PAGE.classList.contains("new-notes") && !calm()) {
      document.querySelectorAll("#newNotes .gc-to").forEach((sheet, k) => sheet.animate(
        [{ transform: "translateY(-26px) rotate(5deg)", opacity: 0 }, { transform: "rotate(-2deg)", opacity: 1, offset: 0.6 }, { transform: "none", opacity: 1 }],
        { duration: 300, delay: k * 70, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards" },
      ));
    }
  }

  /** The real map on its first day, for loadPathPage(). False when there is a course to show. */
  function drawMap() {
    if (!missing()) return false;
    renderLearningPath(
      { subject: {}, days: [], sessions: [], chunk_count: 1, answers: 0, correct: 0 },
      { number: 1, kind: "minor", available: false, reason: "NOT_YET", days_left: 14 },
    );
    return true;
  }

  function build() {
    const sheets = SHEETS.map(([name, text, tilt, drawing], k) => `
      <div class="gc-o clip-${k}"><div class="gc-to" style="--g:${tilt}deg"><span class="gc-kep" aria-hidden="true">${NOTE_CLIP_SVG}</span>
        <svg class="sketch" viewBox="0 0 196 104" aria-hidden="true">${drawing}</svg><b>${name}</b><p>${text}</p></div></div>`).join("");
    const notes = Object.assign(document.createElement("section"), { id: "newNotes" });
    notes.innerHTML = `<h1>Học xong bài đầu tiên, dây này sẽ có đồ để treo</h1><div class="gc-day">${sheets}</div><button type="button" class="first-step"></button>`;
    document.getElementById("page-notes").prepend(notes);
    const sign = Object.assign(document.createElement("div"), { id: "newSign" });
    sign.innerHTML = `<h2>Đường ray bắt đầu ở đây</h2><p>Mỗi ngày học là một ga. Qua 14 ga thì gặp boss đầu tiên.</p><div><button type="button" class="first-step"></button></div>`;
    document.getElementById("pathLeftCol").prepend(sign);
    document.querySelectorAll(".first-step").forEach((button) => { button.onclick = () => switchTab("home"); });
    // no station opens yet: the sign shakes instead
    document.getElementById("pathContent").addEventListener("click", (event) => {
      if (!PAGE.classList.contains("new-account") || !event.target.closest("button")) return;
      event.stopPropagation();
      event.preventDefault();
      if (!calm()) sign.animate([0, -9, 7, -4, 0].map((x) => ({ transform: `translateX(${x}px)` })), { duration: 300 });
    }, true);
  }

  if (FocusDeskDesktop.on) build();

  root.FocusDeskNewAccount = { update, opened, drawMap, missing };
})(window);
