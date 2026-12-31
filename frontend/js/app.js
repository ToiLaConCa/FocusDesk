// ==========================================
// FocusDesk SPA Client (user-0 PWA)
// ==========================================

// Everything of an account and of what is on screen. A sign-out goes back to exactly this.
function freshState() {
  return {
    bootstrap: null,
    progress: null,
    game: null,
    subjects: [],
    subjectChapters: {},
    activeSubjectId: null,
    detailSubjectId: null,
    detailChapterFilter: "",
    selectedEmoji: "📘",
    selectedColor: "#ffb454",
    authToken: null,
    authUser: null,
    today_mood: null,
    dailyPlan: null,
    serverHasAccount: null,
    _pendingStartSubjectId: null,
    _moodSkippedOn: null,
    arena: StudySession.create({ subjectId: null, sessionId: null, seedRow: null, questions: [], mode: null }),
  };
}

const state = freshState();
state.authToken = localStorage.getItem("auth_token") || null;

try {
  state.authUser = JSON.parse(localStorage.getItem("auth_user") || "null");
} catch (_) {
  state.authUser = null;
}

const VALID_MOODS = new Set(["tired", "normal", "hyped"]);
const MOOD_STORAGE_KEY = "today_mood";
const MOOD_META_STORAGE_KEY = "today_mood_meta";

function getAuthenticatedUserKey() {
  if (!localStorage.getItem("auth_token") && !state.authToken) return null;
  if (state.authUser && (state.authUser.id || state.authUser.username)) {
    return String(state.authUser.id || state.authUser.username);
  }
  try {
    const stored = JSON.parse(localStorage.getItem("auth_user") || "null");
    if (stored && (stored.id || stored.username)) {
      return String(stored.id || stored.username);
    }
  } catch (_) {}
  return null;
}

function getMoodUserKey() {
  return getAuthenticatedUserKey();
}

function clearPersistedMood() {
  localStorage.removeItem(MOOD_STORAGE_KEY);
  localStorage.removeItem(MOOD_META_STORAGE_KEY);
}

function persistMood(mood, userKey = getAuthenticatedUserKey()) {
  if (!VALID_MOODS.has(mood)) {
    clearPersistedMood();
    return null;
  }
  const todayStr = localToday();
  localStorage.setItem(MOOD_STORAGE_KEY, mood);
  if (userKey) {
    localStorage.setItem(
      MOOD_META_STORAGE_KEY,
      JSON.stringify({ mood, date: todayStr, user: userKey })
    );
  } else {
    localStorage.removeItem(MOOD_META_STORAGE_KEY);
  }
  return mood;
}

function readPersistedMood(userKey = getAuthenticatedUserKey()) {
  const mood = localStorage.getItem(MOOD_STORAGE_KEY);
  if (!VALID_MOODS.has(mood) || !userKey) return null;
  try {
    const meta = JSON.parse(localStorage.getItem(MOOD_META_STORAGE_KEY) || "null");
    if (!meta || meta.mood !== mood) return null;
    if (meta.date !== localToday()) return null;
    if (meta.user !== userKey) return null;
    return mood;
  } catch (_) {
    return null;
  }
}

function isBootstrapForCurrentDayAndUser(boot) {
  if (!boot || !boot.user_id) return false;
  const userKey = getAuthenticatedUserKey();
  if (!userKey) return false;
  if (String(boot.user_id) !== userKey) return false;
  if (boot.today && boot.today !== localToday()) return false;
  return true;
}

function isBootstrapForAuthenticatedUser(boot, userKey = getAuthenticatedUserKey()) {
  return Boolean(userKey && boot && boot.user_id && String(boot.user_id) === userKey);
}

function restoreOfflineMood(cachedBoot) {
  const userKey = getAuthenticatedUserKey();
  state.today_mood = readPersistedMood(userKey);
  if (!state.today_mood && isBootstrapForCurrentDayAndUser(cachedBoot) && VALID_MOODS.has(cachedBoot.today_mood)) {
    state.today_mood = persistMood(cachedBoot.today_mood, userKey);
  }
}

function resetInMemoryUserState({ clearAuth = false } = {}) {
  if (clearAuth) {
    localStorage.removeItem("auth_token");
    localStorage.removeItem("auth_user");
  }
  clearPersistedMood();
  const { authToken, authUser } = state;
  for (const key of Object.keys(state)) delete state[key];
  Object.assign(state, freshState(), clearAuth ? {} : { authToken, authUser });
  if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
  if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
  _cachedAskConfidence = null;
  _lastRenderedArenaCard = null;
  const comboEl = document.getElementById("arenaCombo");
  if (comboEl && comboEl._moodTimer) {
    clearTimeout(comboEl._moodTimer);
    comboEl._moodTimer = null;
  }
  const studyModal = document.getElementById("studyModal");
  if (studyModal && !studyModal.classList.contains("hidden")) closeModal("studyModal");
  activeUploadJobs = {};
  if (typeof uploadPollingTimer !== "undefined" && uploadPollingTimer) {
    clearInterval(uploadPollingTimer);
    uploadPollingTimer = null;
  }
  window._cachedNotes = [];
  _notesShownFor = null;
  if (typeof clearNotesViewState === "function") clearNotesViewState();
  _notesView = null;
  _homeEntered = false;
  _homeDrawn = null;
  _progressDrawn = null;
  _progressSelectedSubjectId = null;
  if (window.FocusDeskFlame) FocusDeskFlame.reset();
  clearAccountScreens();
  if (window.FocusDeckSync && typeof FocusDeckSync.resetUserState === "function") {
    FocusDeckSync.resetUserState();
  }
}

// Filled only with data of the signed-in account. Kept as the page came, to go back to at sign-out.
const ACCOUNT_CONTENT = [
  "pathSubjectPills", "pathContent", "pathActiveSubjectIcon", "pathActiveSubjectName",
  "practiceHint", "notesList", "gcLoc", "gcSo", "activityHeatmap", "subjectProgressList",
  "progressFireBtn", "progressStreakDays", "progressTodayTitle", "progressTodaySegs", "progressTodaySub",
  "progressChapterChips", "progressRadarWrap", "progressDue7d", "progressAccuracy7d", "progressOftenWrong",
  "topReviewed", "sidebarReviewed", "mobileReviewed",
  "accountDeviceList", "accountUsername", "accountUserId", "usageStorageText",
  "usageSubjectsCount", "usageDocsCount", "usageQuestionsCount",
  "arenaBody", "arenaSegs", "arenaCombo", "arenaXp", "arenaLive", "detailIcon", "detailName", "detailDesc", "detailUploadWarnings",
  "detailUploadJobs", "detailDocList", "detailChapterSelect", "detailQuestionSummary", "detailQuestionGroups",
].map((id) => document.getElementById(id)).filter(Boolean).map((el) => [el, el.innerHTML, el.className, el.getAttribute("aria-label")]);

// Disabled while a request runs. At sign-out they are free again; the request that ends later leaves them alone.
const REQUEST_BUTTONS = ["uploadDocBtn", "createSubjectSubmitBtn", "accountChangePwdBtn", "claimPrimarySubmitBtn"]
  .map((id) => document.getElementById(id)).filter(Boolean).map((el) => [el, el.innerHTML]);

function releaseButton(id, snap) {
  if (snap && !FocusDeskSession.isCurrent(snap)) return;
  for (const [el, html] of REQUEST_BUTTONS) {
    if (id && el.id !== id) continue;
    el.disabled = false;
    el.innerHTML = html;
  }
}

function clearAccountScreens() {
  releaseButton();
  document.querySelectorAll(".modal-backdrop:not(.hidden):not(#authModal)").forEach((el) => closeModal(el.id));
  for (const [el, html, className, label] of ACCOUNT_CONTENT) {
    el.innerHTML = html;
    el.className = className;
    if (label !== null) el.setAttribute("aria-label", label);
  }
  leavePathOfAccount(); if (window.FocusDeskBossUI) FocusDeskBossUI.leaveAccount();
  document.querySelectorAll("form").forEach((form) => {
    if (!form.closest("#authModal")) form.reset();
  });
  ["detailFileUpload", "subjectSearchInput", "subjectFilterSelect", "claimPrimaryPasswordInput"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.value = el.tagName === "SELECT" ? el.options[0].value : "";
  });
  const detailCard = document.querySelector("#subjectDetailModal .modal-card");
  if (detailCard) ["--c1", "--c2"].forEach((p) => detailCard.style.removeProperty(p));
  if (window.FocusDeskFileDrop) FocusDeskFileDrop.refresh();
  const claimFeedback = document.getElementById("claimPrimaryFeedback");
  if (claimFeedback) {
    claimFeedback.textContent = "";
    claimFeedback.classList.add("hidden");
  }
  document.getElementById("toast")?.classList.add("hidden");
  showPage("home");
}

function renderAccountScreens() {
  renderTopbar();
  renderHomeGrid();
  syncSubjectDropdowns();
  if (window.FocusDeskDeviceRole) {
    window.FocusDeskDeviceRole.renderProfileCard();
    window.FocusDeskDeviceRole.updateWaitingAnswersNotice().catch(() => {});
  }
}

async function clearPerUserCacheAndState(opts = {}) {
  resetInMemoryUserState(opts);
  if (window.FocusDeckDB) await FocusDeckDB.clearUserCache().catch(() => {});
  renderAccountScreens();
}

state.today_mood = readPersistedMood(getAuthenticatedUserKey());

function showSWUpdateNotice() {
  const notice = document.getElementById("updateNotice");
  if (!notice) return;
  notice.innerHTML = `
    <div class="update-notice-inner">
      <span class="inline-icon-label update-notice-text">${FocusDeckIcons.svg("sparkles")}<span>Có bản mới — tải lại để cập nhật!</span></span>
      <button type="button" class="btn btn-sm btn-primary update-notice-btn" onclick="window.location.reload()">Tải lại</button>
    </div>
  `;
  notice.classList.remove("hidden");
}

if ("serviceWorker" in navigator && !FocusDeskDesktop.on) {
  window.addEventListener("load", () => {
    navigator.serviceWorker
      .register("/sw.js")
      .then((reg) => {
        reg.addEventListener("updatefound", () => {
          const newWorker = reg.installing;
          if (!newWorker) return;
          newWorker.addEventListener("statechange", () => {
            if (newWorker.state === "installed" && navigator.serviceWorker.controller) {
              showSWUpdateNotice();
            }
          });
        });
      })
      .catch(() => {});

    navigator.serviceWorker.addEventListener("message", (event) => {
      if (event.data && event.data.type === "SW_UPDATED") {
        showSWUpdateNotice();
      }
    });
  });
}

const MAX_UPLOAD_SIZE = 20 * 1024 * 1024; // 20 MB
const ALLOWED_UPLOAD_EXTS = [".pdf", ".md", ".markdown", ".txt", ".docx", ".pptx"];

const ERROR_CODE_MAP = {
  FILE_TOO_LARGE: "File vượt quá giới hạn dung lượng tối đa 20MB.",
  UNSUPPORTED_TYPE: "Định dạng file không được hỗ trợ. Chỉ chấp nhận .pdf, .docx, .pptx, .md, .txt.",
  EMPTY_CONTENT: "File không có nội dung chữ để tạo câu hỏi.",
  PDF_PASSWORD: "PDF này cần mật khẩu để mở. Hãy mở bằng mật khẩu, lưu hoặc in ra một bản PDF không có mật khẩu rồi nạp lại.",
  PARSE_FAILED: "Không thể trích xuất nội dung từ file (file hỏng hoặc có mật khẩu bảo vệ).",
  QUOTA_EXCEEDED: "Đã vượt quá hạn mức sử dụng (tối đa 50 file/môn học hoặc 500MB).",
  TOO_MANY_FILES: "Mỗi môn học chỉ chứa tối đa 50 tài liệu.",
  UNAUTHORIZED: "Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
  ALREADY_SETUP: "Máy chủ đã được thiết lập tài khoản chủ máy user-0. Vui lòng đăng nhập.",
  INVALID_CREDENTIALS: "Tên đăng nhập hoặc mật khẩu không chính xác.",
  WRONG_PASSWORD: "Mật khẩu không chính xác.",
  INVALID_DEVICE_ID: "Mã thiết bị không hợp lệ.",
  TOO_MANY_ATTEMPTS: "Bạn đã thử sai quá nhiều lần (giới hạn 5 lần/phút). Vui lòng đợi 1 phút trước khi thử lại.",
  PASSWORD_TOO_SHORT: "Mật khẩu phải có tối thiểu 10 ký tự bảo mật.",
  NETWORK: "Lỗi kết nối mạng, không thể liên hệ máy chủ.",
  DAY_LOCKED: "Ngày học này đang bị khóa.",
};

