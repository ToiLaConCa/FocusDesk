/**
 * FocusDesk notes: sheets of paper on a line on tab "Ghi chú" and the note dialog.
 */

const NOTES_BATCH_SIZE = 60;
const NOTE_SWING_ANGLES = [-1.4, 1.1, -0.6, 1.6, -1.1, 0.7];
const NOTE_EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
const NOTE_POP = "cubic-bezier(0.175, 0.885, 0.32, 1.275)";
const NOTE_CLIP_SVG =
  '<svg viewBox="0 0 34 58" stroke="var(--quiz-ink)" stroke-width="3.600" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' +
  '<path fill="var(--c2)" d="M19 3h8.500l3 21-3.500 9 .5 19q0 3-3 3h-3.500q-3 0-3-3Z"/>' +
  '<path fill="var(--c1)" d="M15 3H6.500l-3 21L7 33l-.5 19q0 3 3 3H13q3 0 3-3Z"/>' +
  '<path fill="none" stroke="var(--rope-clip-shine)" stroke-width="2.600" d="M9 8 7.500 20"/>' +
  '<path fill="var(--rope-clip-bar)" d="M4 21.500h26q3 0 3 3.500t-3 3.500H4q-3 0-3-3.500t3-3.500Z"/>' +
  '<path fill="none" stroke-width="2.400" d="M12 22v6M17 22v6M22 22v6"/>' +
  "</svg>";
const NOTE_CRUMPLE_SVG =
  '<svg viewBox="0 0 64 64" stroke="var(--quiz-ink)" stroke-linejoin="round" stroke-linecap="round">' +
  '<path fill="var(--quiz-paper-slip)" stroke-width="4" d="M17 12l9-5 7 3 10-5 6 7 8 4-1 10 5 7-6 7 1 9-10 3-5 8-9-3-9 4-6-7-9-3 1-9-6-8 6-7-1-9Z"/>' +
  '<path fill="var(--rope-note-rule)" stroke="none" d="M55 41l1 8-10 3-5 8-9-3-9 4-5-6 13-1 9-7 9-1Z"/>' +
  '<path fill="none" stroke="var(--paper-muted)" stroke-width="2.600" d="M18 14l8 9-3 8M42 8l-7 9 3 9M10 34l9-1M50 21l-8 6 5 9M30 31l-5 9 5 8M40 41l-9 1M17 45l7 4M48 45l-6 6"/>' +
  "</svg>";

let _notesShownFor = null; // The filter value whose notes are on screen.
let _notesLoadSeq = 0;
let _noteDialogSeq = 0;
let _notesView = null;

function notesState() {
  if (!_notesView) {
    _notesView = {
      filterId: "",
      counts: null,
      waitSwing: false,
      swingNext: false,
      renderedCount: 0,
      listObserver: null,
      batchObserver: null,
      deleteTimer: null,
      triggerEl: null,
    };
  }
  return _notesView;
}

function clearNotesViewState() {
  if (!_notesView) return;
  clearTimeout(_notesView.deleteTimer);
  if (_notesView.listObserver) _notesView.listObserver.disconnect();
  if (_notesView.batchObserver) _notesView.batchObserver.disconnect();
}

function isReducedMotion() {
  return Boolean(window.FocusDeskMotion && FocusDeskMotion.calm());
}

function animateNoteEl(el, keyframes, options) {
  if (isReducedMotion() || !el || typeof el.animate !== "function") return null;
  return el.animate(keyframes, { easing: NOTE_EASE, fill: "backwards", ...options });
}

function subjectBookSvg(icon) {
  const raw = window.FocusDeckIcons ? FocusDeckIcons.subjectSvg(icon) : "";
  const inner = raw.replace(/^<svg[^>]*>|<\/svg>$/g, "");
  return (
    '<svg class="so-mon" viewBox="0 0 64 64" aria-hidden="true" stroke="var(--quiz-ink)" stroke-linejoin="round" stroke-linecap="round" fill="none">' +
    '<path stroke-width="5" fill="var(--c1)" d="M14 4h36q10 0 10 10v36q0 10-10 10H14Q4 60 4 50V14Q4 4 14 4Z"/>' +
    '<path stroke-width="5" fill="var(--c2)" d="M14 4h2v56h-2Q4 60 4 50V14Q4 4 14 4Z"/>' +
    `<g transform="translate(18.4 12.4) scale(.61)" stroke-width="7.5">${inner}</g>` +
    "</svg>"
  );
}

function noteSubjectColors() {
  return window.FocusDeskSubjectColor ? FocusDeskSubjectColor.assign(state.subjects || []) : {};
}

