/**
 * FocusDeskChatbot - "Lửa đang tập nói" placeholder scene (docs/design/ui7/chat.js).
 */
(function (root) {
  "use strict";

  const POP = "cubic-bezier(0.175, 0.885, 0.32, 1.275)";
  const WORDS = [
    ["Xin ch", "òa", "ào!"],
    ["Cảm ơ", "m", "n!"],
    ["Câu hỏi ha", "i", "y"],
    ["Không b", "ít", "iết"],
    ["Đúng r", "ùi", "ồi"],
  ];
  const ROTS = [-3, 2.5, -1.5, 3, -2, 1.5];
  const SHIFTS = [0, 0.02, -0.02, 0.015, -0.01];
  const STEP_MS = 70;

  let mounted = false;
  let active = false;
  let wordIdx = -1;
  let runSeq = 0;
  let watchersBound = false;
  const timers = new Set();
  const anims = new Set();

  function getPage() {
    return document.getElementById("page-chatbot");
  }

  function isCalm() {
    return Boolean(root.FocusDeskMotion && root.FocusDeskMotion.calm());
  }

  function hasDialogOpen() {
    return Boolean(document.querySelector(".modal-backdrop:not(.hidden), .boss-modal:not(.hidden)"));
  }

  function syncStill() {
    const page = getPage();
    if (!page) return;
    const isOpen = active && page.classList.contains("active");
    page.classList.toggle("cb-still", !isOpen || document.hidden || hasDialogOpen() || isCalm());
  }

  function lettersHtml(text) {
    return [...text]
      .map((ch, idx) => `<i style="--r:${ROTS[idx % ROTS.length]}deg;--y:${SHIFTS[idx % SHIFTS.length]}em">${ch}</i>`)
      .join("");
  }

  function renderWord(wordEl, word) {
    if (!wordEl || !word) return;
    const [head, wrong, right] = word;
    wordEl.innerHTML =
      `<span class="cb-head">${lettersHtml(head)}</span>` +
      `<span class="cb-tail"><span class="cb-smudge"></span>` +
      `<span class="cb-wrong">${lettersHtml(wrong)}</span>` +
      `<span class="cb-right">${lettersHtml(right)}</span></span>`;
  }

  function setFlameFace(potBtn, face) {
    if (potBtn && root.FocusDeskFlame && typeof root.FocusDeskFlame.setFace === "function") {
      root.FocusDeskFlame.setFace(potBtn, face);
    }
  }

  function look(potBtn, x, y) {
    const face = potBtn && potBtn.querySelector(".cb-face");
    if (face) face.style.transform = `translate(${x}px,${y}px)`;
  }

  function clearTimers() {
    timers.forEach((id) => clearTimeout(id));
    timers.clear();
  }

  function cancelAnims(page) {
    anims.forEach((anim) => {
      try {
        anim.cancel();
      } catch (_) {}
    });
    anims.clear();
    if (!page) return;
    [".cb-board", ".cb-paper", ".cb-pot .cb-body"].forEach((sel) => {
      const el = page.querySelector(sel);
      if (el && typeof el.getAnimations === "function") {
        el.getAnimations({ subtree: true }).forEach((anim) => anim.cancel());
      }
    });
  }

  function showFinishedWord() {
    const page = getPage();
    if (!page) return;
    const wordEl = page.querySelector(".cb-word");
    const potBtn = page.querySelector(".cb-pot");
    const idx = wordIdx >= 0 ? wordIdx : 0;
    renderWord(wordEl, WORDS[idx]);
    setFlameFace(potBtn, "happy");
    look(potBtn, 0, 0);
  }

  function stopRun() {
    syncStill(); // first: a still page also moves the face without a transition
    runSeq += 1;
    clearTimers();
    cancelAnims(getPage());
    showFinishedWord();
  }

  function an(el, keyframes, opts) {
    if (!el || typeof el.animate !== "function") return null;
    const anim = el.animate(keyframes, { fill: "both", easing: "linear", ...opts });
    anims.add(anim);
    const drop = () => anims.delete(anim);
    anim.onfinish = drop;
    anim.oncancel = drop;
    return anim;
  }

  function later(seq, ms, fn) {
    const id = setTimeout(() => {
      timers.delete(id);
      if (seq !== runSeq || !active || document.hidden) return;
      fn();
    }, ms);
    timers.add(id);
  }

  function bindWatchers(page) {
    if (watchersBound) return;
    watchersBound = true;

    document.addEventListener("visibilitychange", () => {
      if (document.hidden && active) stopRun();
      syncStill();
    });

    const mql = root.matchMedia ? root.matchMedia("(prefers-reduced-motion: reduce)") : null;
    if (mql) {
      const onMotion = () => {
        if (isCalm() && active) stopRun();
        syncStill();
      };
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", onMotion);
      else if (typeof mql.addListener === "function") mql.addListener(onMotion);
    }

    if (typeof MutationObserver === "function") {
      const obs = new MutationObserver(() => syncStill());
      obs.observe(page, { attributes: true, attributeFilter: ["class"] });
      document.querySelectorAll(".modal-backdrop, .boss-modal").forEach((modal) => {
        obs.observe(modal, { attributes: true, attributeFilter: ["class"] });
      });
    }
  }

  function ensureMounted() {
    const page = getPage();
    if (!page) return null;
    if (mounted && page.querySelector(".cb")) return page;

    const flameFigure =
      root.FocusDeskFlame && typeof root.FocusDeskFlame.figure === "function"
        ? root.FocusDeskFlame.figure()
        : "";

    page.innerHTML =
      `<div class="cb">` +
      `<svg width="0" height="0" style="position:absolute" aria-hidden="true">` +
      `<filter id="cbChalk" x="-4%" y="-8%" width="108%" height="116%">` +
      `<feTurbulence type="fractalNoise" baseFrequency=".75" numOctaves="2" seed="4" result="n"/>` +
      `<feColorMatrix in="n" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 -7 4.500" result="lo"/>` +
      `<feDisplacementMap in="SourceGraphic" in2="n" scale="3.500" result="ram"/>` +
      `<feComposite in="ram" in2="lo" operator="in"/>` +
      `</filter>` +
      `<filter id="cbEdge" x="-4%" y="-8%" width="108%" height="116%">` +
      `<feTurbulence type="fractalNoise" baseFrequency=".6" numOctaves="1" seed="2"/>` +
      `<feDisplacementMap in="SourceGraphic" scale="2"/>` +
      `</filter>` +
      `</svg>` +
      `<div class="cb-board" aria-hidden="true">` +
      `<span class="cb-word"></span>` +
      `<ul class="cb-asks"><li>Chương 2 nói gì?</li><li>Cho ví dụ khác đi</li><li>Sao câu này sai?</li></ul>` +
      `<div class="cb-prop cb-chalk"><svg viewBox="0 0 46 46" stroke="#0b0910" stroke-width="4" stroke-linejoin="round"><path d="M4 36l24-28 12 10-24 26Z" fill="#fffdf4"/><path d="M4 36l12 8-13 1Z" fill="#e5dcc2"/></svg></div>` +
      `<div class="cb-prop cb-eraser"><svg viewBox="0 0 92 52" stroke="#0b0910" stroke-width="5" stroke-linejoin="round"><rect x="4" y="4" width="84" height="24" rx="8" fill="#e08a4c"/><path d="M6 26h80v16q0 6-6 6H12q-6 0-6-6Z" fill="#fff1d6"/></svg></div>` +
      `</div>` +
      `<button type="button" class="cb-pot" aria-label="Lửa viết chữ khác">` +
      `<svg viewBox="0 0 230 260" stroke="#0b0910" stroke-width="6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">` +
      `<g class="cb-body"><ellipse cx="115" cy="160" rx="98" ry="22" fill="#1a1524"/>` +
      flameFigure +
      `<path d="M58 234l-10 20h22l6-16M172 234l10 20h-22l6-16" fill="#2a2438"/>` +
      `<path d="M18 158Q26 232 78 242H152Q204 232 212 158Z" fill="#3f3856"/>` +
      `<path d="M34 176Q42 218 74 229" fill="none" stroke="#6a6188" stroke-width="7"/>` +
      `<rect x="5" y="146" width="220" height="24" rx="12" fill="#e9c46a"/>` +
      `<path d="M22 155h56" stroke="#fff1c4" stroke-width="5"/></g>` +
      `</svg>` +
      `</button>` +
      `<div class="cb-paper"><h1>Lửa đang tập nói</h1><p>Sau này bạn hỏi được về tài liệu của mình ở đây. Giờ thì chưa mở.</p><button type="button">Ghi câu muốn hỏi</button></div>` +
      `</div>`;

    const board = page.querySelector(".cb-board");
    const potBtn = page.querySelector(".cb-pot");
    const askBtn = page.querySelector(".cb-paper button");

    const onTap = () => {
      active = true;
      startWord(false);
    };
    if (potBtn) potBtn.addEventListener("click", onTap);
    if (board) board.addEventListener("click", onTap);
    if (askBtn) {
      askBtn.addEventListener("click", () => {
        const noteModal = document.getElementById("noteModal");
        if (!noteModal || !noteModal.classList.contains("hidden")) return; // a note is being written
        root.openNoteModal();
        if (noteModal.classList.contains("hidden")) return; // no subject yet: it said so
        const titleInput = document.getElementById("noteTitleInput");
        const contentInput = document.getElementById("noteContentInput");
        if (titleInput) titleInput.value = "Câu muốn hỏi";
        syncStill();
        if (contentInput) contentInput.focus({ preventScroll: true });
      });
    }

    mounted = true;
    showFinishedWord();
    bindWatchers(page);
    syncStill();
    return page;
  }

  function startWord(drop) {
    const page = ensureMounted();
    if (!page) return;
    runSeq += 1;
    const seq = runSeq;
    clearTimers();
    cancelAnims(page);

    wordIdx = (wordIdx + 1) % WORDS.length;
    const board = page.querySelector(".cb-board");
    const wordEl = page.querySelector(".cb-word");
    const paper = page.querySelector(".cb-paper");
    const potBtn = page.querySelector(".cb-pot");
    const potBody = page.querySelector(".cb-pot .cb-body");
    const chalk = page.querySelector(".cb-chalk");
    const eraser = page.querySelector(".cb-eraser");
    const asks = page.querySelectorAll(".cb-asks li");

    renderWord(wordEl, WORDS[wordIdx]);
    setFlameFace(potBtn, "happy");
    look(potBtn, 0, 0);
    syncStill();

    if (isCalm() || document.hidden) return;

    const boardRect = board.getBoundingClientRect();
    const tailRect = wordEl.querySelector(".cb-tail").getBoundingClientRect();
    const offsetOf = (el) => {
      const r = el.getBoundingClientRect();
      return [r.left + r.width / 2 - boardRect.left - 14, r.top + r.height * 0.52 - boardRect.top - 14];
    };
    const headChars = [...wordEl.querySelectorAll(".cb-head i")];
    const wrongChars = [...wordEl.querySelectorAll(".cb-wrong i")];
    const rightChars = [...wordEl.querySelectorAll(".cb-right i")];
    const wrongWrap = wordEl.querySelector(".cb-wrong");
    const rightWrap = wordEl.querySelector(".cb-right");
    const smudge = wordEl.querySelector(".cb-smudge");

    const showChars = (list, startMs) => {
      list.forEach((el, k) => an(el, [{ opacity: 0 }, { opacity: 1 }], { duration: 60, delay: startMs + k * STEP_MS }));
    };
    const moveChalk = (list, startMs) => {
      if (!list.length) return;
      const pts = list.map(offsetOf);
      an(
        chalk,
        [
          { transform: `translate(${pts[0][0]}px,${pts[0][1] + 30}px)`, opacity: 0 },
          ...pts.map(([px, py], k) => ({ transform: `translate(${px}px,${py + (k % 2 ? -13 : 11)}px)`, opacity: 1 })),
          { transform: `translate(${pts[pts.length - 1][0] + 34}px,${pts[pts.length - 1][1] + 44}px)`, opacity: 0 },
        ],
        { duration: (list.length + 1) * STEP_MS, delay: startMs - STEP_MS * 0.6 }
      );
    };

    if (drop) {
      an(
        board,
        [
          { transform: "translateY(-120%) rotate(-3deg)" },
          { transform: "translateY(0) rotate(1.6deg)", offset: 0.5 },
          { transform: "rotate(-0.9deg)", offset: 0.74 },
          { transform: "none" },
        ],
        { duration: 620, easing: "ease-out" }
      );
      an(
        paper,
        [
          { opacity: 0, transform: "translateY(-30px) rotate(-9deg)" },
          { opacity: 1, transform: "rotate(4deg)", offset: 0.55 },
          { opacity: 1, transform: "none" },
        ],
        { duration: 460, delay: 260, easing: "ease-out", fill: "backwards" }
      );
      asks.forEach((el, k) => {
        an(el, [{ opacity: 0, transform: "scale(0.6)" }, { opacity: 1, transform: "none" }], {
          duration: 240,
          delay: 560 + k * 90,
          easing: POP,
        });
      });
    }

    const startDelay = drop ? 420 : 60;
    const initialChars = [...headChars, ...wrongChars];
    showChars(initialChars, startDelay);
    an(wrongWrap, [{ opacity: 1 }, { opacity: 1 }], { duration: 1 });
    an(rightWrap, [{ opacity: 0 }, { opacity: 0 }], { duration: 1 });
    moveChalk(initialChars, startDelay);
    setFlameFace(potBtn, "write");
    look(potBtn, 2, -3);

    later(seq, startDelay + initialChars.length * STEP_MS + 260, () => {
      setFlameFace(potBtn, "oops");
      an(
        potBody,
        [{ transform: "none" }, { transform: "scale(1.06, 0.93)" }, { transform: "scale(0.97, 1.05)" }, { transform: "none" }],
        { duration: 320, fill: "none" }
      );

      later(seq, 420, () => {
        const x = tailRect.left - boardRect.left - 16;
        const y = tailRect.top - boardRect.top + tailRect.height * 0.34;
        const q = Math.max(24, tailRect.width - 60);
        an(
          eraser,
          [
            { transform: `translate(${x + 120}px,${y + 130}px) rotate(12deg)`, opacity: 0 },
            { transform: `translate(${x}px,${y}px)`, opacity: 1, offset: 0.3 },
            { transform: `translate(${x + q}px,${y + 8}px) rotate(-6deg)`, opacity: 1, offset: 0.5 },
            { transform: `translate(${x}px,${y + 14}px) rotate(5deg)`, opacity: 1, offset: 0.7 },
            { transform: `translate(${x + q}px,${y + 130}px)`, opacity: 0 },
          ],
          { duration: 620, easing: "ease-in-out" }
        );
        an(wrongWrap, [{ opacity: 1 }, { opacity: 0 }], { duration: 240, delay: 240 });
        an(smudge, [{ opacity: 0 }, { opacity: 0.1, offset: 0.5 }, { opacity: 0.05 }], { duration: 700, delay: 260 });

        later(seq, 600, () => {
          an(rightWrap, [{ opacity: 1 }, { opacity: 1 }], { duration: 1 });
          setFlameFace(potBtn, "write");
          showChars(rightChars, 0);
          moveChalk(rightChars, 40);

          later(seq, rightChars.length * STEP_MS + 240, () => {
            setFlameFace(potBtn, "happy");
            look(potBtn, 0, 0);
            an(
              potBody,
              [
                { transform: "none" },
                { transform: "scale(1.08, 0.9)" },
                { transform: "translateY(-13px) scale(0.95, 1.07)" },
                { transform: "scale(1.04, 0.95)" },
                { transform: "none" },
              ],
              { duration: 520, fill: "none" }
            );
          });
        });
      });
    });
  }

  function opened() {
    active = true;
    startWord(true);
  }

  function left() {
    if (!active) return;
    active = false;
    stopRun();
  }

  ensureMounted();
  root.FocusDeskChatbot = { opened, left };
})(window);