// Jobs that failed in an older version keep its reason in the database; it speaks of services this app does not use.
const OLD_AI_ERRORS = ["AUTH", "QUOTA", "RATE_LIMIT", "NETWORK", "NETWORK_ERROR", "BAD_OUTPUT", "TRUNCATED", "TOKEN_BUDGET", "AI_BUSY", "AI_ERROR"];

function jobErrorText(error) {
  if (OLD_AI_ERRORS.includes(error?.code)) return "Tạo câu hỏi chưa thành công. Bấm Thử lại.";
  return error?.detail || ERROR_CODE_MAP[error?.code] || "Xử lý tài liệu thất bại.";
}

function validateUploadFiles(files) {
  for (const f of files) {
    const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
    if (!ALLOWED_UPLOAD_EXTS.includes(ext)) {
      return {
        valid: false,
        message: `Định dạng "${f.name}" không được hỗ trợ. Chỉ chấp nhận .pdf, .docx, .pptx, .md, .txt.`,
        code: "UNSUPPORTED_TYPE",
      };
    }
    if (f.size > MAX_UPLOAD_SIZE) {
      const sizeMB = (f.size / (1024 * 1024)).toFixed(1);
      return {
        valid: false,
        message: `File "${f.name}" vượt quá giới hạn dung lượng 20MB (${sizeMB}MB). Vui lòng chọn file nhỏ hơn.`,
        code: "FILE_TOO_LARGE",
      };
    }
    if (f.size === 0) {
      return {
        valid: false,
        message: `File "${f.name}" rỗng (0 bytes). Vui lòng kiểm tra lại.`,
        code: "EMPTY_CONTENT",
      };
    }
  }
  return { valid: true };
}

function renderUploadWarnings(warnings, container) {
  if (!container) return;
  if (!warnings || warnings.length === 0) {
    container.innerHTML = "";
    container.classList.add("hidden");
    return;
  }
  let html = `
    <div class="warning-title inline-icon-label">${FocusDeckIcons.svg("alert-triangle")}<span>Lưu ý sau khi trích xuất tài liệu:</span></div>
    <ul>
  `;
  for (const item of warnings) {
    const filename = escapeHtml(item.filename || "");
    const msgs = Array.isArray(item.items) ? item.items : [item.items];
    for (const m of msgs) {
      html += `<li>${filename ? `<strong>${filename}:</strong> ` : ""}${escapeHtml(m)}</li>`;
    }
  }
  html += `</ul>`;
  container.innerHTML = html;
  container.classList.remove("hidden");
}

function getDefaultDeviceName() {
  const ua = navigator.userAgent || "";
  let browser = "Browser";
  if (ua.includes("Firefox/")) browser = "Firefox";
  else if (ua.includes("Edg/")) browser = "Edge";
  else if (ua.includes("Chrome/")) browser = "Chrome";
  else if (ua.includes("Safari/")) browser = "Safari";

  let os = "Thiết bị";
  if (ua.includes("iPhone")) os = "iPhone";
  else if (ua.includes("iPad")) os = "iPad";
  else if (ua.includes("Android")) os = "Android";
  else if (ua.includes("Macintosh") || ua.includes("Mac OS")) os = "macOS";
  else if (ua.includes("Windows")) os = "Windows";
  else if (ua.includes("Linux")) os = "Linux";

  return `${browser} trên ${os}`;
}

function getAvatarInitials(username) {
  const clean = String(username || "U0").trim();
  if (!clean) return "U0";
  if (/^user-?\d+$/i.test(clean)) {
    const num = clean.replace(/\D+/g, "");
    return "U" + (num || "0");
  }
  const parts = clean.split(/[\s_-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return clean.slice(0, 2).toUpperCase();
}

// snap: the sign-in this request belongs to. It is sent with that token or not at all.
async function api(url, options = {}, snap = FocusDeskSession.snapshot()) {
  const token = snap.token;
  if (localStorage.getItem("auth_token") !== token) {
    throw Object.assign(new Error("Tài khoản đã thay đổi."), { code: "SESSION_CHANGED" });
  }
  const headers = options.headers ? { ...options.headers } : {};
  if (token && !headers["Authorization"] && !headers["authorization"]) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  options.headers = headers;
  options.signal = FocusDeskSession.requestSignal(options.timeoutMs);

  const asked = fetch(url, options);
  if (url === "/api/uploads" && options.body) FocusDeskSession.waitedFor(asked);
  const res = await asked;
  if (!res.ok) {
    let msg = `Lỗi máy chủ (${res.status})`;
    let code = null;
    let detail = null;
    try {
      const err = await res.json();
      if (err.code) code = err.code;
      if (err.detail) detail = err.detail;
      if ((code === "SCANNED_PDF" || code === "PDF_PASSWORD") && typeof detail === "string" && detail) {
        msg = detail;
      } else if (code && ERROR_CODE_MAP[code]) {
        msg = ERROR_CODE_MAP[code];
        if (detail && detail !== code && detail !== ERROR_CODE_MAP[code] && typeof detail === "string" && !detail.startsWith("Lỗi")) {
          msg = `${ERROR_CODE_MAP[code]} (${detail})`;
        }
      } else if (typeof detail === "string") {
        msg = detail;
      }
    } catch (_) {}

    if (res.status === 423 && FocusDeskDesktop.on) window.location.reload(); // Locked, or a backup waits for the next start: the page asks for it.
    // Xử lý 401 UNAUTHORIZED: xóa phiên, xóa cache per-user (giữ sync_queue), chuyển về màn đăng nhập
    if (res.status === 401) {
      // INVALID_CREDENTIALS: the password typed is wrong, the session is still good.
      const isAuthEndpoint = url.includes("/auth/login") || url.includes("/auth/setup") || code === "INVALID_CREDENTIALS";
      // A late 401 of an earlier sign-in must not sign out the current one.
      if (!isAuthEndpoint) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          const hadSession = !!token;
          clearPerUserCacheAndState({ clearAuth: true }).catch(() => {});
          openAuthModal("login");
          if (hadSession) showToast("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", 4500);
        });
      }
    }

    const error = new Error(msg);
    error.status = res.status;
    error.code = code;
    error.detail = detail;
    throw error;
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

function showToast(msg, duration = 3000) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => t.classList.add("hidden"), duration);
}

function setDockActiveTab(tabName) {
  document.querySelectorAll(".bottom-nav .nav-item").forEach((n) => {
    n.classList.toggle("active", n.dataset.tab === tabName);
  });
  if (typeof updateNavIndicator === "function") updateNavIndicator();
}

// The paper dialogs take the keyboard, as in the mockup: the first field when one opens, the pressed button again when it closes.
function takeKeyboard(modal) {
  const card = modal.querySelector(".modal-card.paper");
  if (!card || !modal.classList.contains("hidden")) return;
  modal.classList.remove("hidden");
  modal._opener = document.activeElement;
  modal._changed = false;
  // On a touch screen a field would open the on-screen keyboard over the paper.
  const field = window.matchMedia("(hover: none) and (pointer: coarse)").matches ? null : card.querySelector("input[type='text']");
  (field || card.querySelector(".icon-btn")).focus({ preventScroll: true });
}

document.addEventListener("input", (e) => {
  const modal = e.target.closest(".modal-backdrop");
  if (modal && (e.target.form || e.target.type === "file")) modal._changed = true;
});

// Escape closes the paper on top. What was typed or chosen there is not thrown away by a key: then "Hủy" has to be pressed.
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || e.defaultPrevented || e.isComposing || document.querySelector("dialog[open]")) return;
  const top = [...document.querySelectorAll(".modal-backdrop:not(.hidden)")].pop();
  if (top?.id === "moodModal") closeMoodModal();
  else if (top?.querySelector(".modal-card.paper") && !top._changed) closeModal(top.id);
});

function openModal(id) {
  takeKeyboard(document.getElementById(id));
  document.getElementById(id).classList.remove("hidden");
  if (id === "studyModal") {
    for (const el of [document.documentElement, document.body]) el.classList.add("study-open");
    setDockActiveTab("path");
    updatePathMotionState();
    if (typeof syncStudyMotionPause === "function") syncStudyMotionPause();
    requestAnimationFrame(() => {
      if (typeof updateNavIndicator === "function") updateNavIndicator();
    });
  }
}
function closeModal(id) {
  if (id === "subjectDetailModal" && uploadPollingTimer) {
    clearInterval(uploadPollingTimer);
    uploadPollingTimer = null;
  }
  const modal = document.getElementById(id);
  const opener = modal.contains(document.activeElement) ? modal._opener : null;
  modal._opener = null;
  modal.classList.add("hidden");
  if (opener && opener.isConnected) opener.focus({ preventScroll: true });
  if (id === "studyModal") {
    for (const el of [document.documentElement, document.body]) el.classList.remove("study-open");
    const comboEl = document.getElementById("arenaCombo");
    if (comboEl && comboEl._moodTimer) {
      clearTimeout(comboEl._moodTimer);
      comboEl._moodTimer = null;
    }
    if (typeof syncStudyMotionPause === "function") syncStudyMotionPause();
    setDockActiveTab(window._currentTabName || "home");
    updatePathMotionState();
    requestAnimationFrame(() => {
      if (typeof updateNavIndicator === "function") updateNavIndicator();
    });
  }
}

function escapeHtml(str = "") {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Shows what this device holds for the signed-in user.
async function restorePerUserCacheFromDB(snap = FocusDeskSession.snapshot()) {
  if (!window.FocusDeckDB || !snap.owner) return false;
  const [cachedBoot, subjects, progress, game, chapters] = await Promise.all([
    FocusDeckDB.getMeta("bootstrap", null),
    FocusDeckDB.getSubjects(),
    FocusDeckDB.getMeta("progress", null),
    FocusDeckDB.getMeta("game", null),
    readSubjectChapters(),
  ]);
  const boot = isBootstrapForAuthenticatedUser(cachedBoot, snap.user) ? cachedBoot : null;
  const reading = await readDailyPlan(boot, subjects, snap.user);
  const shown = FocusDeskSession.commitIfCurrent(snap, () => {
    state.subjectChapters = chapters || {};
    state.bootstrap = boot;
    FocusDeskSound.use(boot);
    restoreOfflineMood(boot);
    if (progress) state.progress = progress;
    if (game) {
      state.game = game;
      renderProfile();
    }
    if (subjects.length > 0) {
      state.subjects = subjects;
      if (!state.activeSubjectId) state.activeSubjectId = subjects[0].id;
    }
    useDailyPlan(reading);
    if (subjects.length > 0) {
      renderHomeGrid();
      syncSubjectDropdowns();
    }
    renderTopbar();
  });
  return shown && Boolean(subjects.length > 0 || boot || game || progress);
}

// Back online: show what the server has now, for the account that is signed in then.
window.addEventListener("online", () => {
  const snap = FocusDeskSession.snapshot();
  if (!snap.owner) return;
  if (window.FocusDeskDeviceRole) {
    FocusDeskDeviceRole.refresh(snap).catch(() => {});
  }
  const refresh = () => FocusDeskSession.continueIfCurrent(snap, () => refreshAll().catch(() => {}));
  if (window.FocusDeckSync && FocusDeckSync._syncPromise) {
    FocusDeckSync._syncPromise.then(refresh).catch(() => {});
  } else {
    setTimeout(() => {
      if (navigator.onLine && FocusDeskSession.isCurrent(snap)) flushPendingSyncBeforeRefresh().then(refresh);
    }, 50);
  }
});

async function initApp() {
  setupPickers();
  if (window.FocusDeskFlame) {
    FocusDeskFlame.mount(document.getElementById("progressFireBtn"));
  }
  updateAuthUI(state.authUser);
  syncHomeSearchPlaceholder();
  updateNavIndicator();
  FocusDeskWarm.lesson();
  setTimeout(updateNavIndicator, 60);
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(updateNavIndicator).catch(() => {});
  }

  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  const hasToken = !!localStorage.getItem("auth_token");
  const authUserKey = getAuthenticatedUserKey();

  // 1. Khởi tạo IndexedDB & đọc dữ liệu cục bộ trước (Offline-first, cô lập theo user đã xác thực)
  if (window.FocusDeckDB) {
    try {
      await FocusDeckDB.init();
      if (!authUserKey && !isMock) {
        await clearPerUserCacheAndState({ clearAuth: false });
      } else {
        const snap = FocusDeskSession.snapshot();
        if (snap.owner) await FocusDeckDB.openCache(snap.owner);
        await restorePerUserCacheFromDB(snap);
      }
    } catch (dbErr) {
      console.warn("Lỗi đọc dữ liệu cục bộ từ IndexedDB:", dbErr);
    }
  }

  // 1b. Khởi tạo Engine đồng bộ 2 chiều FocusDeckSync
  if (window.FocusDeckSync) {
    FocusDeckSync.init();
  }

  if (!hasToken && !isMock) {
    const snap = FocusDeskSession.snapshot();
    let modalPromise = null;
    FocusDeskSession.commitIfCurrent(snap, () => {
      modalPromise = openAuthModal("login");
    });
    if (modalPromise) await modalPromise;
    return;
  }
  if (hasToken && !isMock) {
    const snap = FocusDeskSession.snapshot();
    try {
      const me = await api("/api/auth/me", {}, snap);
      const meUser = me && (me.user || (me.username ? me : null));
      if (meUser && (meUser.id || meUser.username) && !(await adoptUser(meUser, snap))) return;
    } catch (meErr) {
      if (meErr.status === 401 || !FocusDeskSession.isCurrent(snap)) return;
      // Network/offline: giữ nguyên phiên đăng nhập offline
      console.warn("Chạy offline hoặc chưa có auth server:", meErr);
    }
    if (window.FocusDeskDeviceRole) {
      FocusDeskDeviceRole.refresh(FocusDeskSession.snapshot());
    }
  }

  if (window.FocusDeskDeviceRole) {
    FocusDeskDeviceRole.renderProfileCard();
    FocusDeskDeviceRole.updateWaitingAnswersNotice().catch(() => {});
  }

  try {
    await refreshAll();
    if (!FocusDeskDesktop.on) await greetOnce(); // There the desk with the flame does it.
    FocusDeskWarm.pages().catch((err) => console.warn("Chưa vẽ trước được các màn:", err)).then(() => { FocusDeskProfilePage.start(); FocusDeskSound.startMusic(); });
  } catch (err) {
    if (err.status === 401) return;
    console.warn("Lỗi tải dữ liệu ban đầu:", err);
  }
}