function noteSubjectPair(subjectId, colorMap) {
  return colorMap[subjectId] || ["var(--rail-exp-hi)", "var(--rope-clip-2)"];
}

function formatNoteDateLabel(note) {
  if (note.source_question_id) return "từ bài làm";
  const raw = note.updated_at || note.created_at || note.client_ts;
  if (!raw) return "";
  const iso = String(raw).includes("T") ? String(raw) : `${String(raw).replace(" ", "T")}Z`;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const [, month, day] = formatLocalDate(d).split("-").map(Number);
  return `${day}/${month}`;
}

function noteBoxMetrics(el) {
  const r = el.getBoundingClientRect();
  return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height };
}

function noteScaleTranslate(a, b) {
  return `translate(${a.x - b.x}px,${a.y - b.y}px) scale(${a.w / b.w},${a.h / b.h})`;
}

function swingSheetEl(slotEl, delay = 0, dir = 1) {
  const sheet = slotEl && slotEl.querySelector(".gc-to");
  animateNoteEl(
    sheet,
    [
      { transform: `translateY(-34px) rotate(${-9 * dir}deg)`, opacity: 0 },
      { transform: `rotate(${6 * dir}deg)`, opacity: 1, offset: 0.32 },
      { transform: `rotate(${-3.2 * dir}deg)`, offset: 0.56 },
      { transform: `rotate(${1.4 * dir}deg)`, offset: 0.78 },
      { transform: "none" },
    ],
    { duration: 980, delay, easing: "ease-in-out" }
  );
}

function swingAllSheets(listEl) {
  const st = notesState();
  st.waitSwing = false;
  st.swingNext = false;
  listEl.classList.remove("cho");
  if (isReducedMotion()) return;
  listEl.querySelectorAll(".gc-o").forEach((slotEl, k) => {
    swingSheetEl(slotEl, 40 + Math.min(k, 12) * 70, k % 2 ? -1 : 1);
  });
}

function ensureNotesListObserver(listEl) {
  const st = notesState();
  if (st.listObserver || typeof IntersectionObserver !== "function") return;
  st.listObserver = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (entry.isIntersecting && notesState().waitSwing && listEl.querySelector(".gc-o")) {
          swingAllSheets(listEl);
        }
      }
    },
    { threshold: 0.12 }
  );
  st.listObserver.observe(listEl);
}

function notesPageOpened() {
  const st = notesState();
  const listEl = document.getElementById("notesList");
  const jumpBtn = document.getElementById("gcJumpBtn");
  if (isReducedMotion()) {
    st.waitSwing = false;
    st.swingNext = false;
    if (listEl) listEl.classList.remove("cho");
    return;
  }
  st.waitSwing = true;
  if (listEl) {
    listEl.classList.add("cho");
    ensureNotesListObserver(listEl);
  }
  animateNoteEl(
    jumpBtn,
    [
      { transform: "translateY(-60px) rotate(-14deg)", opacity: 0 },
      { transform: "rotate(9deg)", opacity: 1, offset: 0.4 },
      { transform: "rotate(-4deg)", opacity: 1, offset: 0.7 },
      { transform: "none", opacity: 1 },
    ],
    { duration: 800, delay: 180, easing: "ease-in-out" }
  );
}

function updateNoteCounts(notes, subjId) {
  const st = notesState();
  const list = Array.isArray(notes) ? notes : [];
  if (!subjId) {
    const bySubject = {};
    for (const n of list) {
      const sid = String(n.subject_id);
      bySubject[sid] = (bySubject[sid] || 0) + 1;
    }
    st.counts = { total: list.length, bySubject };
  } else {
    if (!st.counts) {
      const bySubject = {};
      if (Array.isArray(state.progress?.subjects)) {
        for (const s of state.progress.subjects) {
          bySubject[String(s.id)] = Number(s.note_count) || 0;
        }
      }
      st.counts = { total: 0, bySubject };
    }
    st.counts.bySubject[String(subjId)] = list.length;
    st.counts.total = Object.values(st.counts.bySubject).reduce((sum, n) => sum + n, 0);
  }
  const jumpCountEl = document.getElementById("gcSo");
  if (jumpCountEl) jumpCountEl.textContent = String(st.counts.total);
}

