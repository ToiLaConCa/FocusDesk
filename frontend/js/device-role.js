/**
 * FocusDeskDeviceRole - Primary vs second device state, /api/auth/primary-device sync,
 * /api/health answer gate for second devices, Profile role UI, and waiting-answers notice.
 */
(function (root) {
  "use strict";

  const ROLE_PREFIX = "focusdesk_device_role_v1:";
  const HEALTH_TIMEOUT_MS = 2000;
  const ROLE_AGE_MS = 30000;
  let _askedAt = 0;

  function hasToken() {
    return Boolean(root.localStorage && root.localStorage.getItem("auth_token"));
  }

  function currentUserKey() {
    if (!hasToken()) return null;
    if (root.FocusDeckDB && typeof root.FocusDeckDB.currentUserId === "function") {
      const uid = root.FocusDeckDB.currentUserId();
      if (uid) return String(uid);
    }
    try {
      const raw = root.localStorage.getItem("auth_user");
      const user = raw ? JSON.parse(raw) : null;
      if (user && (user.id || user.username)) {
        return String(user.id || user.username);
      }
    } catch (_) {}
    return null;
  }

  function getRole(userKey) {
    const key = userKey !== undefined ? userKey : currentUserKey();
    if (!key || !root.localStorage) return null;
    const val = root.localStorage.getItem(ROLE_PREFIX + key);
    return val === "primary" || val === "secondary" ? val : null;
  }

  function setRole(role, userKey) {
    const key = userKey !== undefined ? userKey : currentUserKey();
    if (!key || !root.localStorage) return;
    if (role === "primary" || role === "secondary") {
      root.localStorage.setItem(ROLE_PREFIX + key, role);
    } else {
      root.localStorage.removeItem(ROLE_PREFIX + key);
    }
  }

  function mayWorkOffline(userKey) {
    return FocusDeskDesktop.on || getRole(userKey) === "primary";
  }

  function normalizeDeviceUuid(raw) {
    if (!raw || typeof raw !== "string") return "";
    return raw.trim().replace(/^dev-/i, "").toLowerCase();
  }

  async function getDeviceUuid() {
    if (root.FocusDeckDB && typeof root.FocusDeckDB.getDeviceId === "function") {
      const raw = await root.FocusDeckDB.getDeviceId();
      const normalized = normalizeDeviceUuid(raw);
      if (normalized) return normalized;
    }
    return "";
  }

  async function refresh(snap) {
    if (FocusDeskDesktop.on || !hasToken() || typeof root.api !== "function") return null;
    const activeSnap = snap || (root.FocusDeskSession ? root.FocusDeskSession.snapshot() : null);
    if (!activeSnap || !activeSnap.token) return null;
    const userKey = activeSnap.user || currentUserKey();
    if (!userKey) return null;

    _askedAt = Date.now();
    return (async () => {
      try {
        const deviceId = await getDeviceUuid();
        if (!deviceId) return null;
        if (root.FocusDeskSession && !root.FocusDeskSession.isCurrent(activeSnap)) return null;

        const res = await root.api(
          "/api/auth/primary-device",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ device_id: deviceId }),
          },
          activeSnap
        );
        if (!res || typeof res.primary !== "boolean") return null;

        const role = res.primary ? "primary" : "secondary";
        const committed = root.FocusDeskSession.commitIfCurrent(activeSnap, () => {
          setRole(role, userKey);
          renderProfileCard();
        });
        if (committed) {
          updateWaitingAnswersNotice().catch(() => {});
        }
        return role;
      } catch (_) {
        return null;
      }
    })();
  }

  function refreshIfOld(snap) {
    if (Date.now() - _askedAt > ROLE_AGE_MS) refresh(snap);
  }

  async function claimPrimary(password, snap) {
    const activeSnap = snap || (root.FocusDeskSession ? root.FocusDeskSession.snapshot() : null);
    const userKey = activeSnap?.user || currentUserKey();
    if (!activeSnap || !activeSnap.token || !userKey) {
      throw new Error("Bạn cần đăng nhập trước khi đặt máy chính.");
    }
    const deviceId = await getDeviceUuid();
    if (!deviceId) {
      throw new Error("Không xác định được mã thiết bị trên trình duyệt này.");
    }
    const res = await root.api(
      "/api/auth/primary-device",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device_id: deviceId, password: String(password || "") }),
      },
      activeSnap
    );
    if (res && res.primary === true) {
      const committed = root.FocusDeskSession.commitIfCurrent(activeSnap, () => {
        setRole("primary", userKey);
        renderProfileCard();
      });
      if (committed) {
        updateWaitingAnswersNotice().catch(() => {});
      }
      return true;
    }
    return false;
  }

  async function checkHealthBeforeAnswer() {
    if (mayWorkOffline()) {
      return { allowed: true };
    }
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS) : null;
    try {
      const res = await fetch("/api/health", {
        method: "GET",
        cache: "no-store",
        signal: controller ? controller.signal : undefined,
      });
      if (!res.ok) {
        return {
          allowed: false,
          reason: `Thiết bị thứ hai chỉ làm bài khi có mạng (máy chủ trả về ${res.status}).`,
        };
      }
      const data = await res.json();
      if (!data || data.ok !== true) {
        return {
          allowed: false,
          reason: "Thiết bị thứ hai chỉ làm bài khi có mạng — máy chủ chưa sẵn sàng.",
        };
      }
      return { allowed: true };
    } catch (err) {
      const timedOut = Boolean(controller && controller.signal.aborted);
      return {
        allowed: false,
        reason: timedOut
          ? "Thiết bị thứ hai chỉ làm bài khi có mạng — hết thời gian chờ máy chủ (2 giây)."
          : "Thiết bị thứ hai chỉ làm bài khi có mạng — không thể kết nối máy chủ.",
      };
    } finally {
      if (timer) clearTimeout(timer); // Only now: the time limit covers the whole reply.
    }
  }

  function renderProfileCard() {
    const badgeEl = document.getElementById("profileDeviceRoleBadge");
    const descEl = document.getElementById("profileDeviceRoleDesc");
    const formWrap = document.getElementById("claimPrimaryFormWrap");
    if (!badgeEl || !descEl) return;

    const role = getRole();
    if (role === "primary") {
      badgeEl.className = "badge badge-accent";
      badgeEl.textContent = "Máy chính";
      descEl.textContent =
        "Đây là máy chính của tài khoản. Bạn có thể làm bài ngay cả khi không có mạng; câu trả lời sẽ tự đồng bộ khi có kết nối.";
      if (formWrap) formWrap.classList.add("hidden");
    } else {
      badgeEl.className = "badge";
      badgeEl.textContent = "Thiết bị thứ hai";
      descEl.textContent =
        role === "secondary"
          ? "Đây là thiết bị thứ hai — bạn chỉ làm bài được khi có kết nối tới máy chủ. Nếu muốn dùng máy này làm máy chính, hãy xác nhận mật khẩu bên dưới."
          : "Thiết bị này chưa liên hệ được máy chủ nên tạm hoạt động như thiết bị thứ hai (chỉ làm bài khi có mạng).";
      if (formWrap) formWrap.classList.remove("hidden");
    }
  }

  async function updateWaitingAnswersNotice() {
    const notice = document.getElementById("pendingAnswersNotice");
    if (!notice) return;

    const snap = root.FocusDeskSession ? root.FocusDeskSession.snapshot() : null;
    const userKey = snap ? snap.user : currentUserKey();
    if (!userKey || mayWorkOffline(userKey) || !root.FocusDeckDB) {
      notice.classList.add("hidden");
      notice.innerHTML = "";
      return;
    }

    try {
      const events = await root.FocusDeckDB.getPendingSyncEvents(userKey);
      if (snap && root.FocusDeskSession && !root.FocusDeskSession.isCurrent(snap)) return;
      const count = Array.isArray(events)
        ? events.filter((ev) => ev && ev.type === "answer").length
        : 0;
      if (count <= 0) {
        notice.classList.add("hidden");
        notice.innerHTML = "";
        return;
      }

      const iconHtml = root.FocusDeckIcons ? root.FocusDeckIcons.svg("clock") : "";
      notice.innerHTML = `
        <div class="app-notice-inner">
          <span class="inline-icon-label app-notice-text">
            ${iconHtml}
            <span>Thiết bị thứ hai đang có <strong>${count}</strong> câu trả lời chờ đồng bộ — sẽ tự động gửi khi có mạng.</span>
          </span>
          <button type="button" class="btn btn-sm btn-primary app-notice-btn" id="pendingAnswersSyncBtn" onclick="window.FocusDeckSync && FocusDeckSync.sync(true)">Gửi ngay</button>
        </div>
      `;
      notice.classList.remove("hidden");
    } catch (_) {}
  }

  root.FocusDeskDeviceRole = {
    getRole,
    setRole,
    mayWorkOffline,
    getDeviceUuid,
    refresh,
    refreshIfOld,
    claimPrimary,
    checkHealthBeforeAnswer,
    renderProfileCard,
    updateWaitingAnswersNotice,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