async function hasQueuedMoodForToday(mood, userKey) {
  if (!mood || !window.FocusDeckDB) return false;
  const today = localToday();
  const events = await FocusDeckDB.getPendingSyncEvents(userKey).catch(() => []);
  return events.some(
    (ev) =>
      ev.type === "mood" &&
      ev.payload &&
      ev.payload.mood === mood &&
      (!ev.payload.date || ev.payload.date === today) &&
      (!ev.payload.user_id || ev.payload.user_id === userKey)
  );
}

function cacheRefresh({ boot, subjects, progress, game }, owner) {
  const warn = (e) => console.warn("Lỗi lưu cache vào IDB:", e);
  FocusDeckDB.saveSubjects(subjects, owner).catch(warn);
  if (boot) {
    if (boot.ask_confidence != null) FocusDeckDB.setAskConfidence(Boolean(boot.ask_confidence), owner).catch(warn);
    FocusDeckDB.setMeta("bootstrap", boot, owner).catch(warn);
  }
  if (progress) FocusDeckDB.setMeta("progress", progress, owner).catch(warn);
  if (game) FocusDeckDB.setMeta("game", game, owner).catch(warn);
}

let _moodChangeSeq = 0, _refreshSeq = 0, _refreshTaken = 0; // _refreshTaken: the newest refresh whose reply was taken over.

async function refreshAll() {
  const moodSeqAtStart = _moodChangeSeq, seq = ++_refreshSeq;
  let snap = FocusDeskSession.snapshot(() => seq >= _refreshTaken); // Asked before the one on screen: too old to be shown.
  try {
    if (window.FocusDeckSync && FocusDeckSync.isSyncing && FocusDeckSync._syncPromise) {
      await FocusDeckSync._syncPromise.catch(() => {});
      if (!FocusDeskSession.isCurrent(snap)) return;
    }
    const [boot, subjects, progress, game] = await Promise.all([
      api("/api/bootstrap", {}, snap),
      api("/api/subjects", {}, snap),
      api("/api/progress", {}, snap).catch(() => null),
      api("/api/game", {}, snap).catch(() => null),
    ]);
    if (!FocusDeskSession.isCurrent(snap)) return;

    const bootUserKey = boot && boot.user_id ? String(boot.user_id) : null;
    if (bootUserKey && String(state.authUser?.id ?? "") !== bootUserKey) {
      const username = state.authUser?.username || bootUserKey;
      snap = await adoptUser({ ...(state.authUser || {}), id: bootUserKey, username }, snap);
      if (!snap) return;
    }
    if (!FocusDeskSession.commitIfCurrent(snap, () => { _refreshTaken = seq; })) return;

    if (window.FocusDeckDB && Array.isArray(subjects)) {
      cacheRefresh({ boot, subjects, progress, game }, snap.owner);
    }

    const moodUserKey = snap.user || bootUserKey;
    const [moodIsQueued, chapters] = await Promise.all([
      hasQueuedMoodForToday(readPersistedMood(moodUserKey), moodUserKey),
      readSubjectChapters(),
    ]);
    // Last, so an answer saved meanwhile is in it.
    const reading = await readDailyPlan(boot, subjects, moodUserKey);

    FocusDeskSession.commitIfCurrent(snap, () => {
      state.bootstrap = boot;
      FocusDeskSound.use(boot);
      state.subjects = subjects;
      if (progress) state.progress = progress; // A request that failed takes nothing off the screen.
      if (game) takeGame(game);
      if (_moodChangeSeq !== moodSeqAtStart) {
        // Chosen while this refresh was on its way: the reply is older than the choice.
      } else if (boot && VALID_MOODS.has(boot.today_mood)) {
        state.today_mood = persistMood(boot.today_mood, moodUserKey);
      } else if (boot) {
        state.today_mood = moodIsQueued ? readPersistedMood(moodUserKey) : null;
        if (!moodIsQueued) clearPersistedMood();
      }
      useDailyPlan(reading);
      if (!subjects.some((s) => s.id === state.activeSubjectId)) {
        state.activeSubjectId = subjects.length > 0 ? subjects[0].id : null;
      }
      if (chapters) state.subjectChapters = chapters;
      renderTopbar();
      renderHomeGrid();
      renderProfile();
      syncSubjectDropdowns();
    });
    await FocusDeskSession.continueIfCurrent(snap, () => showProgress(state.progress, snap)); // Only when it is open.
  } catch (err) {
    if (!snap || !FocusDeskSession.isCurrent(snap)) return;
    // Nếu mạng lỗi / server tắt, khôi phục từ IndexedDB nếu đúng user đã xác thực
    if (window.FocusDeckDB) {
      try {
        const restored = await restorePerUserCacheFromDB(snap);
        if (restored) {
          renderProfile();
          await FocusDeskSession.continueIfCurrent(snap, () => showProgress(state.progress, snap));
          return;
        }
      } catch (_) {}
    }
    throw err;
  }
}

async function flushPendingSyncBeforeRefresh() {
  if (!window.FocusDeckSync || !navigator.onLine) return;
  const deadline = Date.now() + 2500;
  while (FocusDeckSync.isSyncing && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 40));
  }
  if (window.FocusDeckDB) {
    try {
      const pending = await FocusDeckDB.getPendingSyncEvents();
      if (pending && pending.length > 0 && !FocusDeckSync.isSyncing) {
        await FocusDeckSync.sync();
      }
    } catch (_) {}
  }
}

function renderProfile() {
  const avatarEl = document.getElementById("profileAvatarInitials");
  const usernameEl = document.getElementById("profileUsernameLine");
  if (avatarEl) {
    avatarEl.textContent = state.authUser ? getAvatarInitials(state.authUser.username) : "U0";
  }
  if (usernameEl) {
    const uname = state.authUser && state.authUser.username ? state.authUser.username : "user-0";
    usernameEl.textContent = `Tài khoản: ${uname}`;
  }

  const stats = getNormalizedGameStats();
  const { game, level, totalExp, expInto, expForNext, streak, longestStreak, remaining, ratio } = stats;

  const levelEl = document.getElementById("profileLevel");
  const totalExpEl = document.getElementById("profileTotalExp");
  const expProgressTextEl = document.getElementById("profileExpProgressText");
  const expNextTextEl = document.getElementById("profileExpNextText");
  const expBarTrack = document.getElementById("profileExpProgressBar");
  const expBarFill = document.getElementById("profileExpBarFill");
  const streakEl = document.getElementById("profileStreak");
  const longestEl = document.getElementById("profileLongestStreak");
  const streakNoteEl = document.getElementById("profileStreakNote");

  if (levelEl) levelEl.textContent = String(level);
  if (totalExpEl) totalExpEl.textContent = String(totalExp);
  if (expProgressTextEl) expProgressTextEl.textContent = `${expInto} / ${expForNext} EXP`;
  if (expNextTextEl) {
    expNextTextEl.textContent = `Còn ${remaining} EXP tới Level ${level + 1}`;
  }

  if (expBarFill) {
    expBarFill.style.transform = `scaleX(${ratio.toFixed(4)})`;
  }
  if (expBarTrack) {
    expBarTrack.setAttribute("aria-valuenow", String(Math.round(ratio * 100)));
  }

  if (streakEl) streakEl.textContent = String(streak);
  if (longestEl) longestEl.textContent = String(longestStreak);
  if (streakNoteEl) {
    if (game.at_risk) {
      streakNoteEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("alert-triangle")}<span>Chuỗi sắp mất — hãy hoàn thành ít nhất 1 câu hôm nay để giữ chuỗi!</span></span>`;
    } else if (streak > 0) {
      streakNoteEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("flame", { className: "flame-icon" })}<span>Hôm nay bạn đã học rồi, chuỗi đang được giữ!</span></span>`;
    } else {
      streakNoteEl.textContent = "Hãy làm bài hôm nay để bắt đầu chuỗi học.";
    }
  }
  renderPathGameStats();

  renderHomeGameStats(stats);
  if (window.FocusDeskDeviceRole) {
    window.FocusDeskDeviceRole.renderProfileCard();
  }
  FocusDeskProfilePage.update();
  FocusDeskNewAccount.update();
}

function takeGame(game) {
  if (state.game && game.level > state.game.level) setTimeout(() => AM.phat("cap"), 1300); // after the tune of the finished lesson
  state.game = game;
}

async function loadProfile() {
  const snap = FocusDeskSession.snapshot();
  const showCachedGame = async () => {
    if (state.game || !snap.owner || !window.FocusDeckDB) return;
    const cached = await FocusDeckDB.getMeta("game", null).catch(() => null);
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (cached && !state.game) state.game = cached;
    });
  };
  await showCachedGame();
  renderProfile();

  try {
    await flushPendingSyncBeforeRefresh();
    const game = await api("/api/game", {}, snap);
    if (!game) return;
    if (window.FocusDeckDB) FocusDeckDB.setMeta("game", game, snap.owner).catch(() => {});
    FocusDeskSession.commitIfCurrent(snap, () => {
      takeGame(game);
      renderProfile();
    });
  } catch (_) {
    await showCachedGame();
    renderProfile();
  }
}

function renderSettingsQuota() {
  const el = document.getElementById("settingsNewQuota");
  if (!el) return;
  const used = state.bootstrap && state.bootstrap.daily_gen_used != null ? state.bootstrap.daily_gen_used : 0;
  const limit = state.bootstrap && state.bootstrap.daily_gen_limit != null ? state.bootstrap.daily_gen_limit : 25;
  el.textContent = `${used}/${limit}`;
}

function renderTopbar() {
  updateAuthUI(state.authUser);
  renderTopbarMood();
  renderStreakWeekDays();
  renderDailyProgress();
  renderSettingsQuota();

  const sidebarStreak = document.getElementById("sidebarStreakCount");
  if (sidebarStreak) {
    const gameStreak = state.game && state.game.streak != null ? Number(state.game.streak) : null;
    const bootStreak = state.bootstrap && state.bootstrap.streak != null ? Number(state.bootstrap.streak) : null;
    sidebarStreak.textContent = String(
      gameStreak != null ? gameStreak : (bootStreak != null ? bootStreak : 0)
    );
  }
  renderPathGameStats();
}