function renderNoteFilterChips(notes = []) {
  const locEl = document.getElementById("gcLoc");
  if (!locEl) return;
  const st = notesState();
  const activeElement = document.activeElement;
  const keepFocus = locEl.contains(activeElement);
  const colorMap = noteSubjectColors();

  // Merge state.subjects with any subject seen in notes so chips always reflect available subjects.
  const subjects = [];
  const seen = new Set();
  for (const s of state.subjects || []) {
    const sid = String(s.id);
    if (seen.has(sid)) continue;
    seen.add(sid);
    subjects.push({ id: s.id, sid, name: s.name || "", icon: s.icon || "" });
  }
  for (const n of notes || []) {
    const sid = String(n.subject_id);
    if (!sid || sid === "undefined" || seen.has(sid)) continue;
    seen.add(sid);
    subjects.push({ id: n.subject_id, sid, name: n.subject_name || "", icon: n.subject_icon || "" });
  }

  if (st.filterId && subjects.length > 0 && !seen.has(st.filterId)) {
    st.filterId = "";
  }

  const counts = st.counts || { total: (notes || []).length, bySubject: {} };
  if (!st.counts) {
    for (const n of notes || []) {
      const sid = String(n.subject_id);
      counts.bySubject[sid] = (counts.bySubject[sid] || 0) + 1;
    }
  }

  const items = [{ sid: "", name: "Tất cả", icon: "", count: counts.total }];
  for (const s of subjects) {
    const count = Object.prototype.hasOwnProperty.call(counts.bySubject, s.sid) ? counts.bySubject[s.sid] : 0;
    items.push({ ...s, count });
  }

  const frag = document.createDocumentFragment();
  for (const item of items) {
    const isSelected = st.filterId === item.sid;
    const isLit = !st.filterId || isSelected;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.dataset.subjectId = item.sid;
    btn.className = `${isSelected ? "on " : ""}${isLit ? "sang" : ""}`.trim();
    btn.setAttribute("aria-pressed", String(isSelected));
    if (item.sid) {
      const [c1, c2] = noteSubjectPair(item.id, colorMap);
      btn.style.setProperty("--c1", c1);
      btn.style.setProperty("--c2", c2);
      btn.innerHTML = `${subjectBookSvg(item.icon)}<span></span><em></em>`;
    } else {
      btn.innerHTML = "<span></span><em></em>";
    }
    btn.querySelector("span").textContent = item.name;
    btn.querySelector("em").textContent = String(item.count);
    btn.onclick = () => {
      const cur = notesState();
      cur.filterId = item.sid;
      cur.swingNext = true;
      cur.waitSwing = false;
      loadNotes();
    };
    frag.appendChild(btn);
  }
  locEl.replaceChildren(frag);
  if (keepFocus) {
    const target = locEl.querySelector(`button[data-subject-id="${CSS.escape(st.filterId)}"]`);
    if (target) target.focus({ preventScroll: true });
  }
}

function createNewNoteSheet(isEmpty) {
  const slot = document.createElement("div");
  slot.className = "gc-o gc-moi";
  slot.innerHTML =
    `<button type="button" class="gc-to" style="--g:-1deg">` +
    `<span class="gc-kep" aria-hidden="true">${NOTE_CLIP_SVG}</span>` +
    '<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="6" stroke-linecap="round" aria-hidden="true">' +
    '<path d="M32 13q-1.500 19 .5 38M13 32.500q19-1.500 38-.5"/>' +
    "</svg>" +
    "<span>Ghi chú mới</span>" +
    "<small></small>" +
    "</button>";
  slot.querySelector("small").textContent = isEmpty
    ? "Gặp câu hay, bấm “Lưu vào ghi chú” ngay lúc làm bài cũng được."
    : "";
  slot.querySelector(".gc-to").onclick = (e) => openNoteModal(null, e.currentTarget);
  return slot;
}

function createNoteSheet(note, idx, colorMap) {
  const [c1, c2] = noteSubjectPair(note.subject_id, colorMap);
  const subj = (state.subjects || []).find((s) => s.id === note.subject_id);
  const subjectName = note.subject_name || subj?.name || "";
  const subjectIcon = note.subject_icon || subj?.icon || "";

  const slot = document.createElement("div");
  slot.className = "gc-o";
  slot.dataset.noteId = String(note.id);
  slot.style.setProperty("--c1", c1);
  slot.style.setProperty("--c2", c2);
  slot.innerHTML =
    '<button type="button" class="gc-to">' +
    `<span class="gc-kep" aria-hidden="true">${NOTE_CLIP_SVG}</span>` +
    "<b></b>" +
    '<span class="gc-chu"></span>' +
    `<span class="gc-chan"><i>${subjectBookSvg(subjectIcon)}<u></u></i><em></em></span>` +
    "</button>";

  const btn = slot.querySelector(".gc-to");
  btn.style.setProperty("--g", `${NOTE_SWING_ANGLES[idx % NOTE_SWING_ANGLES.length]}deg`);
  slot.querySelector("b").textContent = note.title || "";
  slot.querySelector(".gc-chu").textContent = note.content_md || "";
  slot.querySelector(".gc-chan u").textContent = subjectName;
  slot.querySelector(".gc-chan em").textContent = formatNoteDateLabel(note);
  btn.onclick = () => openNoteModal(note.id, btn);
  btn.onpointerenter = (e) => {
    if (e.pointerType === "mouse") {
      animateNoteEl(
        btn,
        [{ transform: "none" }, { transform: "rotate(2.600deg)" }, { transform: "rotate(-1.800deg)" }, { transform: "none" }],
        { duration: 620, easing: "ease-in-out" }
      );
    }
  };
  return slot;
}

