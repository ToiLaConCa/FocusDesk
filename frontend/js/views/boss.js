/**
 * FocusDeskBossUI - Boss battle dialog, pre-battle card selection, turn flow,
 * debuff timer, finisher cut-scene, offline resume, and second-device guard.
 * Rules come only from GET /api/boss `rules` and FocusDeskBoss.replay/nextQuestion.
 */
(function (root) {
  "use strict";

  const TAUNTS_IDLE = ["Nghĩ lâu thế?", "Cát chảy hết bây giờ…", "Ngươi học rồi mà?"];
  const TAUNTS_MISS = ["Quên rồi chứ gì?", "Ta đã nuốt mất câu đó."];

  let _ctx = null;
  let _openSeq = 0;
  let _previousFocus = null;
  let _lastSave = null;

  function Scene() {
    return root.FocusDeskBossScene;
  }

  function modalEl() {
    return document.getElementById("bossModal");
  }

  function isOpen() {
    const m = modalEl();
    return Boolean(m && !m.classList.contains("hidden"));
  }

  function clearTimers(ctx) {
    if (!ctx) return;
    clearTimeout(ctx.fidgetTimer);
    clearTimeout(ctx.tauntTimer);
    clearTimeout(ctx.turnTimer);
    clearTimeout(ctx.hitTimer);
    clearTimeout(ctx.revealTimer);
    clearTimeout(ctx.sayTimer);
    clearTimeout(ctx.sayHideTimer);
    clearTimeout(ctx.poseTimer);
    clearTimeout(ctx.stampTimer);
    if (ctx.countdown && ctx.countdown.rafId) {
      cancelAnimationFrame(ctx.countdown.rafId);
      ctx.countdown.rafId = null;
    }
    if (typeof ctx.cancelFinisher === "function") {
      ctx.cancelFinisher();
      ctx.cancelFinisher = null;
    }
    ctx.fidgetTimer = null;
    ctx.tauntTimer = null;
    ctx.turnTimer = null;
    ctx.hitTimer = null;
    ctx.revealTimer = null;
    ctx.sayTimer = null;
    ctx.sayHideTimer = null;
    ctx.poseTimer = null;
    ctx.stampTimer = null;
  }

  function playSound(ctx, name) {
    if (!ctx || _ctx !== ctx || !isOpen()) return;
    if (typeof AM !== "undefined" && AM && typeof AM.phat === "function") {
      AM.phat(name);
    }
  }

  function updateMotionPauseState() {
    const modal = modalEl();
    if (!modal) return;
    const reduced = Scene() ? Scene().isReducedMotion() : false;
    const shouldPause = document.hidden || !isOpen() || reduced;
    modal.classList.toggle("boss-motion-paused", shouldPause);
  }

  function pauseCountdown(ctx) {
    if (!ctx || !ctx.countdown || ctx.countdown.paused) return;
    const now = performance.now();
    ctx.countdown.remainingMs = Math.max(0, ctx.countdown.remainingMs - (now - ctx.countdown.lastTs));
    ctx.countdown.paused = true;
    if (ctx.countdown.rafId) {
      cancelAnimationFrame(ctx.countdown.rafId);
      ctx.countdown.rafId = null;
    }
  }

  function resumeCountdown(ctx) {
    if (!ctx || !ctx.countdown || !ctx.countdown.paused || document.hidden || ctx.locked || ctx.finishing || ctx.ended) return;
    ctx.countdown.paused = false;
    ctx.countdown.lastTs = performance.now();
    tickCountdown(ctx);
  }

  function tickCountdown(ctx) {
    if (_ctx !== ctx || !ctx.countdown || ctx.countdown.paused || ctx.locked || !isOpen()) return;
    const now = performance.now();
    ctx.countdown.remainingMs = Math.max(0, ctx.countdown.remainingMs - (now - ctx.countdown.lastTs));
    ctx.countdown.lastTs = now;

    const bar = document.getElementById("bossTimeBar");
    const spark = document.getElementById("bossFuseSpark");
    if (bar && ctx.countdown.totalMs > 0) {
      const ratio = Math.max(0, Math.min(1, ctx.countdown.remainingMs / ctx.countdown.totalMs));
      bar.style.transform = `scaleX(${ratio.toFixed(4)})`;
      if (spark) {
        spark.style.transform = `translateX(${((ratio - 1) * 100).toFixed(2)}%)`;
      }
    }
    if (!ctx.countdown.warned && ctx.countdown.remainingMs <= 8000) {
      ctx.countdown.warned = true;
      if (!ctx.replay.down) Scene().setPose(ctx.battle.kind, "windup");
    }
    if (ctx.countdown.remainingMs > 0 && ctx.countdown.remainingMs <= 5000) {
      const sec = Math.ceil(ctx.countdown.remainingMs / 1000);
      if (sec < ctx.countdown.lastBeepSec) {
        ctx.countdown.lastBeepSec = sec;
        playSound(ctx, "dem");
      }
    }
    if (ctx.countdown.remainingMs <= 0) {
      submitCardAnswer(null, true);
      return;
    }
    ctx.countdown.rafId = requestAnimationFrame(() => tickCountdown(ctx));
  }

  function onVisibilityChange() {
    updateMotionPauseState();
    if (!_ctx) return;
    if (document.hidden) {
      pauseCountdown(_ctx);
    } else {
      resumeCountdown(_ctx);
    }
  }

  function focusablesInModal() {
    const m = modalEl();
    if (!m) return [];
    return Array.from(
      m.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])')
    ).filter((el) => el.offsetParent !== null || el.getClientRects().length > 0);
  }

  function onKeyDown(e) {
    if (!isOpen()) return;
    if (e.key === "Escape") {
      if (_ctx && _ctx.finishing && typeof _ctx.skipFinisher === "function") {
        e.preventDefault();
        _ctx.skipFinisher();
      } else if (_ctx && _ctx.winAnimating) {
        // Winning scene handles Escape to jump straight to the score card.
        return;
      } else if (!_ctx || _ctx.ended) {
        e.preventDefault();
        leaveBattle();
      }
      return;
    }
    if (e.key === "Tab") {
      const list = focusablesInModal();
      if (list.length === 0) {
        e.preventDefault();
        return;
      }
      const first = list[0];
      const last = list[list.length - 1];
      if (e.shiftKey && (document.activeElement === first || !modalEl().contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (document.activeElement === last || !modalEl().contains(document.activeElement))) {
        e.preventDefault();
        first.focus();
      }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat) return; // a shortcut, or a key still held from the last question
    if (_ctx && _ctx.session && !_ctx.locked && !_ctx.ended && !_ctx.finishing) {
      const idx = "abcdef".indexOf(String(e.key || "").toLowerCase());
      if (idx >= 0) {
        const btns = document.querySelectorAll("#bossHand .boss-card");
        const target = btns[idx];
        if (target && !target.disabled && !target.classList.contains("is-gone")) {
          e.preventDefault();
          const optIdx = Number(target.dataset.idx);
          if (Number.isFinite(optIdx)) submitCardAnswer(optIdx, false);
        }
      }
    }
  }

  // Adding one that is there already changes nothing.
  function listenGlobally(on) {
    const change = on ? "addEventListener" : "removeEventListener";
    document[change]("visibilitychange", onVisibilityChange);
    document[change]("keydown", onKeyDown);
    root[change]("resize", handleResize);
  }

  function closeDialogOnly() {
    const m = modalEl();
    listenGlobally(false);
    if (root.FocusDeskBossWin) {
      root.FocusDeskBossWin.stop();
    }
    if (_ctx) {
      clearTimers(_ctx);
      _ctx = null;
    }
    if (m) {
      m.classList.add("hidden");
      m.classList.remove("boss-motion-paused");
      m.innerHTML = "";
    }
    for (const el of [document.documentElement, document.body]) el.classList.remove("boss-open");
    updatePathMotionState();
    if (_previousFocus && typeof _previousFocus.focus === "function" && _previousFocus.isConnected) {
      _previousFocus.focus();
    }
    _previousFocus = null;
  }

  function leaveAccount() {
    _openSeq += 1;
    closeDialogOnly();
  }

  async function leaveBattle(targetTab = null) {
    const snap = FocusDeskSession.snapshot();
    const closingSession = _ctx ? _ctx.session : null;
    _openSeq += 1;
    closeDialogOnly();

    if (closingSession && root.StudySession) {
      _lastSave = StudySession.waitPendingSaves(closingSession);
      await _lastSave;
      if (!FocusDeskSession.isCurrent(snap)) return;
    }
    if (typeof root.flushPendingSyncBeforeRefresh === "function") {
      await root.flushPendingSyncBeforeRefresh();
      if (!FocusDeskSession.isCurrent(snap)) return;
    }
    if (typeof root.refreshAll === "function") {
      await root.refreshAll().catch(() => {});
      if (!FocusDeskSession.isCurrent(snap)) return;
    }
    if (targetTab === "profile" && typeof root.switchTab === "function") {
      await FocusDeskSession.continueIfCurrent(snap, () => root.switchTab("profile"));
      return;
    }
    const activePage = document.querySelector(".page.active");
    if (activePage && activePage.id === "page-path" && typeof root.loadPathPage === "function") {
      await FocusDeskSession.continueIfCurrent(snap, () => root.loadPathPage({ preserveHint: true }));
    } else if (activePage && activePage.id === "page-profile" && typeof root.loadProfile === "function") {
      await FocusDeskSession.continueIfCurrent(snap, () => root.loadProfile());
    }
  }

  function showModalShell(html) {
    const m = modalEl();
    if (!m) return;
    listenGlobally(true);
    if (!isOpen()) {
      _previousFocus = document.activeElement;
    }
    m.innerHTML = html;
    m.classList.remove("hidden");
    for (const el of [document.documentElement, document.body]) el.classList.add("boss-open");
    updatePathMotionState();
    updateMotionPauseState();
    const focusTarget = m.querySelector("button:not([disabled])") || m;
    if (focusTarget && typeof focusTarget.focus === "function") {
      focusTarget.focus();
    }
  }

  function renderDialogNotice(title, message, isError = false) {
    const safeTitle = escapeHtml(title);
    const safeMsg = escapeHtml(message);
    showModalShell(`
      <div class="boss-dialog-backdrop">
        <div class="boss-dialog-card">
          <div class="boss-dialog-head">
            <h2 id="bossDialogTitle">${safeTitle}</h2>
            <button type="button" class="boss-leave-btn" id="bossLeaveBtn">Về đường ray</button>
          </div>
          <p class="boss-dialog-msg${isError ? " is-error" : ""}" role="${isError ? "alert" : "status"}">${safeMsg}</p>
          <div class="boss-dialog-actions">
            <button type="button" class="btn btn-primary" id="bossCloseNoticeBtn">Về đường ray</button>
          </div>
        </div>
      </div>
    `);
    document.getElementById("bossLeaveBtn")?.addEventListener("click", () => leaveBattle());
    document.getElementById("bossCloseNoticeBtn")?.addEventListener("click", () => leaveBattle());
  }

  function describeUnavailableReason(bossData) {
    const kindLabel = bossData.kind === "main" ? "boss chính" : "boss phụ";
    if (bossData.reason === "NOT_YET") {
      const days = Number(bossData.days_left || 0);
      return `Còn ${days} ngày học tới ${kindLabel}.`;
    }
    if (bossData.reason === "REMATCH_LATER") {
      return `Cần thêm 1 ngày học sau trận thua để đấu lại ${kindLabel}.`;
    }
    if (bossData.reason === "NOT_ENOUGH_QUESTIONS") {
      const minQ = Number(bossData.rules && bossData.rules.min_questions) || 8;
      return `Chưa đủ ${minQ} câu hỏi đã làm để mở ${kindLabel}.`;
    }
    return "Trận boss chưa sẵn sàng.";
  }

  function renderSetupScreen(subjectId, bossData) {
    const kind = bossData.kind === "main" ? "main" : "minor";
    const bossName = Scene().bossNameOf(kind);
    const kindCfg = (bossData.rules && bossData.rules[kind]) || {};
    const qCount = Number(kindCfg.questions || (kind === "main" ? 20 : 12));
    const hearts = Number(kindCfg.hearts || (kind === "main" ? 8 : 5));
    const hp = Number(kindCfg.hp || (kind === "main" ? 140 : 80));
    const maxPick = Math.min(Number(kindCfg.cards || 0), Number((bossData.cards && bossData.cards.stock) || 0));
    const stock = Number((bossData.cards && bossData.cards.stock) || 0);
    const dueRight = Number((bossData.cards && bossData.cards.due_right) || 0);
    const nextIn = Number((bossData.cards && bossData.cards.next_in) || 0);

    const pickedCounts = { shield: 0, hint: 0, double: 0, swap: 0 };
    const totalPicked = () => Object.values(pickedCounts).reduce((a, b) => a + b, 0);

    const portrait =
      kind === "main"
        ? `<div class="boss-setup-portrait boss-setup-portrait-main">${Scene().MAJOR_BOSS_SVG}</div>`
        : `<div class="boss-setup-portrait"><img src="${Scene().ART.idle}" alt="${escapeHtml(bossName)}" /></div>`;

    const cardsHtml = Scene().TOOL_CARDS.map(
      (def) => `
        <div class="boss-pick-card" data-card="${def.id}" style="--boss-tool-a:${def.a};--boss-tool-b:${def.b}">
          <button type="button" class="boss-pick-main" data-pick-add="${def.id}" ${maxPick <= 0 ? "disabled" : ""} aria-label="Chọn thẻ ${def.name}">
            <span class="boss-pick-icon">${Scene().buildToolIconSvg(def)}</span>
            <span class="boss-pick-meta">
              <strong>${escapeHtml(def.name)}</strong>
              <small>${escapeHtml(def.tip)}</small>
            </span>
            <span class="boss-pick-count" id="bossPickCount-${def.id}">0</span>
          </button>
          ${
            maxPick > 1
              ? `<button type="button" class="boss-pick-sub" data-pick-sub="${def.id}" disabled aria-label="Bớt thẻ ${def.name}">−</button>`
              : ""
          }
        </div>
      `
    ).join("");

    showModalShell(`
      <div class="boss-dialog-backdrop">
        <div class="boss-setup-card">
          <div class="boss-dialog-head">
            <div>
              <span class="boss-setup-badge">${kind === "main" ? "BOSS CHÍNH" : "BOSS PHỤ"} · CHƯƠNG ${Number(bossData.number || 1)}</span>
              <h2 id="bossDialogTitle">${escapeHtml(bossName)}</h2>
            </div>
          </div>
          <div class="boss-setup-hero">
            ${portrait}
            <div class="boss-setup-stats">
              <div class="boss-stat-chip"><span>Số câu</span><strong>${qCount}</strong></div>
              <div class="boss-stat-chip"><span>Máu boss</span><strong>${hp}</strong></div>
              <div class="boss-stat-chip"><span>Tim</span><strong>${hearts}</strong></div>
              <div class="boss-stat-chip"><span>Kho thẻ</span><strong>${stock}</strong></div>
            </div>
          </div>
          <p class="boss-setup-stock-note">
            ${
              maxPick > 0
                ? `Chọn tối đa <strong>${maxPick}</strong> thẻ mang vào trận (<span id="bossPickSummary">0/${maxPick}</span>). Đã trả lời đúng hạn: ${dueRight} (còn ${nextIn} lượt tới thẻ mới).`
                : `Kho hiện có ${stock} thẻ (còn ${nextIn} lượt đúng hạn để nhận thẻ mới). Bạn vẫn có thể vào trận ngay.`
            }
          </p>
          <div class="boss-pick-grid" id="bossPickGrid">${cardsHtml}</div>
          <div class="boss-dialog-msg is-error hidden" id="bossSetupError" role="alert"></div>
          <div class="boss-dialog-actions">
            <button type="button" class="btn btn-ghost" id="bossSetupCancelBtn">Về đường ray</button>
            <button type="button" class="btn btn-primary" id="bossEnterBtn">Vào trận</button>
          </div>
        </div>
      </div>
    `);

    const syncPickUI = () => {
      const sum = totalPicked();
      const summaryEl = document.getElementById("bossPickSummary");
      if (summaryEl) summaryEl.textContent = `${sum}/${maxPick}`;
      Scene().TOOL_CARDS.forEach((def) => {
        const cnt = pickedCounts[def.id];
        const cardEl = document.querySelector(`.boss-pick-card[data-card="${def.id}"]`);
        const countEl = document.getElementById(`bossPickCount-${def.id}`);
        const subBtn = document.querySelector(`[data-pick-sub="${def.id}"]`);
        if (countEl) countEl.textContent = String(cnt);
        if (cardEl) cardEl.classList.toggle("is-selected", cnt > 0);
        if (subBtn) subBtn.disabled = cnt <= 0;
      });
    };

    document.querySelectorAll("[data-pick-add]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (maxPick <= 0) return;
        const id = btn.dataset.pickAdd;
        if (maxPick === 1) {
          const was = pickedCounts[id];
          for (const k of Object.keys(pickedCounts)) pickedCounts[k] = 0;
          pickedCounts[id] = was ? 0 : 1;
        } else if (totalPicked() < maxPick) {
          pickedCounts[id] += 1;
        } else if (pickedCounts[id] > 0) {
          pickedCounts[id] -= 1;
        }
        syncPickUI();
      });
    });

    document.querySelectorAll("[data-pick-sub]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.dataset.pickSub;
        if (pickedCounts[id] > 0) pickedCounts[id] -= 1;
        syncPickUI();
      });
    });

    document.getElementById("bossSetupCancelBtn")?.addEventListener("click", () => leaveBattle());

    const enterBtn = document.getElementById("bossEnterBtn");
    enterBtn?.addEventListener("click", async () => {
      const seq = _openSeq;
      const snap = FocusDeskSession.snapshot(() => _openSeq === seq);
      const errBox = document.getElementById("bossSetupError");
      if (errBox) {
        errBox.textContent = "";
        errBox.classList.add("hidden");
      }
      enterBtn.disabled = true;

      const selectedList = [];
      for (const def of Scene().TOOL_CARDS) {
        for (let c = 0; c < pickedCounts[def.id]; c++) selectedList.push(def.id);
      }

      try {
        const battle = await api(
          "/api/boss/battles",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ subject_id: subjectId, cards: selectedList }),
          },
          snap
        );
        if (!FocusDeskSession.isCurrent(snap)) return;
        const nextBossData = { ...bossData, battle };
        if (root.FocusDeckDB) {
          FocusDeckDB.setMeta(`boss_${subjectId}`, nextBossData, snap.owner).catch(() => {});
        }
        const answers = await StudySession.readBattleAnswers(root.FocusDeckDB, battle);
        FocusDeskSession.commitIfCurrent(snap, () => {
          startBattleScreen(subjectId, bossData.rules, battle, answers);
        });
      } catch (err) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          enterBtn.disabled = false;
          const msg = (err && err.message) || "Không thể bắt đầu trận boss. Cần kết nối máy chủ.";
          if (errBox) {
            errBox.textContent = msg;
            errBox.classList.remove("hidden");
          }
        });
      }
    });
  }

  function computeRemainingQuestionsAndSpares(battle, answers) {
    const allQuestions = Array.isArray(battle.questions) ? battle.questions : [];
    const allSpares = Array.isArray(battle.spares) ? battle.spares : [];
    const gone = new Set(answers.flatMap((ans) => [ans.question_id, ans.swapped])); // answered or swapped away
    const usedCounts = { shield: 0, hint: 0, double: 0, swap: 0 };
    for (const c of answers.flatMap((ans) => ans.cards || [])) {
      if (Object.prototype.hasOwnProperty.call(usedCounts, c)) usedCounts[c] += 1;
    }
    const remainingQuestions = allQuestions.filter((q) => !gone.has(q.id));
    const remainingSpares = allSpares.filter((q) => !gone.has(q.id));
    const cardCounts = { shield: 0, hint: 0, double: 0, swap: 0 };
    for (const c of battle.cards || []) {
      if (Object.prototype.hasOwnProperty.call(cardCounts, c)) cardCounts[c] += 1;
    }
    for (const k of Object.keys(usedCounts)) {
      cardCounts[k] = Math.max(0, cardCounts[k] - usedCounts[k]);
    }
    return { remainingQuestions, remainingSpares, cardCounts };
  }

  function buildDebuffsList(ctx, question) {
    const out = [];
    if (ctx.replay.wrong_before) {
      const hasExtra = Array.isArray(question && question.extra_options) && question.extra_options.length > 0;
      if (hasExtra) {
        out.push({
          id: "conf",
          color: "var(--boss-debuff-conf)",
          name: "Rối trí",
          desc: "Câu này có thêm 1 lá đáp án. Trả lời đúng để gỡ.",
          badge: "1",
          svg: '<path d="M24 24c0-4 8-4 8 2c0 9-16 9-16-2c0-14 24-14 24 3c0 20-34 20-34-4"/>',
        });
      }
      const wrongSec = Number(ctx.rules[ctx.battle.kind].wrong_seconds || 0);
      if (wrongSec > 0) {
        out.push({
          id: "time",
          color: "var(--boss-debuff-time)",
          name: "Ép giờ",
          desc: `Chỉ còn ${wrongSec} giây cho mỗi câu. Trả lời đúng để gỡ.`,
          badge: String(wrongSec),
          svg: '<path d="M13 7h22M13 41h22M16 7c0 12 16 11 16 17s-16 5-16 17M32 7c0 12-16 11-16 17s16 5 16 17"/>',
        });
      }
      out.push({
        id: "hard",
        color: "var(--boss-debuff-hard)",
        name: "Câu khó",
        desc: "Câu kế được chọn trong nhóm khó hơn.",
        badge: "!",
        svg: '<path d="M24 8c9 0 15 6 15 14c0 5-3 8-6 10v7H15v-7c-3-2-6-5-6-10c0-8 6-14 15-14ZM18 22h.1M30 22h.1"/>',
      });
    }
    return out;
  }

  function renderDebuffs(ctx, question, animateNew = false) {
    const box = document.getElementById("bossDebuffs");
    if (!box) return null;
    const list = buildDebuffsList(ctx, question);
    box.innerHTML = list
      .map(
        (d) => `
          <div class="boss-debuff" tabindex="0" role="img" aria-label="${escapeHtml(`${d.name}: ${d.desc}`)}" data-id="${d.id}" style="--boss-debuff-c:${d.color}">
            <svg viewBox="0 0 48 48" aria-hidden="true">${d.svg}</svg>
            <b>${escapeHtml(d.badge)}</b>
            <em><strong>${escapeHtml(d.name)}</strong>${escapeHtml(d.desc)}</em>
          </div>
        `
      )
      .join("");

    let newest = null;
    if (animateNew && !Scene().isReducedMotion()) {
      for (const d of list) {
        if (ctx.prevDebuffs[d.id] !== d.badge) {
          if (!newest) {
            const sub =
              d.id === "conf"
                ? "thêm 1 lá đáp án"
                : d.id === "time"
                  ? `${d.badge} giây mỗi câu`
                  : "boss chọn câu gắt hơn";
            newest = [`${d.name}!`, d.color, sub];
          }
          const el = box.querySelector(`[data-id="${d.id}"]`);
          if (el && typeof el.animate === "function") {
            el.animate(
              [{ transform: "scale(2.6) rotate(30deg)", opacity: 0 }, { transform: "none", opacity: 1 }],
              { duration: 380, easing: Scene().EASE_SPRING }
            );
          }
        }
      }
    }
    ctx.prevDebuffs = Object.fromEntries(list.map((d) => [d.id, d.badge]));
    return newest;
  }

  function updatePlateAndHearts(ctx, question, animateDebuffs = false) {
    const r = ctx.replay;
    const maxHp = Math.max(1, Number(ctx.battle.hp || 1));
    const ratio = Math.max(0, Math.min(1, r.hp / maxHp));
    const hpEl = document.getElementById("bossHpBar");
    const ghostEl = document.getElementById("bossGhostBar");
    const hpnEl = document.getElementById("bossHpn");
    const infoEl = document.getElementById("bossInfo");
    const heartsEl = document.getElementById("bossHearts");

    if (hpEl) hpEl.style.transform = `scaleX(${ratio.toFixed(4)})`;
    if (ghostEl) ghostEl.style.transform = `scaleX(${ratio.toFixed(4)})`;
    if (hpnEl) hpnEl.textContent = `${r.hp}/${maxHp}`;
    if (heartsEl) {
      heartsEl.innerHTML = Scene().buildHeartsHtml(r.hearts, Number(ctx.battle.hearts || 0));
      heartsEl.setAttribute("aria-label", `Còn ${r.hearts} trên ${Number(ctx.battle.hearts || 0)} tim`);
    }

    const total = Number(ctx.battle.total || 0);
    const wrongSec = r.wrong_before ? Number(ctx.rules[ctx.battle.kind].wrong_seconds || 0) : 0;
    if (infoEl) {
      if (r.down) {
        const rem = Math.max(0, total - r.turn);
        infoEl.textContent = `Boss đã gục, còn ${rem} câu để chấm sao`;
      } else {
        const qNo = Math.min(r.turn + 1, Math.max(1, total)); // a refused turn has a number, but no answer
        const parts = [`Câu ${qNo}/${total}`];
        if (r.streak > 1) parts.push(`đúng liên tiếp ${r.streak}`);
        if (wrongSec > 0) parts.push(`boss ép giờ ${wrongSec} giây`);
        infoEl.textContent = parts.join(" · ");
      }
    }

    return renderDebuffs(ctx, question, animateDebuffs);
  }

  function renderToolButtons(ctx) {
    const box = document.getElementById("bossBuffs");
    if (!box) return;
    box.innerHTML = "";
    Scene().TOOL_CARDS.forEach((def) => {
      const cnt = ctx.cardCounts[def.id] || 0;
      const isPending = ctx.pendingTurnCards.includes(def.id);
      const isShieldOn = def.id === "shield" && (ctx.replay.shield || isPending);
      const isDoubleOn = def.id === "double" && isPending;
      const noSpare = def.id === "swap" && (!ctx.session || !ctx.session.spares || ctx.session.spares.length === 0);
      const disabled =
        cnt <= 0 ||
        isPending ||
        (def.id === "shield" && ctx.replay.shield) ||
        noSpare;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "boss-tool";
      if (isShieldOn || isDoubleOn) btn.classList.add("on");
      btn.id = `bossTool-${def.id}`;
      btn.dataset.tool = def.id;
      btn.style.setProperty("--boss-tool-a", def.a);
      btn.style.setProperty("--boss-tool-b", def.b);
      btn.disabled = disabled;
      btn.setAttribute("aria-label", `${def.name}: ${def.tip}`);
      btn.innerHTML = `<i>${cnt}</i>${Scene().buildToolIconSvg(def)}<small>${escapeHtml(def.name)}</small>`;

      btn.addEventListener("pointerenter", () => {
        const tip = document.getElementById("bossTip");
        if (tip) tip.textContent = noSpare && cnt > 0 ? "Không còn câu dự bị để đổi" : def.tip;
      });
      btn.addEventListener("pointerleave", () => {
        const tip = document.getElementById("bossTip");
        if (tip) tip.textContent = "";
      });
      btn.addEventListener("click", () => useToolCard(ctx, def.id));
      box.appendChild(btn);
    });
  }

  function useToolCard(ctx, id) {
    if (_ctx !== ctx || ctx.locked || ctx.ended || ctx.finishing) return;
    if ((ctx.cardCounts[id] || 0) <= 0) return;
    if (ctx.pendingTurnCards.includes(id)) return;
    if (id === "shield" && ctx.replay.shield) return;

    const entry = StudySession.currentEntry(ctx.session);
    if (!entry || entry.state !== "open") return;

    if (id === "swap") {
      if (!ctx.session.spares || ctx.session.spares.length === 0) {
        showToast("Không có câu dự bị để đổi.", 2500);
        return;
      }
      const spareQ = ctx.session.spares[0];
      if (!StudySession.bringNext(ctx.session, entry.key, spareQ.id)) return;
      ctx.cardCounts.swap -= 1;
      ctx.pendingSwapped = entry.question.id;
      if (ctx.pendingTurnCards.includes("hint")) { // it showed something of the old question only
        ctx.pendingTurnCards = ctx.pendingTurnCards.filter((card) => card !== "hint");
        ctx.cardCounts.hint += 1;
        showToast("Câu mới chưa có gợi ý, thẻ Gợi ý được trả lại.", 2500);
      }
      ctx.pendingTurnCards.push("swap");
      renderToolButtons(ctx);
      renderCurrentQuestion(ctx);
      return;
    }

    if (id === "hint") {
      const wrongBtns = Array.from(document.querySelectorAll("#bossHand .boss-card")).filter(
        (btn) => Number(btn.dataset.idx) !== entry.question.correct_index && !btn.classList.contains("is-gone")
      );
      wrongBtns.slice(0, 2).forEach((btn) => {
        btn.classList.add("is-gone");
        btn.disabled = true;
      });
      ctx.cardCounts.hint -= 1;
      ctx.pendingTurnCards.push("hint");
      renderToolButtons(ctx);
      return;
    }

    ctx.cardCounts[id] -= 1;
    ctx.pendingTurnCards.push(id);
    renderToolButtons(ctx);
  }

  function showSay(ctx, text, delayMs = 0) {
    const el = document.getElementById("bossSay");
    const textEl = document.getElementById("bossSayText") || el;
    if (!el || !textEl) return;
    clearTimeout(ctx.sayTimer);
    clearTimeout(ctx.sayHideTimer);
    el.classList.remove("on");
    const reduced = Scene().isReducedMotion();
    const narrow = Boolean(root.matchMedia && root.matchMedia("(max-width: 760px)").matches);
    const delay = reduced ? 0 : delayMs;

    const showNow = () => {
      if (_ctx !== ctx || !el.isConnected) return;
      const boss = document.getElementById("bossActor");
      if (!narrow && boss && boss.offsetWidth > 0) {
        const rawX = boss.offsetLeft + boss.offsetWidth * 0.745;
        const maxAllowedW = Math.max(160, root.innerWidth - rawX - 14);
        const x = Math.min(rawX, Math.max(12, root.innerWidth - maxAllowedW - 14));
        const y = Math.max(70, boss.offsetTop + boss.offsetHeight * 0.05);
        el.style.left = `${x.toFixed(1)}px`;
        el.style.top = `${y.toFixed(1)}px`;
        el.style.right = "auto";
        el.style.maxWidth = `${Math.max(140, root.innerWidth - x - 14).toFixed(1)}px`;
      } else {
        el.style.left = "";
        el.style.top = "";
        el.style.right = "";
        el.style.maxWidth = "";
      }
      el.classList.add("on");
      Scene().noi(textEl, text);
      if (!reduced && typeof el.animate === "function") {
        el.animate(
          [
            { transform: "scale(0.3) rotate(9deg)" },
            { transform: "scale(1.07) rotate(-2deg)", offset: 0.6 },
            { transform: "none" },
          ],
          { duration: 260, easing: Scene().EASE_JOLLY }
        );
      }
      ctx.sayHideTimer = setTimeout(() => {
        if (_ctx !== ctx || !el.isConnected) return;
        if (!reduced && typeof el.animate === "function") {
          el.animate([{ transform: "none", opacity: 1 }, { transform: "scale(0.7)", opacity: 0 }], { duration: 130 });
        }
        el.classList.remove("on");
      }, 1750);
    };

    if (delay > 0) {
      ctx.sayTimer = setTimeout(showNow, delay);
    } else {
      showNow();
    }
  }

  function restPose(ctx) {
    if (!ctx || !ctx.replay) return;
    if (ctx.replay.down) {
      Scene().setPose(ctx.battle.kind, "defeated");
      return;
    }
    const maxHp = Math.max(1, Number(ctx.battle.hp || 1));
    const ratio = ctx.replay.hp / maxHp;
    Scene().setPose(ctx.battle.kind, ratio <= 0.35 ? "weakened" : "idle");
  }

  function scheduleIdleAndTaunt(ctx) {
    clearTimeout(ctx.fidgetTimer);
    clearTimeout(ctx.tauntTimer);
    if (_ctx !== ctx || ctx.locked || ctx.ended || ctx.finishing || !isOpen()) return;

    let idleStep = 0;
    const stepIdle = () => {
      if (_ctx !== ctx || ctx.locked || ctx.ended || ctx.finishing || !isOpen()) return;
      if (!document.hidden && !ctx.replay.down) {
        Scene().animateIdle(
          ctx.battle.kind,
          idleStep++,
          () => _ctx !== ctx || ctx.locked,
          () => restPose(ctx)
        );
      }
      ctx.fidgetTimer = setTimeout(stepIdle, 3800);
    };
    ctx.fidgetTimer = setTimeout(stepIdle, 3800);

    ctx.tauntTimer = setTimeout(() => {
      if (_ctx !== ctx || ctx.locked || ctx.ended || ctx.finishing || !isOpen()) return;
      clearTimeout(ctx.fidgetTimer);
      if (!ctx.replay.down) {
        Scene().playTauntSequence(ctx.battle.kind);
      }
      showSay(ctx, TAUNTS_IDLE[ctx.nextTurn % TAUNTS_IDLE.length]);
      ctx.poseTimer = setTimeout(() => {
        if (_ctx === ctx && !ctx.locked) {
          restPose(ctx);
          scheduleIdleAndTaunt(ctx);
        }
      }, 3200);
    }, 15000);
  }

  function buildDisplayOptions(ctx, question) {
    const base = Array.isArray(question.options) ? question.options : [];
    const maxOpts = Number((ctx.rules && ctx.rules.max_options) || 6);
    const list = base.map((text, idx) => ({ text, idx }));
    if (ctx.replay.wrong_before && Array.isArray(question.extra_options) && question.extra_options.length > 0) {
      if (list.length < maxOpts) {
        list.push({ text: question.extra_options[0], idx: base.length });
      }
    }
    return list.sort(() => Math.random() - 0.5);
  }

  function layoutDesktopHand(hand, cards) {
    const n = cards.length;
    if (n === 0) return;
    const N = Math.max(1, n - 1);
    const cardW = Math.min(230, root.innerHeight * 0.31);
    cards.forEach((btn) => {
      btn.style.width = `${cardW}px`;
    });
    const cardH = cards[0].offsetHeight || root.innerHeight * 0.42;
    const g = (N / 2) * 4.5 * (Math.PI / 180);
    const blockers = ["#bossBuffs", "#bossDebuffs", "#bossHearts"]
      .map((sel) => document.querySelector(sel)?.getBoundingClientRect())
      .filter((r) => r && r.width > 0)
      .map((r) => r.left);
    const minRight = blockers.length > 0 ? Math.min(...blockers) : root.innerWidth - 24;
    const cho = Math.max(
      cardW * 0.4,
      minRight - 38 - hand.offsetLeft - (cardW / 2) * (1 + Math.cos(g)) - cardH * Math.sin(g)
    );
    const gap = Math.min(cardW * 0.8, cho / N);

    cards.forEach((btn, k) => {
      const mid = k - (n - 1) / 2;
      const baseTransform = `translateY(${(Math.abs(mid) * 12).toFixed(1)}px) rotate(${(mid * 4.5).toFixed(1)}deg)`;
      btn.style.left = `${(k * gap).toFixed(1)}px`;
      btn.style.top = "";
      btn.style.zIndex = String(k + 1);
      btn.style.transform = baseTransform;
      btn.style.translate = "";
      btn.style.setProperty("--nga", `${(mid * 9).toFixed(1)}deg`);
      btn.dataset.baseTransform = baseTransform;
      btn.dataset.baseZ = String(k + 1);
    });

    // One font size for the whole hand; only a card with a too-long word goes smaller, last line inside window.
    const T = cards.map((c, j) => {
      const s = c.querySelector(".boss-card-text");
      const x = s ? s.textContent : "";
      const W = j < n - 1 ? Math.max(44, Math.min(cardW - 44, gap - 24)) : Math.max(70, cardW - 44);
      const words = x.trim().split(/\s+/).filter(Boolean);
      const tuLen = words.length ? Math.max(...words.map((w) => w.length)) : 1;
      const lien = x.length < 12 && (/[()²³]|^\S+$/.test(x) || W / Math.max(1, x.length) / 0.6 >= 16);
      const tu = W / Math.max(1, /[()²³]/.test(x) && x.length < 12 ? x.length : tuLen) / 0.6;
      return { s, W, lien, x, tu };
    });
    const ngan = T.every((o) => o.lien);
    const dai = Math.max(0, ...T.map((o) => o.x.length));
    let co = Math.max(
      14.5,
      Math.min(
        ...T.map((o) => o.tu),
        ngan
          ? Math.min(root.innerHeight * 0.045, 40, ...T.map((o) => o.W / Math.max(1, o.x.length) / 0.6))
          : Math.min(25, Math.max(16, root.innerHeight * (dai < 26 ? 0.027 : 0.0235)))
      )
    );
    const viet = () => {
      T.forEach((o) => {
        if (!o.s) return;
        const f = Math.max(13, Math.min(co, o.tu));
        o.s.style.maxWidth = `${o.W}px`;
        o.s.style.paddingRight = "";
        o.s.style.fontSize = `${f}px`;
        o.s.style.whiteSpace = o.lien && o.x.length * f * 0.6 <= o.W ? "nowrap" : "normal";
      });
    };
    viet();
    while (
      co > 13.5 &&
      T.some(
        (o) =>
          o.s &&
          (o.s.offsetHeight > root.innerHeight * 0.118 || o.s.getBoundingClientRect().bottom > root.innerHeight - 6)
      )
    ) {
      co = Math.max(13.5, co - 0.5);
      viet();
    }
  }

  function renderCurrentQuestion(ctx) {
    const entry = StudySession.currentEntry(ctx.session);
    if (!entry) {
      showEndScreen(ctx, ctx.replay.result === "won" ? "won" : "lost_questions");
      return;
    }

    const q = entry.question;
    StudySession.markShown(ctx.session, entry.key);
    ctx.locked = false;

    clearTimeout(ctx.sayTimer);
    clearTimeout(ctx.sayHideTimer);
    document.getElementById("bossSay")?.classList.remove("on");

    const alertBox = document.getElementById("bossSaveAlert");
    if (alertBox) {
      alertBox.textContent = "";
      alertBox.classList.add("hidden");
    }

    const qText = document.getElementById("bossQuestionText");
    const qBubble = document.getElementById("bossQuestion");
    if (qText) {
      const str = q.question || "";
      qText.classList.toggle("is-long", str.length > 130);
      Scene().noi(qText, str, { nhip: Math.min(30, 300 / Math.max(1, str.split(" ").length)) });
    }
    Scene().nhun(qBubble, 0.7);
    qBubble?.focus({ preventScroll: true }); // the cards that had the focus are gone

    const opts = buildDisplayOptions(ctx, q);
    const hand = document.getElementById("bossHand");
    const narrow = Boolean(root.matchMedia && root.matchMedia("(max-width: 760px)").matches);
    const reduced = Scene().isReducedMotion();

    if (hand) {
      hand.innerHTML = "";
      const buttons = [];
      opts.forEach((opt, k) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "boss-card";
        btn.dataset.idx = String(opt.idx);
        const textStr = String(opt.text || "");
        btn.innerHTML = `<span class="boss-card-in"><b>${"ABCDEF"[k]}</b><span class="boss-card-text${narrow && textStr.length > 60 ? " is-long" : ""}"></span></span>`;
        btn.querySelector(".boss-card-text").textContent = textStr;

        let heldTimer = null;
        let peeked = false;
        const lift = () => {
          if (ctx.locked || btn.disabled || btn.classList.contains("is-gone")) return;
          btn.classList.add("up");
          btn.style.zIndex = "20";
          btn.style.transform = narrow ? "scale(1.03)" : "translateY(-9vh) scale(1.14)";
          if (!narrow) {
            buttons.forEach((o, j) => {
              if (!o.classList.contains("is-gone")) {
                o.style.translate = j === k ? "" : j < k ? "-12px 6px" : "26px 6px";
              }
            });
          }
        };
        const lower = () => {
          if (ctx.locked) return;
          btn.classList.remove("up");
          btn.style.zIndex = btn.dataset.baseZ || String(k + 1);
          btn.style.transform = narrow ? "none" : btn.dataset.baseTransform || "none";
          if (!narrow) {
            buttons.forEach((o) => {
              if (!o.classList.contains("is-gone")) o.style.translate = "";
            });
          }
        };

        btn.addEventListener("pointerenter", (e) => {
          if (e.pointerType === "mouse") lift();
        });
        btn.addEventListener("pointerleave", () => {
          clearTimeout(heldTimer);
          lower();
        });
        btn.addEventListener("focus", lift);
        btn.addEventListener("blur", lower);
        btn.addEventListener("pointerdown", (e) => {
          peeked = false;
          if (e.pointerType !== "mouse") {
            heldTimer = setTimeout(() => {
              peeked = true;
              lift();
            }, 280);
          }
        });
        btn.addEventListener("pointerup", () => clearTimeout(heldTimer));
        btn.addEventListener("pointercancel", () => clearTimeout(heldTimer));
        btn.addEventListener("contextmenu", (e) => e.preventDefault());
        btn.addEventListener("click", () => {
          if (peeked) {
            peeked = false;
            lower();
            return;
          }
          submitCardAnswer(opt.idx, false);
        });

        hand.appendChild(btn);
        buttons.push(btn);
      });

      if (!narrow) {
        layoutDesktopHand(hand, buttons);
        if (!reduced && typeof hand.animate === "function") {
          buttons.forEach((btn, k) => {
            btn.animate(
              [{ transform: "translateY(38vh) rotate(0deg)", opacity: 0 }, { transform: btn.dataset.baseTransform, opacity: 1 }],
              { duration: 340, delay: k * 60, easing: Scene().EASE_SPRING, fill: "backwards" }
            );
          });
        }
      } else {
        buttons.forEach((btn, k) => {
          btn.style.width = "";
          btn.style.left = "";
          btn.style.transform = "none";
          btn.dataset.baseTransform = "none";
          if (!reduced && typeof btn.animate === "function") {
            btn.animate(
              [{ transform: "translateX(110%)" }, { transform: "none" }],
              { duration: 280, delay: k * 50, easing: Scene().EASE_JOLLY, fill: "backwards" }
            );
          }
        });
      }
    }

    if (ctx.countdown && ctx.countdown.rafId) {
      cancelAnimationFrame(ctx.countdown.rafId);
    }
    ctx.countdown = null;
    const fuse = document.getElementById("bossFuse");
    const timeBar = document.getElementById("bossTimeBar");
    const spark = document.getElementById("bossFuseSpark");
    const wrongSec = ctx.replay.wrong_before ? Number(ctx.rules[ctx.battle.kind].wrong_seconds || 0) : 0;
    if (timeBar) {
      if (wrongSec > 0) {
        if (fuse) {
          fuse.classList.remove("hidden");
          fuse.setAttribute("aria-label", `Còn ${wrongSec} giây`);
        }
        timeBar.classList.remove("hidden");
        timeBar.style.transform = "scaleX(1)";
        if (spark) spark.style.transform = "none";
        ctx.countdown = {
          totalMs: wrongSec * 1000,
          remainingMs: wrongSec * 1000,
          lastTs: performance.now(),
          paused: document.hidden,
          warned: false,
          lastBeepSec: 6,
          rafId: null,
        };
        if (!document.hidden) {
          ctx.countdown.rafId = requestAnimationFrame(() => tickCountdown(ctx));
        }
      } else {
        if (fuse) fuse.classList.add("hidden");
        timeBar.classList.add("hidden");
      }
    }

    restPose(ctx);
    updatePlateAndHearts(ctx, q, false);
    renderToolButtons(ctx);
    scheduleIdleAndTaunt(ctx);
  }

  function showSaveFailure(ctx, message) {
    const alertBox = document.getElementById("bossSaveAlert");
    if (alertBox) {
      alertBox.textContent = message;
      alertBox.classList.remove("hidden");
    }
    if (typeof root.showToast === "function") {
      root.showToast(message, 4500);
    }
    document.querySelectorAll("#bossHand .boss-card, #bossBuffs .boss-tool").forEach((el) => {
      if (el.classList.contains("boss-card")) {
        el.disabled = el.classList.contains("is-gone");
      }
    });
    renderToolButtons(ctx);
    ctx.locked = false;
    if (ctx.countdown && ctx.countdown.remainingMs <= 0) {
      ctx.countdown.remainingMs = ctx.countdown.totalMs; // time was up but not stored: the question comes back whole
      ctx.countdown.warned = false;
      ctx.countdown.lastBeepSec = 6;
    }
    resumeCountdown(ctx);
    scheduleIdleAndTaunt(ctx);
  }

  async function submitCardAnswer(selectedIdx, dontKnow) {
    const ctx = _ctx;
    if (!ctx || ctx.locked || ctx.ended || ctx.finishing) return;
    const session = ctx.session;
    const entry = StudySession.currentEntry(session);
    if (!entry || entry.state !== "open") return;

    ctx.locked = true;
    clearTimeout(ctx.fidgetTimer);
    clearTimeout(ctx.tauntTimer);
    pauseCountdown(ctx);

    const snap = FocusDeskSession.snapshot(() => _ctx === ctx);
    document.querySelectorAll("#bossHand .boss-card, #bossBuffs .boss-tool").forEach((b) => {
      b.disabled = true;
    });

    if (root.FocusDeskDeviceRole && !root.FocusDeskDeviceRole.mayWorkOffline()) {
      const check = await root.FocusDeskDeviceRole.checkHealthBeforeAnswer();
      if (!FocusDeskSession.isCurrent(snap)) return;
      if (!check.allowed) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          showSaveFailure(ctx, check.reason);
        });
        return;
      }
    }

    const turnCards = [...ctx.pendingTurnCards];
    const swapped = ctx.pendingSwapped;
    const turnNumber = ctx.nextTurn;
    const savePromise = StudySession.submit(
      session,
      entry.key,
      {
        mode: "quiz",
        selected_index: dontKnow ? null : selectedIdx,
        dont_know: Boolean(dontKnow),
        battle: { turn: turnNumber, cards: turnCards, swapped },
      },
      { healthChecked: true }
    );
    if (!savePromise) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        showSaveFailure(ctx, "Không thể ghi câu trả lời. Vui lòng thử lại.");
      });
      return;
    }

    const res = await FocusDeskDesktop.untilStored(savePromise);
    if (!FocusDeskSession.isCurrent(snap)) return;
    if (!res.ok) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        const msg =
          res.error && res.error.name === "QuotaExceededError"
            ? "Bộ nhớ thiết bị đã đầy, không thể lưu câu trả lời."
            : (res.error && res.error.message) || "Không thể lưu câu trả lời. Vui lòng thử lại.";
        showSaveFailure(ctx, msg);
      });
      return;
    }

    FocusDeskSession.commitIfCurrent(snap, () => {
      const q = entry.question;
      const prevReplay = ctx.replay;
      ctx.answers.push({
        turn: turnNumber,
        question_id: q.id,
        correct: res.isCorrect,
        cards: turnCards,
        swapped,
      });
      ctx.nextTurn = turnNumber + 1;
      ctx.replay = FocusDeskBoss.replay(ctx.rules, ctx.battle, ctx.answers);
      ctx.pendingTurnCards = [];
      ctx.pendingSwapped = null;
      ctx.countdown = null;

      if (typeof root.onAnswerSaved === "function") root.onAnswerSaved();
      if (root.FocusDeckSync && navigator.onLine) {
        root.FocusDeckSync.sync().catch(() => {});
      }

      const cards = Array.from(document.querySelectorAll("#bossHand .boss-card"));
      let chosenBtn = null;
      cards.forEach((btn) => {
        const idx = Number(btn.dataset.idx);
        btn.classList.remove("up");
        if (idx === q.correct_index) btn.classList.add("ok");
        else if (!dontKnow && idx === selectedIdx) {
          btn.classList.add("no");
          chosenBtn = btn;
        } else {
          btn.classList.add("is-gone");
        }
        if (idx === selectedIdx && !dontKnow) chosenBtn = btn;
      });

      const narrow = Boolean(root.matchMedia && root.matchMedia("(max-width: 760px)").matches);
      const reduced = Scene().isReducedMotion();
      const kind = ctx.battle.kind;
      const usedDouble = turnCards.includes("double");
      document.getElementById("bossResult").textContent =
        `${res.isCorrect ? "Đúng." : `Sai. Đáp án đúng: ${q.options[q.correct_index]}.`} Còn ${ctx.replay.hearts} tim, boss còn ${ctx.replay.hp} máu.`;

      if (!narrow) {
        cards.forEach((btn) => {
          btn.style.translate = "";
        });
      }

      if (res.isCorrect) {
        const baseDmg = Number(ctx.rules.damage);
        const critEvery = Math.max(1, Number(ctx.rules.crit_every));
        const critDmg = Number(ctx.rules.crit_damage);
        let hitDmg = ctx.replay.streak % critEvery === 0 ? critDmg : baseDmg;
        if (usedDouble) hitDmg *= Number(ctx.rules.double_factor);
        const isCrit = hitDmg > baseDmg;

        if (!narrow && chosenBtn) {
          chosenBtn.getAnimations().forEach((a) => {
            if (!(a instanceof CSSTransition)) a.cancel();
          });
          if (reduced || typeof chosenBtn.animate !== "function") {
            chosenBtn.style.visibility = "hidden";
          } else {
            const boss = document.getElementById("bossActor");
            const R = chosenBtn.getBoundingClientRect();
            const dx = boss && boss.offsetWidth > 0 ? boss.offsetLeft + boss.offsetWidth * 0.5 - R.left - R.width / 2 : root.innerWidth * 0.48;
            const dy = boss && boss.offsetHeight > 0 ? boss.offsetTop + boss.offsetHeight * 0.42 - R.top - R.height / 2 : -root.innerHeight * 0.44;
            const kf = [
              { transform: "translateY(-4vh)" },
              { transform: "translate(-3vw, -1vh) rotate(-17deg) scale(1.07)", offset: 0.3, easing: "cubic-bezier(0.5, 0, 0.9, 0.6)" },
              { transform: `translate(${dx * 0.55}px, ${dy * 0.95 - 30}px) rotate(150deg) scale(0.72)`, offset: 0.68, easing: "linear" },
              { transform: `translate(${dx}px, ${dy}px) rotate(330deg) scale(0.36)` },
            ];
            chosenBtn.style.transformOrigin = "50% 50%";
            for (let k = 3; k--; ) {
              const e = k ? chosenBtn.cloneNode(true) : chosenBtn;
              if (k) {
                const inn = e.querySelector(".boss-card-in");
                if (inn) inn.replaceChildren();
                e.style.zIndex = String(k);
                e.style.opacity = String(0.5 / k);
                e.disabled = true;
                chosenBtn.before(e);
              }
              const anim = e.animate(kf, { duration: 410, delay: k * 28, fill: "both" });
              anim.onfinish = () => {
                if (k) e.remove();
                else e.style.visibility = "hidden";
              };
            }
          }
        }
        ctx.hitTimer = setTimeout(() => {
          if (_ctx !== ctx || !isOpen()) return;
          playSound(ctx, "danh");
          Scene().playHitSequence(kind, isCrit, hitDmg, narrow, { double: usedDouble, streak: ctx.replay.streak });
          if (ctx.replay.down) Scene().setPose(kind, "defeated");
          updatePlateAndHearts(ctx, q, false);
          renderToolButtons(ctx);
          if (prevReplay.wrong_before) {
            Scene().showStamp("Gỡ sạch!", "var(--boss-stamp-ok)", "hết rối, hết ép giờ");
          }
        }, reduced ? 0 : 380);
      } else {
        const shielded = prevReplay.shield && !ctx.replay.shield;
        const lostHeart = ctx.replay.hearts < prevReplay.hearts;
        const healed = Math.max(0, ctx.replay.hp - prevReplay.hp);
        if (shielded) {
          Scene().setPose(kind, "windup");
          showSay(ctx, "Hừ, có khiên à?");
          ctx.stampTimer = setTimeout(() => {
            if (_ctx === ctx) Scene().showStamp("Đỡ được!", "var(--boss-stamp-shield)", "khiên vỡ, không mất tim");
          }, reduced ? 0 : 240);
        } else if (!prevReplay.down) {
          playSound(ctx, "boss");
          Scene().playAttackSequence(kind, lostHeart, healed, narrow);
          showSay(ctx, dontKnow ? "Hết giờ!" : TAUNTS_MISS[turnNumber % TAUNTS_MISS.length], reduced ? 0 : 620);
          ctx.poseTimer = setTimeout(() => {
            if (_ctx === ctx) Scene().setPose(kind, "taunt");
          }, reduced ? 0 : 600);
        } else {
          showSay(ctx, dontKnow ? "Hết giờ!" : "Không sao, boss đã gục!");
        }

        if (!narrow) {
          const handEl = document.getElementById("bossHand");
          const okBtn = cards.find((e) => e.classList.contains("ok"));
          if (handEl && okBtn) {
            ctx.revealTimer = setTimeout(() => {
              if (_ctx !== ctx || !isOpen()) return;
              const H = handEl.clientWidth;
              const w = okBtn.offsetWidth;
              const dat = (e, x, y, g, k) => {
                e.style.transform = `translate(${x - e.offsetLeft}px, ${y}vh) rotate(${g}deg) scale(${k})`;
                const inn = e.querySelector(".boss-card-in");
                if (inn) inn.insertAdjacentHTML("beforeend", Scene().dauSvg(e.classList.contains("ok")));
                const txtEl = e.querySelector(".boss-card-text");
                if (txtEl) txtEl.style.maxWidth = "none";
              };
              if (chosenBtn && chosenBtn !== okBtn) {
                chosenBtn.style.zIndex = "30";
                dat(chosenBtn, H * 0.5 - w * 1.15, -2, -6, 1);
              }
              okBtn.style.zIndex = "31";
              dat(okBtn, chosenBtn && chosenBtn !== okBtn ? H * 0.5 + w * 0.08 : H * 0.5 - w / 2, -5, 3, 1.07);
            }, reduced ? 0 : 380);
          }
        }

        const newestDebuff = updatePlateAndHearts(ctx, q, true);
        renderToolButtons(ctx);
        if (!shielded && newestDebuff && !ctx.replay.down && !reduced) {
          ctx.stampTimer = setTimeout(() => {
            if (_ctx === ctx) Scene().showStamp(newestDebuff[0], newestDebuff[1], newestDebuff[2]);
          }, 800);
        }
      }

      const waitMs = reduced ? 180 : res.isCorrect ? 1700 : 2900;
      ctx.turnTimer = setTimeout(() => {
        if (_ctx !== ctx) return;
        const r = ctx.replay;
        if (r.result === "lost" && !r.down && r.hearts <= 0) {
          ctx.finishing = true;
          clearTimers(ctx);
          const handEl = document.getElementById("bossHand");
          if (handEl) handEl.innerHTML = "";
          const finishToLost = () => {
            if (_ctx !== ctx || ctx.ended) return;
            ctx.finishing = false;
            if (typeof ctx.cancelFinisher === "function") {
              ctx.cancelFinisher();
              ctx.cancelFinisher = null;
            }
            showEndScreen(ctx, "lost_hearts");
          };
          ctx.skipFinisher = finishToLost;
          ctx.cancelFinisher = Scene().startFinisher(kind, finishToLost, {
            onKetLieu: () => playSound(ctx, "ketlieu"),
          });
          document.getElementById("bossFinSkip")?.addEventListener("click", (ev) => {
            ev.stopPropagation();
            finishToLost();
          });
          document.getElementById("bossFin")?.addEventListener("click", () => finishToLost());
          return;
        }
        if (r.result !== null) {
          showEndScreen(ctx, r.result === "won" ? "won" : "lost_questions");
          return;
        }

        const openEntries = [];
        const openLevels = [];
        ctx.session.entries.forEach((e, idx) => {
          if (idx > ctx.session.index && e.state === "open") {
            openEntries.push(e);
            openLevels.push(Number(e.question.bloom_level) || 2);
          }
        });
        const nextPickIdx = FocusDeskBoss.nextQuestion(openLevels, [], r.wrong_before);
        if (nextPickIdx !== null && openEntries[nextPickIdx]) {
          StudySession.bringNext(ctx.session, entry.key, openEntries[nextPickIdx].question.id);
        }
        if (StudySession.advance(ctx.session, entry.key)) {
          renderCurrentQuestion(ctx);
        } else {
          showEndScreen(ctx, r.result === "won" ? "won" : "lost_questions");
        }
      }, waitMs);
    });
  }

  function showEndScreen(ctx, outcome) {
    if (_ctx !== ctx || ctx.ended) return;
    ctx.ended = true;
    ctx.locked = true;
    clearTimers(ctx);

    const endEl = document.getElementById("bossEnd");
    const handEl = document.getElementById("bossHand");
    const fuse = document.getElementById("bossFuse");
    const timeBar = document.getElementById("bossTimeBar");
    if (handEl) handEl.innerHTML = "";
    if (fuse) fuse.classList.add("hidden");
    if (timeBar) timeBar.classList.add("hidden");
    if (!endEl) return;

    const kind = ctx.battle.kind;
    const bossName = Scene().bossNameOf(kind);

    if (outcome === "won" && root.FocusDeskBossWin) {
      const appState = typeof state !== "undefined" ? state : root.state;
      const subj =
        appState && Array.isArray(appState.subjects)
          ? appState.subjects.find((s) => Number(s.id) === Number(ctx.subjectId))
          : null;
      const subjectName = (subj && subj.name) || ctx.battle.subject_name || "Môn học";
      const gameStats =
        appState && appState.game && typeof root.getNormalizedGameStats === "function"
          ? root.getNormalizedGameStats()
          : null;
      endEl.classList.remove("hidden");
      root.FocusDeskBossWin.show({
        endEl,
        ctx,
        bossName,
        subjectName,
        gameStats,
        alreadySettled: Boolean(ctx.alreadySettled),
        isOnline: navigator.onLine,
        snap: FocusDeskSession.snapshot(() => _ctx === ctx),
        playSound: (name) => playSound(ctx, name),
        onShelf: () => {
          FocusDeskProfilePage.bossWon(ctx.subjectId, ctx.battle.number * 15);
          return leaveBattle("profile");
        },
        onLeave: () => leaveBattle(),
        onAnimChange: (val) => {
          if (_ctx === ctx) ctx.winAnimating = Boolean(val);
        },
      });
      return;
    }

    const r = ctx.replay;
    const attempt = Number(ctx.battle.attempt || 1);
    const scoreMax = Number(ctx.rules.score_max || 4000);
    const remainingOpen = ctx.session
      ? ctx.session.entries.filter((e) => e.state === "open").map((e) => ({ ...e.question }))
      : [];

    const artMarkup =
      kind === "main"
        ? `<div class="boss-end-major boss-pose-${outcome === "won" ? "defeated" : "taunt"}">${Scene().MAJOR_BOSS_SVG}</div>`
        : `<img class="boss-end-img" src="${outcome === "won" ? Scene().ART.defeated : Scene().ART.taunt}" alt="${escapeHtml(bossName)}" />`;

    let title = "";
    let sub = "";
    let statsHtml = "";
    let actionsHtml = `<button type="button" class="btn btn-primary" id="bossEndLeaveBtn">Về đường ray</button>`;

    if (outcome === "won") {
      const starsStr = "★".repeat(r.stars) + "☆".repeat(Math.max(0, (attempt >= 2 ? 3 : 4) - r.stars));
      title = `Hạ được ${bossName}!`;
      sub = attempt >= 2 ? "Đấu lại thành công · tối đa 3 sao, 50% EXP thưởng." : "Chiến thắng chương này!";
      statsHtml = `
        <div class="boss-end-stars" aria-label="${r.stars} sao">${starsStr} <span>(${r.stars} sao)</span></div>
        <div class="boss-end-metrics">
          <span>Điểm: <strong>${r.score}/${scoreMax}</strong></span>
          <span>Thưởng: <strong>+${r.bonus_exp} EXP</strong></span>
        </div>
      `;
    } else if (outcome === "lost_hearts") {
      title = "Ký ức của bạn đã bị lấy đi";
      sub =
        attempt >= 2
          ? "Hết tim · Đã hết lượt đấu lại cho boss này."
          : "Hết tim · Bạn có thể đấu lại sau ít nhất 1 ngày học nữa (ưu tiên câu sai, tối đa 3★, thưởng 50%).";
      statsHtml = `<div class="boss-end-metrics"><span>Điểm: <strong>${r.score}/${scoreMax}</strong></span></div>`;
      if (remainingOpen.length > 0) {
        actionsHtml = `
          <button type="button" class="btn btn-primary" id="bossFinishRestBtn">Làm nốt đề</button>
          <button type="button" class="btn btn-ghost" id="bossEndLeaveBtn">Về đường ray</button>
        `;
      }
    } else {
      title = "Hết đề, boss còn đứng";
      sub =
        attempt >= 2
          ? "Đã hết lượt đấu lại cho boss này."
          : "Bạn có thể đấu lại sau ít nhất 1 ngày học nữa (ưu tiên câu sai, tối đa 3★, thưởng 50%).";
      statsHtml = `<div class="boss-end-metrics"><span>Điểm: <strong>${r.score}/${scoreMax}</strong></span></div>`;
    }

    endEl.className = "boss-end";
    endEl.innerHTML = `
      ${artMarkup}
      <h2 id="bossDialogTitle" class="boss-end-title-chu">${escapeHtml(title)}</h2>
      <p class="boss-end-sub">${escapeHtml(sub)}</p>
      ${statsHtml}
      <div class="boss-end-actions">${actionsHtml}</div>
    `;
    endEl.classList.remove("hidden");

    const titleEl = document.getElementById("bossDialogTitle");
    if (titleEl && outcome !== "won") {
      Scene().chu(titleEl, title, {
        c: "var(--boss-lose-c)",
        s: "var(--boss-lose-s)",
        nhip: 16,
        kieu: "nay",
      });
    }
    if (!ctx.endSounded) {
      ctx.endSounded = true;
      playSound(ctx, outcome === "won" ? "thang" : "thua");
    }

    document.getElementById("bossEndLeaveBtn")?.addEventListener("click", () => leaveBattle());
    document.getElementById("bossFinishRestBtn")?.addEventListener("click", () => {
      const subjectId = ctx.subjectId;
      const usedOffline = !navigator.onLine;
      _openSeq += 1;
      closeDialogOnly();
      if (typeof root.openPracticeArena === "function" && remainingOpen.length > 0) {
        root.openPracticeArena(remainingOpen, subjectId, usedOffline);
      }
    });
    document.getElementById("bossEndLeaveBtn")?.focus();
  }

  function startBattleScreen(subjectId, rules, battle, answers) {
    const kind = battle.kind === "main" ? "main" : "minor";
    const bossName = Scene().bossNameOf(kind);
    const replay = FocusDeskBoss.replay(rules, battle, answers);
    const { remainingQuestions, remainingSpares, cardCounts } = computeRemainingQuestionsAndSpares(battle, answers);
    const nextTurn = answers.length > 0 ? Math.max(...answers.map((a) => Number(a.turn) || 0)) + 1 : 1;

    const session = StudySession.create({
      subjectId,
      sessionId: -1,
      questions: remainingQuestions,
      spares: remainingSpares,
      battle: {
        id: battle.id,
        number: battle.number,
        kind,
        attempt: battle.attempt,
        hp: battle.hp,
        hearts: battle.hearts,
        total: battle.total,
        cards: battle.cards,
      },
      mode: "quiz",
    });

    const ctx = {
      subjectId,
      rules,
      battle,
      answers: [...answers],
      replay,
      session,
      cardCounts,
      pendingTurnCards: [],
      pendingSwapped: null, // the question the card "swap" of this turn took away
      nextTurn,
      locked: false,
      ended: false,
      finishing: false,
      winAnimating: false,
      endSounded: false,
      alreadySettled: replay.result === "won",
      prevDebuffs: {},
      countdown: null,
      fidgetTimer: null,
      tauntTimer: null,
      turnTimer: null,
      hitTimer: null,
      revealTimer: null,
      sayTimer: null,
      sayHideTimer: null,
      poseTimer: null,
      stampTimer: null,
      skipFinisher: null,
      cancelFinisher: null,
    };
    _ctx = ctx;

    Scene().preloadArt();
    showModalShell(Scene().buildBattleShellHtml(kind, bossName, battle.number));

    const plateTitle = document.getElementById("bossPlateTitle");
    if (plateTitle) plateTitle.textContent = bossName;
    Scene().setFaceArt(kind);

    document.getElementById("bossLeaveBtn")?.addEventListener("click", () => leaveBattle());

    if (replay.result !== null) {
      updatePlateAndHearts(ctx, null, false);
      renderToolButtons(ctx);
      restPose(ctx);
      const outcome =
        replay.result === "won"
          ? "won"
          : !replay.down && replay.hearts <= 0
            ? "lost_hearts"
            : "lost_questions";
      showEndScreen(ctx, outcome);
      return;
    }

    if (remainingQuestions.length === 0) {
      updatePlateAndHearts(ctx, null, false);
      renderToolButtons(ctx);
      showEndScreen(ctx, replay.down ? "won" : "lost_questions");
      return;
    }

    if (replay.wrong_before && session.entries.length > 0) {
      const levels = session.entries.map((e) => Number(e.question.bloom_level) || 2);
      const pickedIdx = FocusDeskBoss.nextQuestion(levels, [], true);
      if (pickedIdx !== null && session.entries[pickedIdx]) {
        StudySession.bringNext(session, session.entries[0].key, session.entries[pickedIdx].question.id);
      }
    }

    if (answers.length === 0) {
      Scene().playIntroBanner(bossName);
    }
    // In a task of its own: the scene and the first question together took too long on a slow machine.
    setTimeout(() => {
      if (_ctx === ctx) renderCurrentQuestion(ctx);
    }, 0);
  }

  function handleResize() {
    if (!_ctx || _ctx.ended || _ctx.finishing || !isOpen()) return;
    const narrow = Boolean(root.matchMedia && root.matchMedia("(max-width: 760px)").matches);
    const bg = document.getElementById("bossBg");
    if (bg) bg.innerHTML = Scene().buildHallSceneMarkup(narrow);
    const hand = document.getElementById("bossHand");
    if (hand) {
      const buttons = Array.from(hand.querySelectorAll(".boss-card"));
      if (!narrow) {
        layoutDesktopHand(hand, buttons);
      } else {
        buttons.forEach((btn) => {
          btn.style.width = "";
          btn.style.left = "";
          btn.style.transform = "none";
          btn.style.translate = "";
          btn.dataset.baseTransform = "none";
          const txt = btn.querySelector(".boss-card-text");
          if (txt) {
            txt.style.paddingRight = "";
            txt.style.maxWidth = "";
            txt.style.fontSize = "";
            txt.style.whiteSpace = "";
          }
        });
      }
    }
  }

  async function openForSubject(subjectId) {
    const subjId = Number(subjectId);
    if (!subjId) return;
    const seq = ++_openSeq;
    const snap = FocusDeskSession.snapshot(() => _openSeq === seq);

    renderDialogNotice("Đánh boss", "Đang tải thông tin trận boss…");
    await _lastSave; // the last answer of the battle that was just left
    if (!FocusDeskSession.isCurrent(snap)) return;

    let bossData = null;
    let fetchErr = null;
    let waiting = null; // answers not yet on the server; null = the battle comes from this device only
    if (navigator.onLine) {
      try {
        if (typeof root.flushPendingSyncBeforeRefresh === "function") await root.flushPendingSyncBeforeRefresh();
        if (!FocusDeskSession.isCurrent(snap)) return;
        const queue = root.FocusDeckDB ? await FocusDeckDB.getPendingSyncEvents(snap.user) : []; // before the reply: none is missed
        if (!FocusDeskSession.isCurrent(snap)) return;
        bossData = await api(`/api/boss?subject_id=${encodeURIComponent(subjId)}`, {}, snap);
        waiting = queue;
        if (!FocusDeskSession.isCurrent(snap)) return;
        if (root.FocusDeckDB && bossData) {
          FocusDeckDB.setMeta(`boss_${subjId}`, bossData, snap.owner).catch(() => {});
        }
      } catch (err) {
        if (!FocusDeskSession.isCurrent(snap)) return;
        fetchErr = err;
      }
    }

    if (!bossData && root.FocusDeckDB) {
      const isOfflineErr = !navigator.onLine || !fetchErr || !fetchErr.status || fetchErr.status >= 502;
      if (isOfflineErr) {
        const cached = await FocusDeckDB.getMeta(`boss_${subjId}`, null).catch(() => null);
        if (!FocusDeskSession.isCurrent(snap)) return;
        if (cached && cached.battle) {
          if (root.FocusDeskDeviceRole && !root.FocusDeskDeviceRole.mayWorkOffline()) {
            FocusDeskSession.commitIfCurrent(snap, () => {
              renderDialogNotice(
                "Thiết bị thứ hai",
                "Thiết bị thứ hai chỉ làm bài khi có mạng, không thể mở trận boss từ dữ liệu đã lưu.",
                true
              );
            });
            return;
          }
          bossData = cached;
        }
      }
    }

    if (!bossData) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        const msg =
          fetchErr && fetchErr.message && navigator.onLine
            ? fetchErr.message
            : "Đang ngoại tuyến và chưa có trận boss đang mở. Cần kết nối máy chủ để mở trận boss mới.";
        renderDialogNotice("Không thể mở trận boss", msg, true);
      });
      return;
    }

    if (bossData.battle) {
      const { battle, rules } = bossData;
      const answers = await StudySession.readBattleAnswers(root.FocusDeckDB, battle, waiting);
      if (!FocusDeskSession.isCurrent(snap)) return;
      const decided = !battle.total || FocusDeskBoss.replay(rules, battle, answers).result !== null;
      const allSent = waiting && !waiting.some((ev) => ev.payload && ev.payload.battle && ev.payload.battle.id === battle.id);
      if (decided && allSent) {
        // Its last questions were reported or deleted while it was closed: no answer will come to end it.
        try {
          bossData = await api(`/api/boss/battles/${battle.id}/settle`, { method: "POST" }, snap);
        } catch (err) {
          FocusDeskSession.commitIfCurrent(snap, () => renderDialogNotice("Chưa ghi được kết quả trận", err.message, true));
          return;
        }
        if (!FocusDeskSession.isCurrent(snap)) return;
        if (root.FocusDeckDB) FocusDeckDB.setMeta(`boss_${subjId}`, bossData, snap.owner).catch(() => {});
      }
      if (battle.total || bossData.battle) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          startBattleScreen(subjId, rules, battle, answers);
        });
        return;
      }
    }

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (bossData.available) {
        renderSetupScreen(subjId, bossData);
      } else {
        renderDialogNotice("Chưa mở trận boss", describeUnavailableReason(bossData), false);
      }
    });
  }

  root.FocusDeskBossUI = {
    openForSubject,
    leaveAccount,
    leaveBattle,
    isOpen,
    handleResize,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