function updateNavIndicator() {
  const activeBtn = document.querySelector(".nav-item.active");
  const indicator = document.getElementById("navIndicator");
  if (!activeBtn || !indicator) return;
  const left = activeBtn.offsetLeft;
  const width = activeBtn.offsetWidth;
  indicator.style.height = "";
  indicator.style.width = `${width}px`;
  indicator.style.transform = `translateX(${left}px)`;
  indicator.style.opacity = activeBtn.classList.contains("nav-item-home") ? "0" : "1";
}

function showPage(tabName) {
  const TAB_ORDER = ["profile", "home", "path", "notes"];
  if (!TAB_ORDER.includes(tabName)) tabName = "home"; // a page this version does not have
  const prevTabName = window._currentTabName || "home";
  const prevIdx = TAB_ORDER.indexOf(prevTabName);
  const newIdx = TAB_ORDER.indexOf(tabName);
  const dir = newIdx > prevIdx ? "slide-from-right" : (newIdx < prevIdx ? "slide-from-left" : "");
  window._currentTabName = document.documentElement.dataset.page = tabName;

  if (tabName !== "path") pathPageLeft();
  FocusDeskProfilePage.left();
  FocusDeskNewAccount.opened(tabName);

  document.querySelectorAll(".page").forEach((p) => {
    p.classList.remove("active", "slide-from-right", "slide-from-left");
  });
  const newPage = document.getElementById(`page-${tabName}`);
  if (newPage) {
    newPage.classList.add("active");
    if (dir) newPage.classList.add(dir);
  }
  setDockActiveTab(tabName);
  syncHomeSearchPlaceholder();
  updatePathMotionState();
  if (tabName !== "notes" && prevTabName === "notes") progressPageLeft();
  // Every tab fills in from the top again, also the open one when it is tapped.
  window.scrollTo(0, 0);
  if (tabName === "home") homePageOpened();
  else if (tabName === "profile") FocusDeskProfilePage.opened();
  else if (tabName === "path") pathPageOpened();
  else if (tabName === "notes") {
    progressPageOpened();
    if (typeof notesPageOpened === "function") notesPageOpened();
  }
}

async function switchTab(tabName) {
  const snap = FocusDeskSession.snapshot();
  dropPendingStart();
  const studyEl = document.getElementById("studyModal");
  const wasStudying = Boolean(studyEl && !studyEl.classList.contains("hidden"));
  const leftSession = state.arena;
  if (wasStudying) {
    if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
    if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
    closeModal("studyModal");
  }
  if (uploadPollingTimer) {
    clearInterval(uploadPollingTimer);
    uploadPollingTimer = null;
  }
  showPage(tabName);

  if (wasStudying) {
    await StudySession.waitPendingSaves(leftSession);
    if (!FocusDeskSession.isCurrent(snap)) return;
    await flushPendingSyncBeforeRefresh();
    if (!FocusDeskSession.isCurrent(snap)) return;
    if (tabName !== "home") {
      await refreshAll().catch(() => {});
      if (!FocusDeskSession.isCurrent(snap)) return;
    }
  }

  if (tabName === "home") {
    await refreshAll();
  } else if (tabName === "profile") {
    await loadProfile();
  } else if (tabName === "path") {
    await FocusDeskSession.continueIfCurrent(snap, () => loadPathPage({ preserveHint: wasStudying }));
  } else if (tabName === "notes") {
    await Promise.all([loadProgress(), loadNotes()]);
  }
}

async function saveSubjectDetailQuestionsToDB(subjectId, fetchedQs, replaceSubjectQuestions, snap) {
  if (!window.FocusDeckDB) return;
  try {
    const existing = await FocusDeckDB.getQuestions(subjectId).catch(() => []);
    const byId = new Map((existing || []).map((item) => [item.id, item]));
    const fetchedIds = new Set(fetchedQs.map((q) => q.id));

    if (replaceSubjectQuestions) {
      for (const oldQ of existing || []) {
        if (oldQ && oldQ.id != null && !fetchedIds.has(oldQ.id)) {
          await FocusDeckDB.delete("questions", oldQ.id, snap.owner).catch(() => {});
        }
      }
    }
    if (fetchedQs.length > 0) {
      const merged = fetchedQs.map((q) => ({ ...(byId.get(q.id) || {}), ...q }));
      await FocusDeckDB.saveQuestions(merged, snap.owner);
    }
    await refreshSubjectChapters(snap);
  } catch (_) {}
}

async function saveQuestionsPreservingChapters(questions, snap) {
  if (!window.FocusDeckDB || !Array.isArray(questions) || questions.length === 0) return;
  try {
    const subjectIds = Array.from(
      new Set(questions.map((q) => Number(q && q.subject_id)).filter((id) => Number.isFinite(id) && id > 0))
    );
    const existingLists = await Promise.all(
      subjectIds.map((sid) => FocusDeckDB.getQuestions(sid).catch(() => []))
    );
    const byId = new Map();
    for (const list of existingLists) {
      for (const item of list || []) {
        if (item && item.id != null) byId.set(item.id, item);
      }
    }
    const merged = questions.map((q) => {
      if (!q || q.id == null) return q;
      const prev = byId.get(q.id);
      if (!prev) return q;
      const next = { ...prev, ...q };
      if ((!q.chapter || !String(q.chapter).trim()) && prev.chapter) {
        next.chapter = prev.chapter;
      }
      if ((!q.source_file || !String(q.source_file).trim()) && prev.source_file) {
        next.source_file = prev.source_file;
      }
      return next;
    });
    await FocusDeckDB.saveQuestions(merged, snap.owner);
    await refreshSubjectChapters(snap);
  } catch (_) {}
}

let _arenaStartSeq = 0;

// The user went somewhere else: a lesson that is still loading, or waiting for a mood, no longer opens.
function dropPendingStart() {
  _arenaStartSeq += 1;
  state._pendingStartSubjectId = null;
}

// Closed without a mood: the lesson that waited for one does not open later by itself.
function closeMoodModal() {
  dropPendingStart();
  closeModal("moodModal");
}

// "Để sau, vào học": the lesson begins with the middle amount, and nothing asks again today.
function skipMood() {
  const subjectId = state._pendingStartSubjectId;
  state._moodSkippedOn = localToday();
  closeMoodModal();
  if (subjectId) startSubjectStudyFlow(subjectId);
}

function chooseSubject(subjectId) {
  dropPendingStart();
  const changed = state.activeSubjectId !== subjectId;
  state.activeSubjectId = subjectId;
  renderDailyProgress();
  if (changed && window._currentTabName === "path") loadPathPage();
}

function openSubjectPathDirect(subjectId) {
  chooseSubject(subjectId);
  switchTab("path");
}

function quickLearnSubject(subjectId) {
  startSubjectStudyFlow(subjectId);
}

function studyDayFor(subj) {
  // Completed days are contiguous, even when later days are prefetched.
  return subj && subj.completed_days <= subj.latest_day ? subj.completed_days : null;
}

function startSubjectStudyFlow(subjectId) {
  const subj = state.subjects.find((s) => s.id === subjectId);
  if (subj && subj.chunk_count === 0 && subj.question_count === 0) {
    openSubjectDetail(subjectId);
    return;
  }
  if (!state.today_mood && state._moodSkippedOn !== localToday()) {
    state._pendingStartSubjectId = subjectId;
    openMoodModal();
  } else {
    launchDaySession(subjectId, studyDayFor(subj));
  }
}

function getMoodInfo(mood) {
  const { tired, normal, hyped } = state.bootstrap?.lesson_sizes || { tired: 8, normal: 12, hyped: 16 };
  switch (mood) {
    case "tired":
      return {
        icon: "moon",
        label: "Mệt mỏi",
        badge: `Mệt (${tired} câu)`,
        toast: `Đã chọn mood: Mệt mỏi (${tired} câu nhẹ nhàng)`,
      };
    case "hyped":
      return {
        icon: "flame",
        label: "Hăng hái",
        badge: `Hứng (${hyped} câu)`,
        toast: `Đã chọn mood: Hăng hái (${hyped} câu thử thách)`,
      };
    case "normal":
    default:
      return {
        icon: "smile",
        label: "Bình thường",
        badge: `Bình thường (${normal} câu)`,
        toast: `Đã chọn mood: Bình thường (${normal} câu cân bằng)`,
      };
  }
}