function appendNotesBatch(listEl, notes, count, animateBatch = false) {
  const st = notesState();
  const colorMap = noteSubjectColors();
  const start = st.renderedCount;
  const end = Math.min(notes.length, start + count);
  if (end <= start) return;

  const sentinel = listEl.querySelector(".gc-sentinel");
  const frag = document.createDocumentFragment();
  const added = [];
  for (let i = start; i < end; i++) {
    const slot = createNoteSheet(notes[i], i, colorMap);
    added.push(slot);
    frag.appendChild(slot);
  }
  st.renderedCount = end;
  if (sentinel) listEl.insertBefore(frag, sentinel);
  else listEl.appendChild(frag);

  if (animateBatch && !isReducedMotion()) {
    added.forEach((slot, k) => swingSheetEl(slot, 30 + Math.min(k, 8) * 45, k % 2 ? -1 : 1));
  }
  if (end >= notes.length && sentinel) {
    if (st.batchObserver) {
      st.batchObserver.disconnect();
      st.batchObserver = null;
    }
    sentinel.remove();
  }
}

function setupNotesBatchObserver(listEl, notes) {
  const st = notesState();
  if (st.batchObserver) {
    st.batchObserver.disconnect();
    st.batchObserver = null;
  }
  if (st.renderedCount >= notes.length || typeof IntersectionObserver !== "function") return;
  const sentinel = document.createElement("div");
  sentinel.className = "gc-sentinel";
  sentinel.setAttribute("aria-hidden", "true");
  listEl.appendChild(sentinel);
  st.batchObserver = new IntersectionObserver(
    (entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        appendNotesBatch(listEl, window._cachedNotes || [], NOTES_BATCH_SIZE, true);
      }
    },
    { rootMargin: "320px 0px" }
  );
  st.batchObserver.observe(sentinel);
}

function renderNotesList(notes, listEl) {
  const st = notesState();
  st.filterId = st.filterId || "";
  _notesShownFor = st.filterId;
  const items = Array.isArray(notes) ? notes : [];
  window._cachedNotes = items;

  if (st.batchObserver) {
    st.batchObserver.disconnect();
    st.batchObserver = null;
  }
  st.renderedCount = 0;

  const newSheet = createNewNoteSheet(items.length === 0);
  listEl.replaceChildren(newSheet);
  appendNotesBatch(listEl, items, NOTES_BATCH_SIZE, false);
  setupNotesBatchObserver(listEl, items);

  if (isReducedMotion()) {
    st.waitSwing = false;
    st.swingNext = false;
    listEl.classList.remove("cho");
    return;
  }

  if (st.swingNext) {
    swingAllSheets(listEl);
    return;
  }

  if (st.waitSwing) {
    const page = document.getElementById("page-notes");
    const rect = listEl.getBoundingClientRect();
    const visible = Boolean(page && page.classList.contains("active") && rect.top < window.innerHeight * 0.92 && rect.bottom > 0);
    if (visible) swingAllSheets(listEl);
    else {
      listEl.classList.add("cho");
      ensureNotesListObserver(listEl);
    }
  } else {
    listEl.classList.remove("cho");
  }
}

