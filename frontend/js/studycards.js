/**
 * FocusDeskStudyCards - Starting fan deck picker and shuffle for flashcard sessions.
 * Renders up to 5 plain orange card backs in a spring-animated fan,
 * supports tap, hover/focus lift, keyboard navigation (ArrowLeft/ArrowRight + Enter/Space),
 * and 6 random shuffle animations without repeating the previous style.
 */
(function (root) {
  "use strict";

  const rnd = (n) => (Math.random() - 0.5) * 2 * n;
  const pileFor = (mid) => (k) => ({ x: 0, y: -k * 4, r: (k - mid) * 1.5 });

  const MIX = [
    [
      "Trộn hai nửa",
      (u, _n, mid) => {
        const pile = pileFor(mid);
        return [
          pile,
          (k) => ({ x: (k % 2 ? 1 : -1) * u * 0.34, y: -k * 4, r: (k % 2 ? 1 : -1) * 9 }),
          pile,
          (k) => ({ x: (k % 2 ? -1 : 1) * u * 0.34, y: -k * 4, r: (k % 2 ? -1 : 1) * 9 }),
          pile,
        ];
      },
    ],
    [
      "Vòng tròn",
      (u, n, mid) => [
        ...[0, 1, 2, 3, 4].map((s) => (k) => {
          const a = ((k + s) / Math.max(1, n)) * 2 * Math.PI;
          return { x: Math.cos(a) * u * 0.42, y: Math.sin(a) * u * 0.2, r: (k + s) * 72 };
        }),
        pileFor(mid),
      ],
    ],
    [
      "Tung bài",
      (u, _n, mid) => [
        () => ({ x: rnd(u * 0.8), y: rnd(u * 0.22), r: rnd(70) }),
        () => ({ x: rnd(u * 0.8), y: rnd(u * 0.22), r: rnd(70) }),
        pileFor(mid),
      ],
    ],
    [
      "Rút và cắm lại",
      (u, n, mid) => {
        const pile = pileFor(mid);
        const picks = [4, 1, 3].map((c) => c % Math.max(1, n));
        return [
          pile,
          ...picks.flatMap((c, step) => [
            (k) => (k === c ? { x: (step % 2 ? -1 : 1) * u * 0.75, y: -60, r: (step % 2 ? -1 : 1) * 18 } : pile(k)),
            pile,
          ]),
        ];
      },
    ],
    [
      "Lượn sóng",
      (u, _n, mid) => [
        ...[1, -1, 1, -1].map((d) => (k) => ({
          x: (k - mid) * u * 0.3,
          y: (k % 2 ? d : -d) * u * 0.17,
          r: (k % 2 ? d : -d) * 10,
        })),
        pileFor(mid),
      ],
    ],
    [
      "Xoáy lốc",
      (_u, _n, mid) => [
        pileFor(mid),
        (k) => ({ x: 0, y: 0, r: 180 + k * 24 }),
        (k) => ({ x: 0, y: 0, r: 360 + k * 24 }),
        (k) => ({ x: 0, y: 0, r: 540 + k * 12 }),
        () => ({ x: 0, y: 0, r: 720 }),
      ],
    ],
  ];

  const { calm, spring } = root.FocusDeskMotion;
  let lastMix = -1;
  let activeCleanup = null;

  function detach() {
    if (typeof activeCleanup === "function") {
      activeCleanup();
      activeCleanup = null;
    }
  }

  function renderFan(options) {
    detach();
    if (!options || !options.container || !Array.isArray(options.cards)) return;

    const container = options.container;
    const msgEl = options.msgEl || null;
    const fanCards = options.cards.slice(0, 5);
    const onPick = typeof options.onPick === "function" ? options.onPick : function () {};
    const onShuffle = typeof options.onShuffle === "function" ? options.onShuffle : function () {};

    if (!fanCards.length) return;

    const reduced = calm();
    let picking = false;
    let shuffling = false;
    const timers = [];

    function stopTimers() {
      while (timers.length) clearTimeout(timers.pop());
    }

    if (msgEl) {
      msgEl.textContent = "Chọn một lá bất kỳ để bắt đầu";
    }

    container.textContent = "";

    const stage = document.createElement("div");
    stage.className = "fc-fan-stage";

    const deck = document.createElement("div");
    deck.className = "fc-fan-deck";
    deck.setAttribute("role", "group");
    deck.setAttribute("aria-label", "Chọn thẻ bắt đầu");

    const buttons = fanCards.map((_, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "fc-fan-card";
      btn.dataset.fanIndex = String(idx);
      btn.setAttribute("aria-label", `Thẻ ${idx + 1}`);
      deck.appendChild(btn);
      return btn;
    });

    const actions = document.createElement("div");
    actions.className = "fc-fan-actions";
    const shufBtn = document.createElement("button");
    shufBtn.type = "button";
    shufBtn.className = "fc-shuffle-btn";
    shufBtn.id = "fcShuffleBtn";
    shufBtn.textContent = "Xáo bài";
    actions.appendChild(shufBtn);

    stage.appendChild(deck);
    stage.appendChild(actions);
    container.appendChild(stage);

    const deckH = parseFloat(getComputedStyle(deck).height) || 360;
    const cardW = buttons[0].offsetWidth || deckH * 0.72;
    const deckW = deck.clientWidth || cardW;
    const n = fanCards.length;
    const mid = (n - 1) / 2;
    const gap = Math.min(cardW * 0.36, Math.max(0, (deckW - cardW * 0.68) / Math.max(1, n - 1)));

    const targets = fanCards.map((_, k) => ({
      x: (k - mid) * gap,
      y: reduced ? 0 : Math.abs(k - mid) * 20 - 24,
      r: reduced ? 0 : (k - mid) * 8,
    }));

    let hoveredIdx = -1;
    let focusedIdx = -1;

    function syncRest(k) {
      if (picking || shuffling || reduced) return;
      const t = targets[k];
      const lifted = hoveredIdx === k || focusedIdx === k;
      spring(buttons[k], buttons[k]._pos, lifted ? { ...t, y: t.y - 34 } : t);
    }

    buttons.forEach((btn, k) => {
      if (reduced) {
        btn._pos = { ...targets[k] };
        btn.style.transform = `translate(${targets[k].x}px,${targets[k].y}px) rotate(0deg)`;
      } else {
        btn._pos = { x: 0, y: 80, r: 0 };
        btn.style.transform = "translate(0px,80px) rotate(0deg)";
        timers.push(setTimeout(() => spring(btn, btn._pos, targets[k]), k * 70));
      }

      btn.addEventListener("pointerenter", () => {
        hoveredIdx = k;
        syncRest(k);
      });
      btn.addEventListener("pointerleave", () => {
        if (hoveredIdx === k) hoveredIdx = -1;
        syncRest(k);
      });
      btn.addEventListener("focus", () => {
        focusedIdx = k;
        syncRest(k);
      });
      btn.addEventListener("blur", () => {
        if (focusedIdx === k) focusedIdx = -1;
        syncRest(k);
      });
      btn.addEventListener("click", () => handlePick(k));
    });

    function handlePick(pickedIdx) {
      if (picking || pickedIdx < 0 || pickedIdx >= buttons.length) return;
      picking = true;
      stopTimers(); // The fan may still be opening or shuffling: that must not replace the movement of the picked card.
      const pick = () => onPick(pickedIdx, shuffling); // Tapped in the middle of a shuffle: the new order counts.
      shufBtn.disabled = true;
      shufBtn.hidden = true;

      if (reduced) {
        pick();
        return;
      }

      buttons.forEach((b, i) => {
        b.disabled = true;
        b.style.zIndex = "";
        if (i === pickedIdx) {
          b.classList.add("is-picked");
        } else {
          b.classList.add("is-dismissed");
          spring(b, b._pos, { x: 0, y: 520, r: 0 });
        }
      });

      spring(buttons[pickedIdx], buttons[pickedIdx]._pos, { x: 0, y: 0, r: 0 }, {
        pull: 0.14, damp: 0.75, onRest: pick,
      });
    }

    function handleShuffle() {
      if (picking || shuffling) return;
      shuffling = true;
      stopTimers();
      shufBtn.disabled = true;

      if (reduced) {
        shuffling = false;
        onShuffle();
        return;
      }

      let m = Math.floor(Math.random() * (MIX.length - (lastMix < 0 ? 0 : 1)));
      if (lastMix >= 0 && m >= lastMix) m += 1;
      lastMix = m;

      const [name, make] = MIX[m];
      deck.dataset.mixStyle = name;
      if (msgEl) msgEl.textContent = `${name}...`;

      const steps = make(cardW, n, mid);
      const T = 230;
      steps.forEach((f, stepIdx) => {
        timers.push(
          setTimeout(() => {
            buttons.forEach((c, k) => {
              spring(c, c._pos, f(k), { pull: 0.2, damp: 0.7 });
              if (stepIdx % 2 === 0) c.style.zIndex = String((k + stepIdx) % buttons.length);
            });
          }, stepIdx * T)
        );
      });

      timers.push(
        setTimeout(() => {
          shuffling = false;
          onShuffle();
        }, steps.length * T + 150)
      );
    }

    shufBtn.addEventListener("click", handleShuffle);

    function onKeyDown(e) {
      if (picking || shuffling) return;
      const currentIdx = buttons.indexOf(document.activeElement);
      if (e.key === "ArrowRight") {
        e.preventDefault();
        const nextIdx = currentIdx >= 0 ? (currentIdx + 1) % buttons.length : 0;
        buttons[nextIdx].focus();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        const prevIdx = currentIdx >= 0 ? (currentIdx - 1 + buttons.length) % buttons.length : buttons.length - 1;
        buttons[prevIdx].focus();
      } else if (e.key === "Home") {
        e.preventDefault();
        buttons[0].focus();
      } else if (e.key === "End") {
        e.preventDefault();
        buttons[buttons.length - 1].focus();
      }
    }

    deck.addEventListener("keydown", onKeyDown);

    activeCleanup = function cleanup() {
      stopTimers();
      buttons.forEach((b) => cancelAnimationFrame(b._raf));
      deck.removeEventListener("keydown", onKeyDown);
      shufBtn.removeEventListener("click", handleShuffle);
    };
  }

  root.FocusDeskStudyCards = { renderFan, detach };
})(typeof globalThis !== "undefined" ? globalThis : window);