function updateMoodModalUI() {
  const currentMood = state.today_mood;
  const moodLabel = document.getElementById("currentMoodLabel");
  if (moodLabel) {
    if (currentMood) {
      const info = getMoodInfo(currentMood);
      moodLabel.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg(info.icon)}<span>${escapeHtml(info.label)}</span></span>`;
    } else {
      moodLabel.textContent = "Chưa chọn";
    }
  }

  const cards = {
    tired: document.getElementById("moodCardTired"),
    normal: document.getElementById("moodCardNormal"),
    hyped: document.getElementById("moodCardHyped"),
  };
  Object.keys(cards).forEach((k) => {
    cards[k]?.classList.toggle("active", k === currentMood);
    if (cards[k] && state.bootstrap?.lesson_sizes) cards[k].querySelector(".mood-card-badge").textContent = `${state.bootstrap.lesson_sizes[k]} câu`;
  });
}

function renderTopbarMood() {
  const btn = document.getElementById("moodTriggerBtn");
  if (!btn) return;
  if (state.today_mood) {
    const info = getMoodInfo(state.today_mood);
    btn.dataset.mood = state.today_mood;
    btn.innerHTML = `${FocusDeckIcons.svg(info.icon)} <span>Mood</span>`;
  } else {
    delete btn.dataset.mood;
    btn.innerHTML = `<span>Chọn Mood</span>`;
  }
}

function openMoodModal() {
  updateMoodModalUI();
  openModal("moodModal");
}

async function selectMood(mood) {
  const snap = FocusDeskSession.snapshot();
  _moodChangeSeq += 1;
  state.today_mood = persistMood(mood, snap.user);
  updateMoodModalUI();
  renderTopbarMood();
  renderDailyProgress();

  // Ghi nhận sự kiện mood vào hàng chờ ngoại tuyến trước khi gọi API để không mất nếu đổi tài khoản / mất mạng
  if (window.FocusDeckDB) {
    const eventId = FocusDeckDB.uuid();
    FocusDeckDB.enqueueSyncEvent(
      "mood",
      { mood: mood, date: localToday(), user_id: snap.user },
      new Date().toISOString(),
      eventId,
      snap.user
    ).catch(() => {});
  }

  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  if (!isMock) {
    try {
      await api("/api/mood", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mood }),
      }, snap);
    } catch (err) {
      if (!FocusDeskSession.isCurrent(snap)) return;
      console.warn("Lỗi lưu mood lên server:", err);
    }
  }

  FocusDeskSession.commitIfCurrent(snap, () => {
    if (window.FocusDeckSync) {
      FocusDeckSync.sync().catch(() => {});
    }

    const info = getMoodInfo(mood);
    showToast(info.toast);
    closeModal("moodModal");

    // Nếu người dùng bấm "Vào học" mà chưa có mood -> tự động chuyển thẳng vào Arena
    if (state._pendingStartSubjectId) {
      const subjId = state._pendingStartSubjectId;
      state._pendingStartSubjectId = null;
      const subj = state.subjects.find((s) => s.id === subjId);
      const startId = _arenaStartSeq;
      const start = FocusDeskSession.snapshot(() => _arenaStartSeq === startId);
      setTimeout(() => FocusDeskSession.continueIfCurrent(start, () => launchDaySession(subjId, studyDayFor(subj))), 150);
    }
  });
}

const SUBJECT_COLOR_LABELS = ["Cam nắng", "Ngọc lam", "Hồng đào", "Tím oải hương", "Xanh trời", "Xanh chanh", "Vàng mật", "San hô"];

function selectSubjectColor(val) {
  const chosen = String(val || "").toLowerCase();
  state.selectedColor = chosen || "#ffb454";
  document.querySelectorAll("#colorPicker .color-opt").forEach((btn) => {
    const match = String(btn.dataset.val || "").toLowerCase() === state.selectedColor;
    btn.classList.toggle("active", match);
    btn.setAttribute("aria-pressed", match ? "true" : "false");
  });
}

function setupPickers() {
  document.querySelectorAll("#emojiPicker .emoji-opt").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#emojiPicker .emoji-opt").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.selectedEmoji = btn.dataset.val;
    });
  });
  const picker = document.getElementById("colorPicker");
  if (picker && window.FocusDeskSubjectColor) {
    picker.innerHTML = FocusDeskSubjectColor.PALETTE.map(([from, to], idx) => {
      const label = SUBJECT_COLOR_LABELS[idx] || from;
      return `<button type="button" class="color-opt" data-val="${from}" style="background:linear-gradient(150deg,${from},${to})" aria-label="${escapeHtml(label)}" aria-pressed="false"></button>`;
    }).join("");
  }
  document.querySelectorAll("#colorPicker .color-opt").forEach((btn) => {
    btn.addEventListener("click", () => selectSubjectColor(btn.dataset.val));
  });
  selectSubjectColor(state.selectedColor);
}

function openAddSubjectModal() {
  dropPendingStart();
  document.getElementById("addSubjectForm").reset();
  if (window.FocusDeskFileDrop) FocusDeskFileDrop.sync("subjInitFiles");
  const emojis = document.querySelectorAll("#emojiPicker .emoji-opt");
  emojis.forEach((b, i) => b.classList.toggle("active", i === 0));
  if (emojis[0]) state.selectedEmoji = emojis[0].dataset.val;
  const nextColor = window.FocusDeskSubjectColor ? FocusDeskSubjectColor.next(state.subjects) : "#ffb454";
  selectSubjectColor(nextColor);
  openModal("addSubjectModal");
}

function handleCreateSubject(e) {
  return FocusDeskSession.keep(createSubject(e));
}

async function createSubject(e) {
  e.preventDefault();
  const snap = FocusDeskSession.snapshot();
  const choice = _arenaStartSeq;
  const files = Array.from(document.getElementById("subjInitFiles").files);
  if (files.length > 0) {
    const check = validateUploadFiles(files);
    if (!check.valid) {
      showToast(check.message, 5000);
      return;
    }
  }

  const btn = document.getElementById("createSubjectSubmitBtn");
  btn.disabled = true;
  btn.textContent = "Đang tạo...";

  try {
    const subj = await api("/api/subjects", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: document.getElementById("subjName").value,
        description: document.getElementById("subjDesc").value,
        icon: state.selectedEmoji,
        color: state.selectedColor,
      }),
    }, snap);

    if (files.length > 0) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        btn.textContent = "Đang tải tài liệu lên...";
      });
      for (const f of files) {
        const sha256 = await computeFileSHA256(f);
        const uploadId = newUploadId();
        try {
          await sendDocument(f, subj.id, sha256, uploadId, snap);
        } catch (err) {
          if (FocusDeskSession.isCurrent(snap)) throw err;
          await FocusDeckDB.enqueueUpload(f, subj.id, f.name, sha256, uploadId, snap.user);
        }
      }
    }

    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      // Unless the user chose another subject or opened the form again meanwhile.
      if (_arenaStartSeq !== choice) return;
      closeModal("addSubjectModal");
      chooseSubject(subj.id);
    })) return;
    await refreshAll();
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast(files.length ? `Đã tạo môn "${subj.name}". Đang đọc tài liệu để tạo câu hỏi…` : `Đã tạo môn "${subj.name}" thành công!`, 5000);
      startUploadPolling();
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err.message, 5000);
  } finally {
    releaseButton("createSubjectSubmitBtn", snap);
  }
}

async function openSubjectDetail(subjectId) {
  dropPendingStart();
  state.detailSubjectId = subjectId;
  state.detailChapterFilter = "";
  const subj = state.subjects.find((s) => s.id === subjectId);
  if (!subj) return;

  const detailCard = document.querySelector("#subjectDetailModal .modal-card");
  if (detailCard) {
    const [c1, c2] = (window.FocusDeskSubjectColor?.assign(state.subjects) || {})[subjectId] || ["#ffb454", "#ff7a45"];
    detailCard.style.setProperty("--c1", c1); detailCard.style.setProperty("--c2", c2);
  }
  document.getElementById("detailIcon").innerHTML = FocusDeckIcons.subjectSvg(subj.icon);
  document.getElementById("detailName").textContent = subj.name;
  document.getElementById("detailDesc").textContent = subj.description || "";
  if (window.FocusDeskFileDrop) FocusDeskFileDrop.clear("detailFileUpload"); else document.getElementById("detailFileUpload").value = "";
  _uploadDocSeq += 1;
  releaseButton("uploadDocBtn");
  const warningsEl = document.getElementById("detailUploadWarnings");
  if (warningsEl) {
    warningsEl.innerHTML = "";
    warningsEl.classList.add("hidden");
  }

  const chapterSelectEl = document.getElementById("detailChapterSelect");
  if (chapterSelectEl) {
    chapterSelectEl.innerHTML = `<option value="">Tất cả chương</option>`;
    chapterSelectEl.value = "";
  }
  const summaryEl = document.getElementById("detailQuestionSummary");
  if (summaryEl) {
    summaryEl.innerHTML = "";
    summaryEl.classList.add("hidden");
  }

  // The documents of the subject opened before must not be tapped under this one.
  document.getElementById("detailDocList").innerHTML = `<div class="muted">Đang tải...</div>`;
  document.getElementById("detailQuestionGroups").innerHTML = `<div class="muted">Đang tải...</div>`;

  openModal("subjectDetailModal");
  renderUploadJobs();
  showUploadWarnings(subjectId);
  const hasActive = Object.values(activeUploadJobs).some(
    (j) => j.subjectId === subjectId && j.status !== "ready" && j.status !== "failed"
  );
  if (hasActive) {
    startUploadPolling();
  }
  await Promise.all([loadDetailDocs(subjectId), loadDetailQuestions(subjectId, "")]);
}

function getDifficultyLabel(diff) {
  if (diff === "easy") return "Dễ";
  if (diff === "hard") return "Khó";
  return "Vừa";
}

function renderDetailChapterSelect(chapters, selectedChapter) {
  const selectEl = document.getElementById("detailChapterSelect");
  if (!selectEl) return;

  const opts = [`<option value="">Tất cả chương</option>`];
  for (const ch of chapters) {
    const name = String(ch.chapter || "Khác");
    const count = Number(ch.total) || 0;
    opts.push(`<option value="${escapeHtml(name)}">${escapeHtml(name)} (${count})</option>`);
  }
  selectEl.innerHTML = opts.join("");
  selectEl.value = selectedChapter || "";
  selectEl.disabled = false;
}

function renderDetailQuestions(data) {
  const summaryEl = document.getElementById("detailQuestionSummary");
  const listEl = document.getElementById("detailQuestionGroups");
  if (!listEl) return;

  const counts = (data && data.counts) || { easy: 0, medium: 0, hard: 0 };
  const total = Number(data && data.total) || 0;

  if (summaryEl) {
    summaryEl.innerHTML = `
      <span class="diff-badge diff-total">Tổng ${total} câu</span>
      <span class="diff-badge diff-easy">Dễ: ${Number(counts.easy) || 0}</span>
      <span class="diff-badge diff-medium">Vừa: ${Number(counts.medium) || 0}</span>
      <span class="diff-badge diff-hard">Khó: ${Number(counts.hard) || 0}</span>
    `;
    summaryEl.classList.remove("hidden");
  }

  const groups = (data && Array.isArray(data.groups)) ? data.groups : [];
  if (groups.length === 0) {
    if (data && data.chapter_filter) {
      listEl.innerHTML = `<div class="muted">Không có câu hỏi nào trong chương "${escapeHtml(data.chapter_filter)}".</div>`;
    } else {
      listEl.innerHTML = `<div class="muted">Chưa có câu hỏi nào. Thêm tài liệu ở trên để tạo câu hỏi.</div>`;
    }
    return;
  }

  const diffOrder = ["easy", "medium", "hard"];
  listEl.innerHTML = groups
    .map((group) => {
      const gCounts = group.counts || { easy: 0, medium: 0, hard: 0 };
      const byDiff = group.by_difficulty || {};
      const bucketsHtml = diffOrder
        .map((diff) => {
          const items = Array.isArray(byDiff[diff]) ? byDiff[diff] : [];
          if (items.length === 0) return "";
          const qItemsHtml = items
            .map((q) => `<li class="diff-question-item">${escapeHtml(q.question || "")}</li>`)
            .join("");
          return `
            <div class="diff-bucket">
              <div class="diff-bucket-head">
                <span class="diff-badge diff-${diff}">${getDifficultyLabel(diff)} (${items.length})</span>
              </div>
              <ul class="diff-question-list">${qItemsHtml}</ul>
            </div>
          `;
        })
        .join("");

      return `
        <div class="chapter-group-card">
          <div class="chapter-group-head">
            <strong class="chapter-group-title">${escapeHtml(group.chapter || "Khác")}</strong>
            <div class="chapter-group-counts">
              <span class="diff-badge diff-total">${Number(group.total) || 0} câu</span>
              <span class="diff-badge diff-easy">Dễ ${Number(gCounts.easy) || 0}</span>
              <span class="diff-badge diff-medium">Vừa ${Number(gCounts.medium) || 0}</span>
              <span class="diff-badge diff-hard">Khó ${Number(gCounts.hard) || 0}</span>
            </div>
          </div>
          ${bucketsHtml}
        </div>
      `;
    })
    .join("");
}

async function loadDetailQuestions(subjectId, chapter = "") {
  const snap = FocusDeskSession.snapshot(
    () => state.detailSubjectId === subjectId && (state.detailChapterFilter || "") === chapter
  );
  if (!FocusDeskSession.isCurrent(snap)) return;
  const summaryEl = document.getElementById("detailQuestionSummary");
  const listEl = document.getElementById("detailQuestionGroups");
  const selectEl = document.getElementById("detailChapterSelect");
  if (!listEl) return;

  if (!navigator.onLine) {
    if (selectEl) selectEl.disabled = true;
    if (summaryEl) summaryEl.classList.add("hidden");
    listEl.innerHTML = `<div class="detail-offline-note inline-icon-label">${FocusDeckIcons.svg("wifi-off")}<span>Đang ngoại tuyến — không thể tải danh sách câu hỏi phân theo chương và độ khó khi chưa kết nối máy chủ. Bạn vẫn có thể học các phiên đã tải về.</span></div>`;
    return;
  }

  if (selectEl) selectEl.disabled = false;
  listEl.innerHTML = `<div class="muted">Đang tải câu hỏi theo chương...</div>`;

  try {
    const query = chapter ? `?chapter=${encodeURIComponent(chapter)}` : "";
    const data = await api(`/api/subjects/${subjectId}/questions${query}`, {}, snap);
    const fetchedQs = [];
    for (const group of (data && Array.isArray(data.groups) ? data.groups : [])) {
      const byDiff = (group && group.by_difficulty) || {};
      for (const diff of ["easy", "medium", "hard"]) {
        const items = Array.isArray(byDiff[diff]) ? byDiff[diff] : [];
        for (const q of items) {
          if (q && q.id != null) fetchedQs.push(q);
        }
      }
    }
    const committed = FocusDeskSession.commitIfCurrent(snap, () => {
      renderDetailChapterSelect(data.chapters || [], data.chapter_filter || "");
      renderDetailQuestions(data);
    });
    if (!committed) return;
    await saveSubjectDetailQuestionsToDB(subjectId, fetchedQs, !chapter, snap);
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (summaryEl) summaryEl.classList.add("hidden");
      if (!navigator.onLine || (err && err.status === undefined)) {
        if (selectEl) selectEl.disabled = true;
        listEl.innerHTML = `<div class="detail-offline-note inline-icon-label">${FocusDeckIcons.svg("wifi-off")}<span>Không thể kết nối máy chủ (đang ngoại tuyến hoặc máy chủ tắt) — danh sách câu hỏi theo chương và độ khó tạm thời chưa khả dụng.</span></div>`;
      } else {
        listEl.innerHTML = `<div class="muted">${escapeHtml(err.message)}</div>`;
      }
    });
  }
}

function handleDetailChapterChange(chapter) {
  state.detailChapterFilter = chapter || "";
  if (state.detailSubjectId) {
    loadDetailQuestions(state.detailSubjectId, state.detailChapterFilter);
  }
}

async function loadDetailDocs(subjectId) {
  const snap = FocusDeskSession.snapshot(() => state.detailSubjectId === subjectId);
  if (!FocusDeskSession.isCurrent(snap)) return;
  const list = document.getElementById("detailDocList");

  // 1. Đọc từ IndexedDB trước (Offline-first)
  if (window.FocusDeckDB) {
    try {
      const cachedDocs = await FocusDeckDB.getDocuments(subjectId);
      FocusDeskSession.commitIfCurrent(snap, () => {
        if (cachedDocs && cachedDocs.length > 0) {
          renderDetailDocsList(cachedDocs, list, subjectId);
        } else {
          list.innerHTML = `<div class="muted">Đang tải...</div>`;
        }
      });
    } catch (_) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        list.innerHTML = `<div class="muted">Đang tải...</div>`;
      });
    }
  } else {
    list.innerHTML = `<div class="muted">Đang tải...</div>`;
  }

  if (!FocusDeskSession.isCurrent(snap)) return;

  // 2. Fetch từ server và cập nhật cache
  try {
    const docs = await api(`/api/subjects/${subjectId}/documents`, {}, snap);
    if (window.FocusDeckDB && Array.isArray(docs)) {
      FocusDeckDB.saveDocuments(docs, snap.owner).catch(() => {});
    }
    FocusDeskSession.commitIfCurrent(snap, () => {
      renderDetailDocsList(docs, list, subjectId);
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (!list.querySelector(".doc-item")) {
        list.innerHTML = `<div class="muted">${escapeHtml(err.message)}</div>`;
      }
    });
  }
}

// Quản lý trạng thái upload jobs (F3b)
let activeUploadJobs = {};
let uploadPollingTimer = null;
let _uploadDocSeq = 0;

async function computeFileSHA256(file) {
  try {
    if (!crypto || !crypto.subtle) return null;
    const arrayBuffer = await file.arrayBuffer();
    const hashBuffer = await crypto.subtle.digest("SHA-256", arrayBuffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch (_) {
    return null;
  }
}

async function startUploadPolling() {
  if (uploadPollingTimer) return;
  let asking = false; // One request at a time, with a time limit: open ones would use up the browser's connections.
  const poll = async () => {
    if (asking) return;
    const snap = FocusDeskSession.snapshot();
    const activeIds = Object.values(activeUploadJobs)
      .filter((j) => j.status !== "ready" && j.status !== "failed")
      .map((j) => j.id);

    if (activeIds.length === 0) {
      clearInterval(uploadPollingTimer);
      uploadPollingTimer = null;
      return;
    }

    try {
      asking = true;
      const jobs = await api(`/api/jobs?ids=${activeIds.join(",")}`, { timeoutMs: 5000 }, snap).finally(() => { asking = false; });
      if (!FocusDeskSession.isCurrent(snap)) return;
      if (window.FocusDeckDB && Array.isArray(jobs)) {
        FocusDeckDB.saveJobs(jobs, snap.owner).catch(() => {});
      }
      let hasReadyChange = false;
      let detailSubjId = null;
      let chapterFilter = "";

      const committed = FocusDeskSession.commitIfCurrent(snap, () => {
        for (const updated of jobs) {
          if (activeUploadJobs[updated.id]) {
            const oldStatus = activeUploadJobs[updated.id].status;
            activeUploadJobs[updated.id].status = updated.status;
            activeUploadJobs[updated.id].progress = updated.progress;
            activeUploadJobs[updated.id].error = updated.error;
            activeUploadJobs[updated.id].result = updated.result;

            if (oldStatus !== "ready" && updated.status === "ready") {
              hasReadyChange = true;
            }
            if (oldStatus !== updated.status) sayDocumentIsDone(activeUploadJobs[updated.id]);
          }
        }

        renderUploadJobs();
        detailSubjId = state.detailSubjectId;
        chapterFilter = state.detailChapterFilter || "";

        const remaining = Object.values(activeUploadJobs).filter(
          (j) => j.status !== "ready" && j.status !== "failed"
        );
        if (remaining.length === 0 && uploadPollingTimer) {
          clearInterval(uploadPollingTimer);
          uploadPollingTimer = null;
        }
      });
      if (!committed) return;

      if (hasReadyChange) {
        if (detailSubjId) {
          await FocusDeskSession.continueIfCurrent(snap, () => loadDetailDocs(detailSubjId));
          await FocusDeskSession.continueIfCurrent(snap, () => loadDetailQuestions(detailSubjId, chapterFilter));
        }
        await refreshAll();
        FocusDeskSession.commitIfCurrent(snap, () => {
          if (state.detailSubjectId === detailSubjId) showUploadWarnings(detailSubjId);
        });
      }
    } catch (_) {}
  };

  uploadPollingTimer = setInterval(poll, 1200);
  await poll();
}

function handleRetryUploadJob(jobId) {
  return FocusDeskSession.keep(retryUploadJob(jobId));
}

async function retryUploadJob(jobId) {
  const snap = FocusDeskSession.snapshot();
  const job = activeUploadJobs[jobId];
  if (!job || !job.file) {
    showToast("Không tìm thấy file để thử lại. Hãy chọn lại file từ máy.");
    return;
  }
  // Taken out until the server replies: a second tap finds nothing to send again.
  delete activeUploadJobs[jobId];

  const f = job.file;
  const uploadId = (typeof crypto !== "undefined" && crypto.randomUUID)
    ? crypto.randomUUID()
    : "upl-" + Date.now() + "-" + Math.random().toString(36).substring(2, 9);
  let next;
  try {
    const sha256 = await computeFileSHA256(f);

    const fd = new FormData();
    fd.append("file", f);
    fd.append("subject_id", job.subjectId);
    fd.append("upload_id", uploadId);
    if (sha256) {
      fd.append("sha256", sha256);
    }

    const res = await api("/api/uploads", {
      method: "POST",
      body: fd, timeoutMs: 60000 + f.size / 50,
    }, snap);
    next = await takenJob(res, f, job.subjectId, snap);
  } catch (err) {
    const shown = FocusDeskSession.commitIfCurrent(snap, () => {
      activeUploadJobs[jobId] = job;
      showToast(`Thử lại thất bại: ${err.message}`, 5000);
    });
    // Nobody is left to tap again: keep the file for its owner.
    if (!shown) await FocusDeckDB.enqueueUpload(f, job.subjectId, f.name, null, uploadId, snap.user);
    return;
  }

  if (!FocusDeskSession.commitIfCurrent(snap, () => {
    activeUploadJobs[next.id] = next;
    renderUploadJobs();
  })) return;

  startUploadPolling();
  FocusDeskSession.commitIfCurrent(snap, () => {
    showToast(`Đang thử lại xử lý "${f.name}"...`);
  });
}

function handleUploadMoreDocs() {
  return FocusDeskSession.keep(uploadMoreDocs());
}

async function uploadMoreDocs() {
  const snap = FocusDeskSession.snapshot();
  const subjectId = state.detailSubjectId;
  const uploadSeq = ++_uploadDocSeq;
  const btnSnap = FocusDeskSession.snapshot(() => state.detailSubjectId === subjectId && _uploadDocSeq === uploadSeq);
  const input = document.getElementById("detailFileUpload");
  const warningsEl = document.getElementById("detailUploadWarnings");
  if (warningsEl) { warningsEl.innerHTML = ""; warningsEl.classList.add("hidden"); }

  if (!input.files.length) return input.click(); // The chosen files are sent at once (onchange in index.html).

  const check = validateUploadFiles(input.files);
  if (!check.valid) {
    showToast(check.message, 5000);
    FocusDeskFileDrop.clear(input); // The same file chosen again must count as a choice.
    return;
  }

  const files = Array.from(input.files);
  const btn = document.getElementById("uploadDocBtn");
  btn.disabled = true;
  btn.textContent = "Đang tải lên...";

  // 1. Nếu đang offline hoàn toàn -> enqueue vào upload_queue của IndexedDB
  if (!navigator.onLine && window.FocusDeckDB) {
    try {
      for (const f of files) {
        const sha256 = await computeFileSHA256(f);
        await FocusDeckDB.enqueueUpload(f, subjectId, f.name, sha256, null, snap.user);
      }
      FocusDeskSession.commitIfCurrent(snap, () => {
        if (state.detailSubjectId === subjectId) { if (window.FocusDeskFileDrop) FocusDeskFileDrop.clear(input); else input.value = ""; }
        showToast(`Chờ đồng bộ: Đã lưu ${files.length} file vào bộ nhớ thiết bị.`, 4500);
        if (window.FocusDeckSync) FocusDeckSync.updateStatusUI();
      });
      return;
    } catch (offErr) {
      if (!FocusDeskSession.isCurrent(snap)) return;
      showToast("Lỗi lưu file ngoại tuyến: " + offErr.message, 5000);
      return;
    } finally {
      releaseButton("uploadDocBtn", btnSnap);
    }
  }

  try {
    const sent = [];
    for (const f of files) {
      const sha256 = await computeFileSHA256(f);
      const uploadId = newUploadId();

      try {
        sent.push(await sendDocument(f, subjectId, sha256, uploadId, snap));
      } catch (uploadErr) {
        // Mạng ngắt hoặc đã đổi tài khoản -> lưu vào upload_queue của người đã chọn file
        if (window.FocusDeckDB && !FocusDeskDesktop.on) {
          await FocusDeckDB.enqueueUpload(f, subjectId, f.name, sha256, uploadId, snap.user);
          FocusDeskSession.commitIfCurrent(snap, () => {
            showToast(`Mất kết nối — đã lưu "${f.name}" vào hàng chờ đồng bộ.`, 4500);
            if (window.FocusDeckSync) FocusDeckSync.updateStatusUI();
          });
        } else {
          throw uploadErr;
        }
      }
    }

    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      if (state.detailSubjectId === subjectId) { if (window.FocusDeskFileDrop) FocusDeskFileDrop.clear(input); else input.value = ""; }
      renderUploadJobs();
      const known = sent.filter((id) => activeUploadJobs[id]?.existing).length;
      const taken = files.length - known;
      showToast([taken && `Đã tiếp nhận ${taken} tài liệu!`, known && `${known} tài liệu đã có sẵn trong môn.`].filter(Boolean).join(" "));
    })) return;
    startUploadPolling(); // Not awaited: the button is free as soon as the files are handed over.
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err.message, 5000);
  } finally {
    releaseButton("uploadDocBtn", btnSnap);
  }
}

async function handleDeleteDoc(docId, listSubjectId, name = "") {
  const snap = FocusDeskSession.snapshot();
  const subjectId = listSubjectId != null ? Number(listSubjectId) : state.detailSubjectId;
  const sure = await askConfirm(name ? `Xóa tài liệu “${name}”?` : "Xóa tài liệu này?", "Các câu hỏi đã tạo từ tài liệu này vẫn được giữ lại.", "Xóa");
  if (!sure || !FocusDeskSession.isCurrent(snap)) return;
  try {
    await api(`/api/documents/${docId}?subject_id=${encodeURIComponent(subjectId)}`, { method: "DELETE" }, snap);
    if (window.FocusDeckDB) {
      FocusDeckDB.delete("documents", docId, snap.owner).catch(() => {});
    }
    if (!FocusDeskSession.isCurrent(snap)) return;
    await loadDetailDocs(subjectId);
    await FocusDeskSession.continueIfCurrent(snap, () => loadDetailQuestions(subjectId, state.detailChapterFilter || ""));
    await refreshAll();
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã xóa tài liệu.");
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err.message);
  }
}

async function handleDeleteCurrentSubject() {
  const snap = FocusDeskSession.snapshot();
  const currentId = state.detailSubjectId;
  const sure = await askConfirm("Xóa môn học này?", "Toàn bộ tài liệu, câu hỏi và ghi chú của môn cũng bị xóa, không lấy lại được.", "Xóa môn");
  if (!sure || !FocusDeskSession.isCurrent(snap)) return;
  try {
    await api(`/api/subjects/${currentId}`, { method: "DELETE" }, snap);
    if (window.FocusDeckDB) {
      FocusDeckDB.delete("subjects", currentId, snap.owner).catch(() => {});
    }
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      if (state.detailSubjectId === currentId) closeModal("subjectDetailModal");
    })) return;
    await refreshAll();
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã xóa môn học.");
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err.message);
  }
}

function goToSubjectPath() {
  const subjectId = state.detailSubjectId;
  closeModal("subjectDetailModal");
  if (window._currentTabName === "path") selectPathSubject(subjectId);
  else openSubjectPathDirect(subjectId);
}

function fireConfetti(anchorEl) {
  let container = document.getElementById("confettiContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "confettiContainer";
    container.className = "confetti-container";
    document.body.appendChild(container);
  }
  const rect = anchorEl ? anchorEl.getBoundingClientRect() : { left: window.innerWidth / 2, top: window.innerHeight / 2, width: 0, height: 0 };
  const originX = rect.left + rect.width / 2;
  const originY = rect.top + rect.height / 2;

  const colors = ["#2F6B46", "#F2C14E", "#55645A", "#4D7C5B", "#C78E20", "#B4692E"];
  for (let i = 0; i < 28; i++) {
    const p = document.createElement("div");
    p.className = "confetti-particle";
    const size = Math.floor(Math.random() * 6) + 5;
    const color = colors[Math.floor(Math.random() * colors.length)];
    const angle = Math.random() * Math.PI * 2;
    const dist = Math.random() * 95 + 40;
    const dx = Math.cos(angle) * dist;
    const dy = Math.sin(angle) * dist - 25;
    const rot = (Math.random() - 0.5) * 540;

    p.style.width = `${size}px`;
    p.style.height = `${Math.random() > 0.4 ? size : size * 1.6}px`;
    p.style.backgroundColor = color;
    p.style.left = `${originX}px`;
    p.style.top = `${originY}px`;
    p.style.setProperty("--dx", `${dx}px`);
    p.style.setProperty("--dy", `${dy}px`);
    p.style.setProperty("--rot", `${rot}deg`);

    container.appendChild(p);
  }
  setTimeout(() => {
    if (container) container.innerHTML = "";
  }, 800);
}

// partIds: only questions of these parts of a document (CONTRACT C28).
function launchDaySession(...args) {
  return FocusDeskSession.waitedFor(openDaySession(...args));
}

async function openDaySession(subjectId, existingDayNumber, mode = null, stageDay = null, partIds = undefined, again = undefined) {
  const startId = ++_arenaStartSeq;
  const account = FocusDeskSession.snapshot();
  const snap = FocusDeskSession.snapshot(() => _arenaStartSeq === startId);
  showToast("Đang chuẩn bị câu hỏi và flashcard…", 5000);
  const activeMood = state.today_mood || "normal";
  const askedAt = Date.now();
  try {
    const res = await api(`/api/subjects/${subjectId}/sessions/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        day_number: existingDayNumber,
        mood: activeMood,
        phan_ids: partIds, again,
      }),
    }, snap);
    FocusDeskSession.commitIfCurrent(snap, () => document.getElementById("toast").classList.add("hidden")); // It would cover the lesson's buttons.

    if (window.FocusDeckDB) {
      if (Array.isArray(res.questions) && res.questions.length > 0) {
        saveQuestionsPreservingChapters(res.questions, snap).catch(() => {});
      }
      if (res.session && typeof FocusDeckDB.saveSessions === "function") {
        // The lesson opens without waiting for a slow store. The stored row also has the answers the server does not know yet.
        FocusDeckDB.saveSessions([res.session], account.owner, askedAt)
          .then(() => FocusDeckDB.get("sessions", res.session.id))
          .catch(() => null)
          .then((stored) => FocusDeskSession.commitIfCurrent(account, () => showSessionProgress(stored || res.session)));
      }
    }

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (!res.questions || res.questions.length === 0) {
        if (res.session && res.session.status === "completed") {
          if (!res.session.total_questions) return launchDaySession(subjectId, undefined, mode, stageDay, partIds); // Nobody had begun it: on to the new questions.
          showToast("Bài này đã hoàn thành!");
          loadPathPage({ preserveHint: true }).catch(() => {});
        } else {
          showToast("Không tạo được câu hỏi cho phiên này.");
        }
        return;
      }

      _openSessionArena(subjectId, res.session, res.questions, mode, stageDay);

      if (res.newly_generated > 0) {
        showToast(`Đã sinh ${res.newly_generated} câu mới (${res.daily_gen_used}/${res.daily_gen_limit} hôm nay).`);
      }
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    if (err.code === "DONE_TODAY") return FocusDeskDoneToday.show(err.message, [subjectId, existingDayNumber, mode, stageDay, partIds]);
    const isNetworkError = !navigator.onLine || !err.status || err.status >= 502;
    if (isNetworkError && partIds) {
      FocusDeskSession.commitIfCurrent(snap, () => showToast("Không kết nối được máy chủ. Hãy thử lại.", 4500));
      return;
    }
    if (isNetworkError && window.FocusDeckDB) {
      if (window.FocusDeskDeviceRole && !window.FocusDeskDeviceRole.mayWorkOffline()) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          showToast("Thiết bị thứ hai chỉ làm bài khi có mạng — không thể mở bài từ dữ liệu đã lưu.", 4500);
        });
        return;
      }
      try {
        const cachedSessions = await getCachedSessionsForSubject(subjectId);
        if (!FocusDeskSession.isCurrent(snap)) return;
        if (window.FocusDeskDayLock) {
          const lockCheck = FocusDeskDayLock.checkDayAccess(cachedSessions, existingDayNumber);
          if (!lockCheck.allowed) {
            FocusDeskSession.commitIfCurrent(snap, () => showToast(lockCheck.reason, 4500));
            return;
          }
          const targetSess = cachedSessions.find((s) => Number(s.day_number) === Number(lockCheck.targetDay));
          if (targetSess) {
            const [allQs, pendingEvents, pendingIds] = await Promise.all([
              FocusDeckDB.getQuestions(subjectId),
              typeof FocusDeckDB.getPendingSyncEvents === "function"
                ? FocusDeckDB.getPendingSyncEvents(snap.user).catch(() => [])
                : Promise.resolve([]),
              FocusDeckDB.getPendingAnswerQuestionIds(snap.user),
            ]);
            if (!FocusDeskSession.isCurrent(snap)) return;
            const answeredInSessionIds = new Set();
            for (const ev of pendingEvents || []) {
              if (!ev || ev.type !== "answer" || !ev.payload || !ev.payload.question_id) continue;
              const sameSession = Number(ev.payload.session_id) === Number(targetSess.id);
              const sinceCreated = Boolean(
                targetSess.created_at && ev.client_ts && String(ev.client_ts) >= String(targetSess.created_at)
              );
              if (sameSession || sinceCreated) {
                answeredInSessionIds.add(Number(ev.payload.question_id));
              }
            }
            const repaired = window.StudySession
              ? await StudySession.repairSessionForReopen(FocusDeckDB, targetSess)
              : { session: targetSess, knownQuestionIds: [], changed: false };
            if (!FocusDeskSession.isCurrent(snap)) return;
            const baseSess = repaired.session;
            for (const qid of repaired.knownQuestionIds) {
              answeredInSessionIds.add(Number(qid));
            }
            const todayStr = localToday();
            const reopenResult = FocusDeskDayLock.selectOfflineReopenQuestions(
              allQs,
              baseSess,
              todayStr,
              answeredInSessionIds,
              pendingIds
            );
            const sessionToUse = { ...baseSess };
            if (reopenResult.changed) {
              sessionToUse.total_questions = reopenResult.adjustedTotal;
              if (reopenResult.shouldComplete) {
                sessionToUse.status = "completed";
                if (!sessionToUse.completed_at) sessionToUse.completed_at = new Date().toISOString();
              }
            }
            if ((repaired.changed || reopenResult.changed) && typeof FocusDeckDB.saveSessions === "function") {
              // Computed from the stored row, so it already has every answer of this device.
              await FocusDeckDB.put("sessions", sessionToUse, snap.owner).catch(() => {});
            }
            if (reopenResult.shouldComplete) {
              FocusDeskSession.commitIfCurrent(snap, () => {
                showSessionProgress(sessionToUse);
                showToast("Bài này đã hoàn thành!", 3000);
                loadPathPage({ preserveHint: true }).catch(() => {});
              });
              return;
            }
            const sessQs = reopenResult.questions.map((q) => normalizeQuestionForArena({ ...q }));
            if (sessQs.length > 0) {
              FocusDeskSession.commitIfCurrent(snap, () => {
                showSessionProgress(sessionToUse);
                _openSessionArena(subjectId, sessionToUse, sessQs, mode, stageDay);
                showToast("Đang mở bài từ dữ liệu đã tải.", 3000);
              });
              return;
            }
          }
        }
        FocusDeskSession.commitIfCurrent(snap, () => {
          showToast("Server không truy cập được — không thể tạo bài mới khi ngoại tuyến.", 4500);
        });
        return;
      } catch (_) {}
    }
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast(err.message, 4500);
      if (err.code === "DAY_LOCKED") {
        loadPathPage({ preserveHint: true }).catch(() => {});
      }
    });
  }
}