async function loadNotes() {
  const st = notesState();
  const subjId = st.filterId || "";
  const listEl = document.getElementById("notesList");
  const reqId = ++_notesLoadSeq;
  const snap = FocusDeskSession.snapshot(
    () => (notesState().filterId || "") === subjId && _notesLoadSeq === reqId
  );
  if (_notesShownFor !== subjId) {
    _notesShownFor = subjId;
    window._cachedNotes = [];
    listEl.innerHTML = "";
  }
  renderNoteFilterChips(window._cachedNotes || []);

  // 1. Đọc từ IndexedDB trước (Offline-first)
  const cached = window.FocusDeckDB
    ? await FocusDeckDB.getNotes(subjId ? parseInt(subjId, 10) : null).catch(() => [])
    : [];
  FocusDeskSession.commitIfCurrent(snap, () => {
    // Without notes on this device, still take away those of the subject shown before.
    if (cached.length > 0 || !listEl.querySelector(".gc-o:not(.gc-moi)")) {
      updateNoteCounts(cached, subjId);
      renderNoteFilterChips(cached);
      renderNotesList(cached, listEl);
    }
  });

  if (!FocusDeskSession.isCurrent(snap)) return;

  // 2. Fetch fresh notes từ API
  try {
    const url = subjId ? `/api/notes?subject_id=${subjId}` : "/api/notes";
    const waiting = await FocusDeckDB.getPendingSyncEvents(snap.user).catch(() => []);
    const list = await api(url, {}, snap);
    if (!FocusDeskSession.isCurrent(snap)) return;
    const notes = await FocusDeckDB.takeNotes(list, waiting, snap.owner).catch(() => list);
    FocusDeskSession.commitIfCurrent(snap, () => {
      updateNoteCounts(notes, subjId);
      renderNoteFilterChips(notes);
      renderNotesList(notes, listEl);
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (!window._cachedNotes || window._cachedNotes.length === 0) {
        showToast(err.message);
      }
    });
  }
}

function shownNote(noteId) {
  return (window._cachedNotes || []).find((n) => n.id === noteId);
}

function handleModalExportNote() {
  const shownId = Number(document.getElementById("noteEditId")?.value);
  if (!shownId) return;
  const title = document.getElementById("noteTitleInput")?.value?.trim() || shownNote(shownId)?.title || "";
  exportNoteMarkdown(shownId, title);
}

async function exportNoteMarkdown(shownId, noteTitle) {
  const snap = FocusDeskSession.snapshot();
  try {
    const noteId = await FocusDeckDB.currentNoteId(shownId, shownNote(shownId)?.client_id);
    const token = snap.token;
    if (localStorage.getItem("auth_token") !== token) {
      throw Object.assign(new Error("Tài khoản đã thay đổi."), { code: "SESSION_CHANGED" });
    }
    const headers = {};
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(`/api/notes/${noteId}/export`, { headers });
    if (!FocusDeskSession.isCurrent(snap)) return;
    if (!res.ok) {
      let detail = `Lỗi ${res.status}`;
      try {
        const err = await res.json();
        if (err.detail) detail = typeof err.detail === "string" ? err.detail : (err.detail.detail || detail);
      } catch (_) {}
      throw new Error(detail);
    }
    const blob = await res.blob();
    FocusDeskSession.commitIfCurrent(snap, () => {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      const safeName = (noteTitle || `note_${noteId}`).replace(/[^a-zA-Z0-9_\u00C0-\u024F\u1EA0-\u1EF9 -]/g, "_");
      a.download = `${safeName}.md`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      showToast("Đã tải xuống ghi chú .md thành công!");
    });
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => showToast("Tải note thất bại: " + err.message));
  }
}

function resetNoteDeleteConfirm() {
  const st = notesState();
  clearTimeout(st.deleteTimer);
  st.deleteTimer = null;
  const delBtn = document.getElementById("gcXoa");
  if (delBtn) {
    delBtn.classList.remove("chac");
    delBtn.textContent = "Xoá";
  }
}

function handleModalDeleteNote() {
  const btn = document.getElementById("gcXoa");
  if (!btn) return;
  if (!btn.classList.contains("chac")) {
    btn.classList.add("chac");
    btn.textContent = "Bấm lần nữa để xoá";
    const st = notesState();
    clearTimeout(st.deleteTimer);
    st.deleteTimer = setTimeout(() => {
      btn.classList.remove("chac");
      btn.textContent = "Xoá";
    }, 3000);
    return;
  }
  const shownId = Number(document.getElementById("noteEditId")?.value);
  resetNoteDeleteConfirm();
  if (shownId) handleDeleteNote(shownId);
}