// stageDay: the study day of the rail stage it was opened from; every other lesson is today's.
function _openSessionArena(subjectId, session, questions, mode = null, stageDay = null) {
  const normalizedQuestions = (questions || []).map((q) => normalizeQuestionForArena({ ...q }));
  const initialMode = mode === "quiz" || mode === "flashcard" ? mode : null;
  state.arena = StudySession.create({
    subjectId,
    sessionId: session.id,
    seedRow: session,
    questions: normalizedQuestions,
    mode: initialMode,
  });
  const subject = state.subjects.find((s) => Number(s.id) === Number(subjectId));
  state.arena.studyDay = stageDay || FocusDeskRail.studyDay(subject, localToday());

  openModal("studyModal");
  renderArenaCard({ focusMain: true });
}

async function startFreeFlashcards(subjectId) {
  const startId = ++_arenaStartSeq;
  const snap = FocusDeskSession.snapshot(() => _arenaStartSeq === startId);
  let cards = [];
  try {
    cards = await api(`/api/subjects/${subjectId}/flashcards`, {}, snap);
    if (window.FocusDeckDB && Array.isArray(cards)) {
      saveQuestionsPreservingChapters(cards, snap).catch(() => {});
    }
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    const isNetworkError = !navigator.onLine || !err.status || err.status >= 502;
    if (isNetworkError && window.FocusDeskDeviceRole && !window.FocusDeskDeviceRole.mayWorkOffline()) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        showToast("Thiết bị thứ hai chỉ làm bài khi có mạng — không thể mở flashcard từ dữ liệu đã lưu.", 4500);
      });
      return;
    }
    if (window.FocusDeckDB) {
      try {
        cards = await FocusDeckDB.getQuestions(subjectId);
      } catch (_) {}
    }
    if (!cards || !cards.length) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        showToast(err.message || "Chưa có flashcard nào để ôn tập.");
      });
      return;
    }
  }

  FocusDeskSession.commitIfCurrent(snap, () => {
    if (!cards.length) {
      showToast("Chưa có flashcard nào. Hãy học Ngày 0 trước để có thẻ!");
      return;
    }
    state.arena = StudySession.create({
      subjectId,
      sessionId: null,
      seedRow: null,
      questions: cards.map((q) => normalizeQuestionForArena({ ...q })),
      mode: "flashcard",
    });
    openModal("studyModal");
    renderArenaCard({ focusMain: true });
  });
}

function hidePracticeHint() {
  const hintEl = document.getElementById("practiceHint");
  if (!hintEl) return;
  hintEl.textContent = "";
  hintEl.classList.add("hidden");
}

function showPracticeHint(message) {
  const hintEl = document.getElementById("practiceHint");
  if (hintEl) {
    hintEl.textContent = message;
    hintEl.classList.remove("hidden");
  }
  showToast(message, 4000);
}

function isQuestionAnsweredLocal(q) {
  if (!q) return false;
  if (q.last_result !== null && q.last_result !== undefined && String(q.last_result).trim() !== "") {
    return true;
  }
  if (Number(q.wrong_count || 0) > 0) return true;
  if (Number(q.repetitions || 0) > 0) return true;
  return false;
}

function normalizeQuestionForArena(q) {
  if (!q) return q;
  if (!Array.isArray(q.options) && typeof q.options_json === "string") {
    try {
      q.options = JSON.parse(q.options_json);
    } catch (_) {
      q.options = [];
    }
  }
  if (!Array.isArray(q.options)) {
    q.options = [];
  }
  return q;
}

// The same rule as one_per_idea in backend/app/logic/practice.py: one question for each sentence of a document.
function onePerIdeaLocal(questions) {
  const taken = new Set();
  return questions.filter((q) => {
    const idea = q.origin === "luat" ? String(q.source_excerpt || "").trim().split(/\s+/).join(" ").toLowerCase() : "";
    if (idea && taken.has(idea)) return false;
    taken.add(idea);
    return true;
  });
}