function beforeCloseNoteModal() {
  resetNoteDeleteConfirm();
  const st = notesState();
  const triggerEl = st.triggerEl;
  st.triggerEl = null;
  if (!triggerEl || !triggerEl.isConnected || isReducedMotion()) return;
  const page = document.getElementById("page-notes");
  if (!page || !page.classList.contains("active")) return;
  const modal = document.getElementById("noteModal");
  const card = modal && modal.querySelector(".modal-card");
  if (!modal || modal.classList.contains("hidden") || !card) return;
  const fromRect = card.getBoundingClientRect();
  const toRect = triggerEl.getBoundingClientRect();
  if (fromRect.width <= 0 || toRect.width <= 0) return;

  document.querySelectorAll(".gc-fly-back").forEach((el) => el.remove());
  const ghost = card.cloneNode(true);
  ghost.removeAttribute("id");
  ghost.querySelectorAll("[id]").forEach((el) => el.removeAttribute("id"));
  ghost.setAttribute("aria-hidden", "true");
  ghost.classList.add("gc-fly-back");
  ghost.style.position = "fixed";
  ghost.style.left = `${fromRect.left}px`;
  ghost.style.top = `${fromRect.top}px`;
  ghost.style.width = `${fromRect.width}px`;
  ghost.style.height = `${fromRect.height}px`;
  ghost.style.margin = "0";
  ghost.style.zIndex = "105";
  ghost.style.pointerEvents = "none";
  ghost.style.animation = "none";
  document.body.appendChild(ghost);

  const fromBox = { x: fromRect.left + fromRect.width / 2, y: fromRect.top + fromRect.height / 2, w: fromRect.width, h: fromRect.height };
  const toBox = { x: toRect.left + toRect.width / 2, y: toRect.top + toRect.height / 2, w: toRect.width, h: toRect.height };
  const anim = ghost.animate(
    [
      { transform: "none", opacity: 1 },
      { transform: noteScaleTranslate(toBox, fromBox), opacity: 0.25 },
    ],
    { duration: 220, easing: NOTE_EASE }
  );
  anim.onfinish = () => ghost.remove();
  anim.oncancel = () => ghost.remove();
}

function openNoteModal(noteId = null, triggerEl = null) {
  // Already open: a button behind it, reached with the keyboard, must not empty the note being written.
  if (!document.getElementById("noteModal").classList.contains("hidden")) return;
  if (!state.subjects.length) {
    showToast("Hãy tạo ít nhất 1 môn học trước khi viết Note.");
    return;
  }
  _noteDialogSeq += 1;
  const st = notesState();
  const originEl = triggerEl || (document.activeElement && document.activeElement.closest ? document.activeElement.closest("#notesList .gc-to") : null);
  st.triggerEl = originEl;

  syncSubjectDropdowns();
  document.getElementById("noteSubjectSelect").selectedIndex = 0;
  const n = noteId ? shownNote(noteId) : null;
  const isSaved = Boolean(noteId && n);
  document.getElementById("noteEditId").value = noteId || "";
  document.getElementById("noteEditId").dataset.clientId = n?.client_id || "";
  if (noteId) {
    if (n) {
      document.getElementById("noteModalTitle").textContent = "Sửa ghi chú";
      document.getElementById("noteSubjectSelect").value = n.subject_id;
      document.getElementById("noteTitleInput").value = n.title;
      document.getElementById("noteContentInput").value = n.content_md;
    }
  } else {
    document.getElementById("noteModalTitle").textContent = "Ghi chú mới";
    document.getElementById("noteTitleInput").value = "";
    document.getElementById("noteContentInput").value = "";
    const defaultSubjectId = st.filterId || state.activeSubjectId;
    if (defaultSubjectId) {
      document.getElementById("noteSubjectSelect").value = defaultSubjectId;
    }
  }

  const delBtn = document.getElementById("gcXoa");
  const dlBtn = document.getElementById("gcTai");
  const cancelBtn = document.getElementById("gcHuy");
  if (delBtn) delBtn.hidden = !isSaved;
  if (dlBtn) dlBtn.hidden = !isSaved;
  if (cancelBtn) cancelBtn.hidden = isSaved;
  resetNoteDeleteConfirm();

  openModal("noteModal");
  if (originEl && originEl.isConnected && !isReducedMotion()) {
    const card = document.querySelector("#noteModal .modal-card");
    if (card) {
      const fromBox = noteBoxMetrics(originEl);
      const toBox = noteBoxMetrics(card);
      if (fromBox.w > 0 && toBox.w > 0) {
        card.getAnimations().forEach((a) => a.cancel());
        card.animate(
          [{ transform: noteScaleTranslate(fromBox, toBox), opacity: 0.5 }, { transform: "none", opacity: 1 }],
          { duration: 280, easing: NOTE_EASE }
        );
      }
    }
  }
}

function handleSaveNote(e) {
  return FocusDeskSession.keep(saveNote(e));
}

async function saveNote(e) {
  e.preventDefault();
  const snap = FocusDeskSession.snapshot();
  const dialog = _noteDialogSeq;
  const editEl = document.getElementById("noteEditId");
  const shownId = Number(editEl.value);
  const payload = {
    subject_id: Number(document.getElementById("noteSubjectSelect").value),
    title: document.getElementById("noteTitleInput").value,
    content_md: document.getElementById("noteContentInput").value,
  };

  const clientTs = new Date().toISOString();
  const clientId = editEl.dataset.clientId || (window.FocusDeckDB ? FocusDeckDB.uuid() : "note-" + Date.now());
  const cachedSourceQuestionId = shownNote(shownId)?.source_question_id || null;
  // No check of the account here: what the person wrote is queued for them even after a change.
  const editId = shownId ? await FocusDeckDB.currentNoteId(shownId, editEl.dataset.clientId) : null;

  let savedNote = null;
  let toastMsg = null;
  let toastDuration = 3000;
  try {
    if (editId) {
      savedNote = await api(`/api/notes/${editId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: payload.title, content_md: payload.content_md }),
      }, snap);
      toastMsg = "Đã cập nhật Note!";
    } else {
      savedNote = await api("/api/notes", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, client_id: clientId }),
      }, snap);
      toastMsg = "Đã lưu Note mới!";
    }
  } catch (err) {
    if (FocusDeskDesktop.on) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        editEl.dataset.clientId = clientId; // The same note when it is sent again.
        showToast("Chưa lưu được ghi chú. Hãy thử lại.", 4500);
      });
      return;
    }
    savedNote = {
      id: editId || Date.now(),
      subject_id: payload.subject_id,
      title: payload.title,
      content_md: payload.content_md,
      client_id: clientId,
      client_ts: clientTs,
      created_at: clientTs,
      updated_at: clientTs,
    };
    toastMsg = "Server không truy cập được — đã lưu ghi chú cục bộ!";
    toastDuration = 3500;
  }

  if (window.FocusDeckDB && savedNote) {
    savedNote.client_id = savedNote.client_id || clientId;
    savedNote.client_ts = savedNote.client_ts || clientTs;
    await FocusDeckDB.saveNotes([savedNote], snap.owner).catch(() => {});

    // Enqueue sync event note_upsert
    const eventId = FocusDeckDB.uuid();
    await FocusDeckDB.enqueueSyncEvent("note_upsert", {
      id: savedNote.id,
      client_id: savedNote.client_id,
      subject_id: savedNote.subject_id,
      title: savedNote.title,
      content_md: savedNote.content_md,
      source_question_id: savedNote.source_question_id || cachedSourceQuestionId || null,
    }, clientTs, eventId, snap.user).catch(() => {});

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (window.FocusDeckSync) {
        FocusDeckSync.sync().catch(() => {});
      }
    });
  }
  if (!FocusDeskSession.commitIfCurrent(snap, () => {
    const st = notesState();
    st.triggerEl = null;
    if (savedNote && st.filterId && String(savedNote.subject_id) !== st.filterId) {
      st.filterId = "";
    }
    if (toastMsg) showToast(toastMsg, toastDuration);
    if (_noteDialogSeq === dialog) closeModal("noteModal");
  })) return;
  await Promise.all([loadNotes(), loadProgress()]);
  if (savedNote) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      const slot = document.querySelector(`#notesList .gc-o[data-note-id="${savedNote.id}"]`);
      if (slot && !isReducedMotion()) {
        slot.scrollIntoView({ block: "nearest", behavior: "smooth" });
        swingSheetEl(slot, 60);
        animateNoteEl(
          slot.querySelector(".gc-kep"),
          [{ transform: "translateY(-16px) scale(1.5)" }, { transform: "none" }],
          { duration: 220, delay: 260, easing: NOTE_POP }
        );
      }
    });
  }
}

function playDeletedSheetCrumple(sheetEl, rect) {
  if (isReducedMotion() || !sheetEl || !rect || rect.width <= 0) return;
  const ghost = sheetEl.cloneNode(true);
  ghost.classList.add("gc-fly-back");
  ghost.style.position = "fixed";
  ghost.style.left = `${rect.left}px`;
  ghost.style.top = `${rect.top}px`;
  ghost.style.width = `${rect.width}px`;
  ghost.style.height = `${rect.height}px`;
  ghost.style.margin = "0";
  ghost.style.zIndex = "94";
  ghost.style.pointerEvents = "none";
  document.body.appendChild(ghost);

  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const anim = ghost.animate(
    [
      { transform: "none", opacity: 1 },
      { transform: "scale(.82,.66) rotate(7deg)", offset: 0.35 },
      { transform: "scale(.6,.52) rotate(-9deg)", offset: 0.7 },
      { transform: "scale(.36,.36) rotate(12deg)", opacity: 0.85 },
    ],
    { duration: 280, easing: "ease-in" }
  );
  anim.onfinish = () => {
    ghost.remove();
    const ball = document.createElement("div");
    ball.className = "gc-bong";
    ball.style.left = `${cx}px`;
    ball.style.top = `${cy}px`;
    ball.innerHTML = NOTE_CRUMPLE_SVG;
    document.body.appendChild(ball);
    ball.animate(
      [
        { transform: "scale(.9)" },
        { transform: "translate(26px,-54px) scale(1.12) rotate(70deg)", offset: 0.3, easing: "ease-in" },
        { transform: `translate(90px,${window.innerHeight - cy + 120}px) rotate(420deg)` },
      ],
      { duration: 640, easing: "ease-out" }
    ).onfinish = () => ball.remove();
  };
  anim.oncancel = () => ghost.remove();
}