function selectPracticeQuestionsLocal(questions, size = 10) {
  const limit = Math.max(1, Math.min(Number(size) || 10, 20));
  const seen = new Set();
  const wrongBucket = [];
  const answeredBucket = [];

  for (const raw of questions || []) {
    if (!raw || raw.id === null || raw.id === undefined) continue;
    const qId = Number(raw.id);
    if (seen.has(qId)) continue;
    if (Number(raw.is_reported || 0) !== 0) continue;
    if (!isQuestionAnsweredLocal(raw)) continue;

    seen.add(qId);
    const item = normalizeQuestionForArena({ ...raw });
    if (Number(item.wrong_count || 0) > 0) {
      wrongBucket.push(item);
    } else {
      answeredBucket.push(item);
    }
  }

  const compareOldest = (a, b) => {
    const tsA = String(a.created_at || "").trim().replace("T", " ");
    const tsB = String(b.created_at || "").trim().replace("T", " ");
    if (tsA !== tsB) return tsA < tsB ? -1 : 1;
    return Number(a.id || 0) - Number(b.id || 0);
  };

  wrongBucket.sort((a, b) => {
    const diffWrong = Number(b.wrong_count || 0) - Number(a.wrong_count || 0);
    if (diffWrong !== 0) return diffWrong;
    return compareOldest(a, b);
  });
  answeredBucket.sort(compareOldest);

  return onePerIdeaLocal(wrongBucket.concat(answeredBucket)).slice(0, limit);
}

function openPracticeArena(questions, subjectId, usedOffline, mode = null) {
  hidePracticeHint();
  const initialMode = mode === "quiz" || mode === "flashcard" ? mode : null;
  state.arena = StudySession.create({
    subjectId,
    sessionId: -1,
    seedRow: { id: -1, offline: Boolean(usedOffline) },
    questions: questions.map((item) => normalizeQuestionForArena({ ...item })),
    mode: initialMode,
  });

  openModal("studyModal");
  renderArenaCard({ focusMain: true });
}

async function startPracticeSession(mode = null) {
  const startId = ++_arenaStartSeq;
  const snap = FocusDeskSession.snapshot(() => _arenaStartSeq === startId);
  hidePracticeHint();
  const subjectId = state.activeSubjectId;
  const query = subjectId ? `?subject_id=${encodeURIComponent(subjectId)}` : "";
  const url = `/api/practice${query}`;

  if (navigator.onLine) {
    try {
      if (window.FocusDeckSync) {
        if (FocusDeckSync.isSyncing && FocusDeckSync._syncPromise) {
          await FocusDeckSync._syncPromise.catch(() => {});
        }
        if (!FocusDeskSession.isCurrent(snap)) return;
        await FocusDeckSync.sync(false, { skipRefresh: true });
      } else {
        await flushPendingSyncBeforeRefresh();
      }
      if (!FocusDeskSession.isCurrent(snap)) return;
      const res = await api(url, {}, snap);
      if (!FocusDeskSession.isCurrent(snap)) return;
      if (res && Array.isArray(res.questions) && res.questions.length > 0) {
        if (window.FocusDeckDB) {
          await saveQuestionsPreservingChapters(res.questions, snap);
        }
        FocusDeskSession.commitIfCurrent(snap, () => {
          openPracticeArena(res.questions, subjectId, false, mode);
        });
        return;
      }
      const reason =
        (res && res.empty_reason) ||
        "Chưa có câu hỏi nào đã trả lời để luyện tập lại. Hãy làm ít nhất 1 câu trong phiên học ngày trước nhé!";
      FocusDeskSession.commitIfCurrent(snap, () => {
        showPracticeHint(reason);
      });
      return;
    } catch (err) {
      if (!FocusDeskSession.isCurrent(snap)) return;
      if (err && (err.status === 401 || err.status === 403 || err.status === 400)) {
        showToast(err.message);
        return;
      }
    }
  }

  if (!FocusDeskSession.isCurrent(snap)) return;

  if (window.FocusDeskDeviceRole && !window.FocusDeskDeviceRole.mayWorkOffline()) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      showPracticeHint("Thiết bị thứ hai chỉ làm bài khi có mạng — không thể luyện tập từ dữ liệu đã lưu.");
    });
    return;
  }

  if (!window.FocusDeckDB) {
    showPracticeHint("Không kết nối được máy chủ và trình duyệt không hỗ trợ lưu trữ ngoại tuyến IndexedDB.");
    return;
  }

  let localPool = [];
  try {
    localPool = await FocusDeckDB.getQuestions(subjectId);
  } catch (_) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      showPracticeHint("Không đọc được dữ liệu ngoại tuyến trong IndexedDB.");
    });
    return;
  }

  const selected = selectPracticeQuestionsLocal(localPool, 10);
  FocusDeskSession.commitIfCurrent(snap, () => {
    if (selected.length > 0) {
      openPracticeArena(selected, subjectId, true, mode);
      return;
    }

    if (!localPool || localPool.length === 0) {
      showPracticeHint(
        "Đang ngoại tuyến và thiết bị chưa có dữ liệu câu hỏi đã tải về cho môn này. Hãy kết nối máy chủ để đồng bộ trước."
      );
    } else {
      showPracticeHint(
        "Đang ngoại tuyến: dữ liệu đã tải chưa có câu hỏi nào đã trả lời để luyện tập lại (câu chưa làm và câu bị báo cáo được bỏ qua)."
      );
    }
  });
}

// Quiz & Study Arena rendering lives in /js/views/quiz.js.

async function closeStudyArena() {
  const snap = FocusDeskSession.snapshot();
  const closingSession = state.arena;
  if (window.FocusDeskFlashcard) window.FocusDeskFlashcard.detach();
  if (window.FocusDeskStudyCards) window.FocusDeskStudyCards.detach();
  closeModal("studyModal");
  await StudySession.waitPendingSaves(closingSession);
  if (!FocusDeskSession.isCurrent(snap)) return;
  await flushPendingSyncBeforeRefresh();
  if (!FocusDeskSession.isCurrent(snap)) return;
  await refreshAll().catch(() => {});
  if (!FocusDeskSession.isCurrent(snap) || state.arena !== closingSession) return;
  const activePage = document.querySelector(".page.active");
  if (activePage && activePage.id === "page-path") {
    await FocusDeskSession.continueIfCurrent(snap, () => loadPathPage({ preserveHint: true }));
  } else if (activePage && activePage.id === "page-profile") {
    await loadProfile();
  }
}

function saveArenaCurrentQuestionToNote() {
  if (!state.arena || !state.arena.questions || state.arena.index >= state.arena.questions.length) return;
  const q = state.arena.questions[state.arena.index];
  if (q && q.id !== undefined && q.id !== null) {
    return saveQuestionToNote(Number(q.id));
  }
}

function saveQuestionToNote(questionId) {
  return FocusDeskSession.keep(storeQuestionAsNote(questionId));
}

async function storeQuestionAsNote(questionId) {
  const session = state.arena;
  if (isStaleArena(session)) return leaveStaleArena();
  const snap = FocusDeskSession.snapshot();
  const q = session.questions.find((item) => item.id === questionId);
  if (!q) {
    showToast("Lưu Note thất bại: không tìm thấy câu hỏi.");
    return;
  }

  const rawFront = q.flashcard_front || q.question || "Ghi chú câu hỏi";
  const title = rawFront.slice(0, 75) + (rawFront.length > 75 ? "..." : "");
  const options = Array.isArray(q.options) ? q.options : [];
  const correctOpt = options[q.correct_index] ?? "";
  const contentMd =
    `### Câu hỏi\n${q.question || ""}\n\n` +
    `**Đáp án đúng:** ${correctOpt}\n\n` +
    `### Giải thích\n${q.explanation || ""}\n` +
    (q.source_excerpt ? `\n> Trích dẫn tài liệu: ${q.source_excerpt}\n` : "");

  const subjectId = q.subject_id || state.arena.subjectId || state.activeSubjectId;
  const clientTs = new Date().toISOString();
  const clientId = window.FocusDeckDB ? FocusDeckDB.uuid() : "note-" + Date.now();
  const saveBtn = document.getElementById("arenaSaveNoteBtn");
  if (saveBtn) saveBtn.disabled = true;

  try {
    if (!navigator.onLine && window.FocusDeckDB) {
      throw Object.assign(new Error("Offline"), { status: 0 });
    }
    const savedNote = await api("/api/notes", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        subject_id: subjectId,
        title,
        content_md: contentMd,
        source_question_id: q.id, client_id: clientId,
      }),
    }, snap);
    if (window.FocusDeckDB && savedNote) {
      FocusDeckDB.saveNotes([savedNote], snap.owner).catch(() => {});
    }
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã lưu câu hỏi & giải thích sang trang Note!");
    });
  } catch (err) {
    // After a change of account no message can ask for another try, so the note is kept whatever the error.
    const keep = !FocusDeskDesktop.on && (!navigator.onLine || !err.status || err.status >= 502 || !FocusDeskSession.isCurrent(snap));
    if (keep && window.FocusDeckDB) {
      const localNote = {
        id: Date.now(),
        subject_id: subjectId,
        title,
        content_md: contentMd,
        source_question_id: q.id,
        client_id: clientId,
        client_ts: clientTs,
        created_at: clientTs,
        updated_at: clientTs,
      };
      let noteStored = false;
      try {
        noteStored = await FocusDeckDB.put("notes", localNote, snap.owner);
        const eventId = FocusDeckDB.uuid();
        await FocusDeckDB.enqueueSyncEvent(
          "note_upsert",
          {
            id: localNote.id,
            client_id: clientId,
            subject_id: subjectId,
            title,
            content_md: contentMd,
            source_question_id: q.id,
          },
          clientTs,
          eventId,
          snap.user
        );
        FocusDeskSession.commitIfCurrent(snap, () => {
          showToast("Đang ngoại tuyến — đã lưu Note cục bộ, sẽ đồng bộ sau!");
        });
        return;
      } catch (_) {
        if (noteStored) {
          await FocusDeckDB.delete("notes", localNote.id, snap.owner).catch(() => {});
        }
        FocusDeskSession.commitIfCurrent(snap, () => {
          showToast("Lưu Note thất bại: không thể lưu vào bộ nhớ cục bộ.");
        });
        return;
      }
    }
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err && err.message ? `Lưu Note thất bại: ${err.message}` : "Lưu Note thất bại.");
  } finally {
    if (saveBtn && saveBtn.isConnected) saveBtn.disabled = false;
  }
}

function syncSubjectDropdowns() {
  const selectEl = document.getElementById("noteSubjectSelect");
  const curSelected = selectEl.value; // An open note keeps the subject chosen for it.

  selectEl.innerHTML = state.subjects
    .map((s) => `<option value="${s.id}">${escapeHtml(s.name)}</option>`)
    .join("");
  if (curSelected) selectEl.value = curSelected;
  if (typeof renderNoteFilterChips === "function") renderNoteFilterChips(window._cachedNotes || []);
}

function openSettingsModal() {
  if (FocusDeskDesktop.on) return FocusDeskProfilePage.paper("hoc");
  if (state.bootstrap) {
    document.getElementById("settingDailyLimit").value = state.bootstrap.daily_gen_limit;
    document.getElementById("settingQps").value = state.bootstrap.questions_per_session;
  }
  renderSettingsQuota();
  FocusDeskSound.show();
  openModal("settingsModal");
}

async function handleSaveSettings(e) {
  e.preventDefault();
  const snap = FocusDeskSession.snapshot();
  try {
    await api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        daily_gen_limit: Number(document.getElementById("settingDailyLimit").value),
        questions_per_session: Number(document.getElementById("settingQps").value),
      }),
    }, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      closeModal("settingsModal");
    })) return;
    await refreshAll();
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã lưu cài đặt học tập!");
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast(err.message);
  }
}

window.addEventListener("DOMContentLoaded", () => FocusDeskOpening.start());
window.addEventListener("resize", () => {
  updateNavIndicator();
  syncHomeSearchPlaceholder();
  const isCompact = window.innerWidth < 900;
  if (isCompact !== lastHomeCompactViewport) {
    renderHomeGrid();
  }
});