function handleDeleteNote(noteId) {
  return FocusDeskSession.keep(deleteNote(noteId));
}

/** Asked for twice already, see handleModalDeleteNote. */
async function deleteNote(shownId) {
  const snap = FocusDeskSession.snapshot();
  notesState().triggerEl = null;
  const modal = document.getElementById("noteModal");
  if (modal && !modal.classList.contains("hidden")) {
    closeModal("noteModal");
  }
  const note = shownNote(shownId);
  const noteId = await FocusDeckDB.currentNoteId(shownId, note?.client_id);
  try {
    await api(`/api/notes/${noteId}`, { method: "DELETE" }, snap);
  } catch (err) {
    if (FocusDeskDesktop.on) {
      FocusDeskSession.commitIfCurrent(snap, () => showToast("Chưa xóa được ghi chú. Hãy thử lại.", 4500));
      return;
    }
    console.warn("Lỗi gọi DELETE server, tiếp tục lưu sự kiện xóa:", err);
  }

  if (window.FocusDeckDB) {
    await FocusDeckDB.delete("notes", noteId, snap.owner).catch(() => {});
    const eventId = FocusDeckDB.uuid();
    await FocusDeckDB.enqueueSyncEvent("note_delete", {
      id: noteId,
      client_id: note ? note.client_id : null,
    }, new Date().toISOString(), eventId, snap.user).catch(() => {});

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (window.FocusDeckSync) {
        FocusDeckSync.sync().catch(() => {});
      }
    });
  }

  // Without a server no new list comes: take the sheet away here.
  if (!FocusDeskSession.commitIfCurrent(snap, () => {
    const listEl = document.getElementById("notesList");
    const calm = isReducedMotion();
    const deletedSlot = listEl.querySelector(`.gc-o[data-note-id="${shownId}"]`);
    const deletedSheet = deletedSlot && deletedSlot.querySelector(".gc-to");
    const deletedRect = !calm && deletedSheet ? deletedSheet.getBoundingClientRect() : null;
    const wasPositions = !calm
      ? new Map(
          Array.from(listEl.querySelectorAll(".gc-o[data-note-id]"), (el) => [el.dataset.noteId, noteBoxMetrics(el)])
        )
      : null;

    const remaining = (window._cachedNotes || []).filter((n) => n.id !== shownId);
    updateNoteCounts(remaining, notesState().filterId);
    renderNoteFilterChips(remaining);
    renderNotesList(remaining, listEl);

    if (!calm) {
      playDeletedSheetCrumple(deletedSheet, deletedRect);
      if (wasPositions) {
        listEl.querySelectorAll(".gc-o[data-note-id]").forEach((el) => {
          const prev = wasPositions.get(el.dataset.noteId);
          const next = noteBoxMetrics(el);
          if (prev && (prev.x !== next.x || prev.y !== next.y)) {
            animateNoteEl(el, [{ transform: `translate(${prev.x - next.x}px,${prev.y - next.y}px)` }, { transform: "none" }], {
              duration: 300,
            });
          }
        });
      }
    }
  })) return;
  await Promise.all([loadNotes(), loadProgress()]);
  FocusDeskSession.commitIfCurrent(snap, () => {
    showToast("Đã xóa Note.");
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const jumpBtn = document.getElementById("gcJumpBtn");
  if (jumpBtn) {
    jumpBtn.onclick = () => {
      const head = document.querySelector(".gc-dau");
      if (head) head.scrollIntoView({ block: "start", behavior: isReducedMotion() ? "auto" : "smooth" });
    };
    jumpBtn.onpointerenter = (e) => {
      if (e.pointerType === "mouse") {
        animateNoteEl(
          jumpBtn,
          [{ transform: "none" }, { transform: "rotate(5deg)" }, { transform: "rotate(-3deg)" }, { transform: "none" }],
          { duration: 560, easing: "ease-in-out" }
        );
      }
    };
  }
  if (typeof window.closeModal === "function") {
    const baseCloseModal = window.closeModal;
    window.closeModal = function (id) {
      if (id === "noteModal") beforeCloseNoteModal();
      return baseCloseModal.apply(this, arguments);
    };
  }
});
