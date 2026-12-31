/**
 * FocusDesk account: sign-in, setup, sign-out, device list, password, and primary-device actions.
 */

function updateAuthUI(user) {
  const topUsername = document.getElementById("topUsername");
  const topAvatarInitials = document.getElementById("topAvatarInitials");
  const accountUsername = document.getElementById("accountUsername");
  const accountUserId = document.getElementById("accountUserId");
  if (topUsername) {
    topUsername.textContent = user ? user.username : FocusDeskDesktop.on ? "" : "Đăng nhập";
  }
  if (topAvatarInitials) {
    topAvatarInitials.textContent = user ? getAvatarInitials(user.username) : "?";
  }
  if (accountUsername) {
    accountUsername.textContent = user ? user.username : "user-0";
  }
  if (accountUserId) {
    accountUserId.textContent = user ? (user.id || "user-0") : "user-0";
  }
  if (typeof renderProfile === "function") {
    renderProfile();
  }
}

function togglePasswordVisibility(inputId, btn) {
  const input = document.getElementById(inputId);
  if (!input) return;
  if (input.type === "password") {
    input.type = "text";
    btn.innerHTML = FocusDeckIcons.svg("eye-off");
    btn.setAttribute("title", "Ẩn mật khẩu");
  } else {
    input.type = "password";
    btn.innerHTML = FocusDeckIcons.svg("eye");
    btn.setAttribute("title", "Hiện mật khẩu");
  }
}

function syncAuthSetupLinkUI() {
  const wrap = document.getElementById("authSetupLinkWrap");
  if (wrap) {
    wrap.classList.toggle("hidden", state.serverHasAccount !== false);
  }
  if (state.serverHasAccount !== false) {
    const setupView = document.getElementById("authSetupView");
    if (setupView && !setupView.classList.contains("hidden")) {
      switchAuthMode("login");
    }
  }
}

async function checkServerAuthState() {
  const snap = FocusDeskSession.snapshot();
  try {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), 2000) : null;
    const res = await fetch("/api/health", {
      method: "GET",
      cache: "no-store",
      signal: controller ? controller.signal : FocusDeskSession.requestSignal(),
    });
    if (!res.ok) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        state.serverHasAccount = null;
        syncAuthSetupLinkUI();
      });
      return null;
    }
    const data = await res.json().catch(() => null);
    if (timer) clearTimeout(timer);
    const hasAccount = data && data.ok === true && typeof data.has_account === "boolean" ? data.has_account : null;
    FocusDeskSession.commitIfCurrent(snap, () => {
      state.serverHasAccount = hasAccount;
      syncAuthSetupLinkUI();
    });
    return hasAccount;
  } catch (_) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      state.serverHasAccount = null;
      syncAuthSetupLinkUI();
    });
    return null;
  }
}

function switchAuthMode(mode) {
  const loginView = document.getElementById("authLoginView");
  const setupView = document.getElementById("authSetupView");
  const title = document.getElementById("authModalTitle");
  if (mode === "setup" && state.serverHasAccount !== false) {
    mode = "login";
  }
  if (mode === "setup") {
    loginView.classList.add("hidden");
    setupView.classList.remove("hidden");
    if (title) title.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("settings")}<span>Thiết lập chủ máy (user-0)</span></span>`;
  } else {
    setupView.classList.add("hidden");
    loginView.classList.remove("hidden");
    if (title) title.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("lock")}<span>Đăng nhập FocusDesk</span></span>`;
  }
}

function openAuthModal(mode = "login") {
  if (FocusDeskDesktop.on) return window.location.reload(); // The door knows what is missing.
  state.serverHasAccount = null;
  syncAuthSetupLinkUI();
  switchAuthMode(mode === "setup" ? "login" : mode);
  const deviceInput = document.getElementById("authDeviceNameInput");
  if (deviceInput && !deviceInput.value) {
    deviceInput.value = getDefaultDeviceName();
  }
  openModal("authModal");
  return checkServerAuthState().then((hasAccount) => {
    if (mode === "setup" && hasAccount === false) {
      switchAuthMode("setup");
    }
    return hasAccount;
  });
}

async function openAccountModal() {
  if (FocusDeskDesktop.on) return switchTab("profile");
  if (!localStorage.getItem("auth_token")) {
    openAuthModal("login");
    return;
  }
  try {
    const stored = JSON.parse(localStorage.getItem("auth_user") || "null");
    if (stored) state.authUser = stored;
  } catch (_) {}
  const user = state.authUser || { username: "user-0", id: "user-0" };
  updateAuthUI(user);
  openModal("accountModal");
  await Promise.all([loadDeviceList(), loadUsageStats()]);
}

async function loadUsageStats() {
  const snap = FocusDeskSession.snapshot();
  try {
    const data = await api("/api/usage", {}, snap);
    FocusDeskSession.commitIfCurrent(snap, () => {
      const mbUsed = (data.storage_bytes / (1024 * 1024)).toFixed(1);
      const maxMb = Math.round((data.limits?.max_upload_bytes || 524288000) / (1024 * 1024));
      const storageEl = document.getElementById("usageStorageText");
      if (storageEl) storageEl.textContent = `${mbUsed} MB / ${maxMb} MB`;

      const subjEl = document.getElementById("usageSubjectsCount");
      if (subjEl) subjEl.textContent = `${data.subjects}/${data.limits?.max_subjects || 30}`;

      const docEl = document.getElementById("usageDocsCount");
      if (docEl) docEl.textContent = `${data.documents}`;

      const qEl = document.getElementById("usageQuestionsCount");
      if (qEl) qEl.textContent = `${data.questions}/${Math.round((data.limits?.max_questions || 20000) / 1000)}k`;
    });
  } catch (_) {}
}

// Order matters: no token while the cache changes hands, so nothing can read or write it in between.
async function signIn(token, user) {
  const userKey = String(user.id || user.username);
  resetInMemoryUserState({ clearAuth: true });
  renderAccountScreens();
  if (window.FocusDeckDB) await FocusDeckDB.openCache(FocusDeckDB.ownerOf(userKey, token)).catch(() => {});
  localStorage.setItem("auth_token", token);
  localStorage.setItem("auth_user", JSON.stringify(user));
  state.authToken = token;
  state.authUser = user;
}

// The server says who this sign-in is. Returns the snapshot to go on with, or null if the account changed.
async function adoptUser(user, snap) {
  const userKey = String(user.id || user.username);
  const previous = getAuthenticatedUserKey();
  const adopted = FocusDeskSession.commitIfCurrent(snap, () => {
    if (previous !== null && previous !== userKey) resetInMemoryUserState();
    localStorage.setItem("auth_user", JSON.stringify(user));
    state.authUser = user;
    updateAuthUI(user);
  });
  if (!adopted) return null;
  if (!window.FocusDeckDB || !snap.token) return snap;
  const owner = FocusDeckDB.ownerOf(userKey, snap.token);
  if (owner !== snap.owner) await FocusDeckDB.openCache(owner).catch(() => {});
  return { ...snap, user: userKey, owner };
}

// Another tab signed in or out: this tab still shows the other account, so start over.
window.addEventListener("storage", (event) => {
  if ((event.key === "auth_token" || event.key === null) && localStorage.getItem("auth_token") !== state.authToken) {
    // Nothing of the earlier account is shown or tapped while its unsaved work is being stored.
    document.body.style.display = "none";
    FocusDeskSession.storeWorkNow(3000).then(() => location.reload());
  }
});

async function handleLogin(e) {
  e.preventDefault();
  const username = document.getElementById("authUsernameInput").value.trim();
  const passwordInput = document.getElementById("authPasswordInput");
  const password = passwordInput.value;
  const deviceName = document.getElementById("authDeviceNameInput").value.trim() || getDefaultDeviceName();

  // Mật khẩu không bao giờ lưu trên máy: xóa ngay khỏi DOM input
  passwordInput.value = "";

  if (!username || !password) {
    showToast("Vui lòng nhập đầy đủ tên đăng nhập và mật khẩu.");
    return;
  }

  const snap = FocusDeskSession.snapshot();
  const btn = document.getElementById("authLoginBtn");
  btn.disabled = true;
  btn.textContent = "Đang đăng nhập...";

  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  try {
    let res;
    if (isMock) {
      res = {
        token: "mock_token_" + Math.random().toString(36).substring(2),
        expires_at: new Date(Date.now() + 60 * 86400000).toISOString(),
        user: { id: "user-0", username: username },
      };
    } else {
      res = await api("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password, device_name: deviceName }),
      }, snap);
    }

    if (res && res.token) {
      if (!FocusDeskSession.isCurrent(snap)) return;
      await signIn(res.token, res.user || { id: "user-0", username });
      const signedIn = FocusDeskSession.snapshot();
      FocusDeskSession.commitIfCurrent(signedIn, () => {
        state.serverHasAccount = true;
        syncAuthSetupLinkUI();
        updateAuthUI(state.authUser);
        closeModal("authModal");
        showToast(`Đăng nhập thành công! Xin chào ${escapeHtml(state.authUser.username)}.`);
      });
      if (!isMock && window.FocusDeskDeviceRole) {
        FocusDeskDeviceRole.refresh(signedIn);
      }
      await refreshAll();
      FocusDeskSession.continueIfCurrent(signedIn, () => { greetOnce(); }); // Signing in opens the day, as starting the app does.
      // The sign-out emptied the cache: bring the sessions, questions and notes back to this device.
      FocusDeskSession.continueIfCurrent(signedIn, () => window.FocusDeckSync?.sync().catch(() => {}));
    }
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast(err.message || "Đăng nhập thất bại. Vui lòng kiểm tra lại.", 4500);
    });
  } finally {
    FocusDeskSession.commitIfCurrent(FocusDeskSession.snapshot(), () => {
      btn.disabled = false;
      btn.textContent = "Đăng nhập";
    });
  }
}

async function handleSetup(e) {
  e.preventDefault();
  const username = document.getElementById("authSetupUsernameInput").value.trim();
  const pwdInput = document.getElementById("authSetupPasswordInput");
  const confirmInput = document.getElementById("authSetupConfirmInput");
  const password = pwdInput.value;
  const confirm = confirmInput.value;

  // Xóa mật khẩu ngay lập tức
  pwdInput.value = "";
  confirmInput.value = "";

  if (!username) {
    showToast("Vui lòng nhập tên đăng nhập chủ máy.");
    return;
  }
  if (password.length < 10) {
    showToast("Mật khẩu phải có tối thiểu 10 ký tự bảo mật.");
    return;
  }
  if (password !== confirm) {
    showToast("Mật khẩu xác nhận không khớp.");
    return;
  }

  if (state.serverHasAccount !== false && !new URLSearchParams(window.location.search).get("mock")) {
    syncAuthSetupLinkUI();
    showToast("Hệ thống đã có tài khoản hoặc chưa liên hệ được máy chủ.", 4000);
    return;
  }

  const snap = FocusDeskSession.snapshot();
  const btn = document.getElementById("authSetupBtn");
  btn.disabled = true;
  btn.textContent = "Đang thiết lập...";

  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  try {
    let res;
    if (isMock) {
      res = {
        token: "mock_token_" + Math.random().toString(36).substring(2),
        expires_at: new Date(Date.now() + 60 * 86400000).toISOString(),
        user: { id: "user-0", username: username },
      };
    } else {
      res = await api("/api/auth/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      }, snap);
    }

    if (res && res.token) {
      if (!FocusDeskSession.isCurrent(snap)) return;
      await signIn(res.token, res.user || { id: "user-0", username });
      const signedIn = FocusDeskSession.snapshot();
      FocusDeskSession.commitIfCurrent(signedIn, () => {
        state.serverHasAccount = true;
        syncAuthSetupLinkUI();
        updateAuthUI(state.authUser);
        closeModal("authModal");
        showToast(`Thiết lập tài khoản chủ máy thành công! Xin chào ${escapeHtml(state.authUser.username)}.`);
      });
      if (!isMock && window.FocusDeskDeviceRole) {
        FocusDeskDeviceRole.refresh(signedIn);
      }
      await refreshAll();
      FocusDeskSession.continueIfCurrent(signedIn, () => { greetOnce(); }); // Signing in opens the day, as starting the app does.
      // The data of the time before the account comes to this device.
      FocusDeskSession.continueIfCurrent(signedIn, () => window.FocusDeckSync?.sync().catch(() => {}));
    }
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (err && err.code === "ALREADY_SETUP") {
        state.serverHasAccount = true;
        syncAuthSetupLinkUI();
      }
      showToast(err.message || "Thiết lập thất bại. Vui lòng thử lại.", 4500);
    });
  } finally {
    FocusDeskSession.commitIfCurrent(FocusDeskSession.snapshot(), () => {
      btn.disabled = false;
      btn.textContent = "Tạo tài khoản & Bắt đầu";
    });
  }
}

async function handleLogout() {
  const snap = FocusDeskSession.snapshot();
  if (!(await askConfirm("Đăng xuất khỏi thiết bị này?", "", "Đăng xuất")) || !FocusDeskSession.isCurrent(snap)) return;
  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  if (!isMock) {
    try {
      await api("/api/auth/logout", { method: "POST" }, snap);
    } catch (_) {
      // Ignore error
    }
  }
  if (!FocusDeskSession.isCurrent(snap)) return;
  await clearPerUserCacheAndState({ clearAuth: true });
  if (localStorage.getItem("auth_token") !== null) return;
  FocusDeskSession.commitIfCurrent(FocusDeskSession.snapshot(), () => {
    closeModal("accountModal");
    openAuthModal("login");
    showToast("Đã đăng xuất thành công.");
  });
}

async function loadDeviceList() {
  const snap = FocusDeskSession.snapshot();
  const container = document.getElementById("accountDeviceList");
  if (!container) return;
  container.innerHTML = `<div class="muted" style="font-size:0.85rem;">Đang tải danh sách thiết bị...</div>`;

  const isMock = new URLSearchParams(window.location.search).get("mock") === "1";
  try {
    let devices;
    if (isMock) {
      devices = [
        {
          id: 1,
          device_name: getDefaultDeviceName(),
          created_at: new Date().toISOString().replace("T", " ").substring(0, 16),
          is_current: true,
        },
      ];
    } else {
      try {
        devices = await api("/api/auth/devices", {}, snap);
      } catch (apiErr) {
        if (apiErr.status === 404) {
          devices = [
            {
              id: 1,
              device_name: getDefaultDeviceName(),
              created_at: new Date().toISOString().replace("T", " ").substring(0, 16),
              is_current: true,
            },
          ];
        } else {
          throw apiErr;
        }
      }
    }

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (!Array.isArray(devices) || devices.length === 0) {
        container.innerHTML = `<div class="muted" style="font-size:0.85rem;">Chưa có thiết bị nào khác được kết nối.</div>`;
        return;
      }

      container.innerHTML = devices
        .map((d) => {
          const iconName = (d.device_name || "").toLowerCase().includes("iphone") || (d.device_name || "").toLowerCase().includes("android") ? "smartphone" : "laptop";
          const dateStr = d.created_at ? escapeHtml(d.created_at) : "";
          return `
            <div class="device-item">
              <div>
                <div class="inline-icon-label" style="font-weight:700; font-size:0.88rem;">${FocusDeckIcons.svg(iconName)}<span>${escapeHtml(d.device_name || "Thiết bị không rõ")}</span></div>
                <div class="device-meta">Đăng nhập: ${dateStr}</div>
              </div>
              <div>
                ${
                  d.is_current
                    ? `<span class="badge badge-accent">Thiết bị này</span>`
                    : `<button class="btn btn-sm btn-danger-outline" onclick="handleRevokeDevice(${d.id})">Thu hồi</button>`
                }
              </div>
            </div>
          `;
        })
        .join("");
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      container.innerHTML = `<div class="muted" style="font-size:0.85rem; color:var(--danger-text-on-dark);">Không tải được danh sách: ${escapeHtml(err.message)}</div>`;
    });
  }
}

async function handleRevokeDevice(deviceId) {
  const snap = FocusDeskSession.snapshot();
  const sure = await askConfirm("Thu hồi quyền truy cập của thiết bị này?", "Thiết bị đó phải đăng nhập lại mới dùng tiếp được.", "Thu hồi");
  if (!sure || !FocusDeskSession.isCurrent(snap)) return;
  try {
    await api(`/api/auth/devices/${deviceId}`, { method: "DELETE" }, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã thu hồi thiết bị.");
    })) return;
    await loadDeviceList();
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Lỗi thu hồi: " + err.message);
    });
  }
}

async function handleChangePassword(e) {
  e.preventDefault();
  const snap = FocusDeskSession.snapshot();
  const oldInput = document.getElementById("accountOldPassword");
  const newInput = document.getElementById("accountNewPassword");
  const confirmInput = document.getElementById("accountConfirmPassword");
  const old = oldInput.value;
  const newPass = newInput.value;
  const confirm = confirmInput.value;

  oldInput.value = "";
  newInput.value = "";
  confirmInput.value = "";

  if (newPass.length < 10) {
    showToast("Mật khẩu mới phải có tối thiểu 10 ký tự.");
    return;
  }
  if (newPass !== confirm) {
    showToast("Mật khẩu xác nhận không khớp.");
    return;
  }

  const btn = document.getElementById("accountChangePwdBtn");
  btn.disabled = true;
  btn.textContent = "Đang đổi...";

  try {
    await api("/api/auth/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old, new: newPass }),
    }, snap);
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đổi mật khẩu thành công! Các thiết bị khác đã được đăng xuất.");
      const details = document.getElementById("changePasswordDetails");
      if (details) details.open = false;
    });
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      showToast(err.code === "INVALID_CREDENTIALS" ? "Mật khẩu hiện tại không đúng." : "Đổi mật khẩu thất bại: " + err.message);
    });
  } finally {
    releaseButton("accountChangePwdBtn", snap);
  }
}

async function handleClaimPrimaryDevice(e) {
  if (e && e.preventDefault) e.preventDefault();
  const pwdInput = document.getElementById("claimPrimaryPasswordInput");
  const feedbackEl = document.getElementById("claimPrimaryFeedback");
  const btn = document.getElementById("claimPrimarySubmitBtn");
  const password = pwdInput ? pwdInput.value : "";

  if (pwdInput) pwdInput.value = "";
  if (feedbackEl) {
    feedbackEl.textContent = "";
    feedbackEl.classList.add("hidden");
  }

  if (!password) {
    if (feedbackEl) {
      feedbackEl.textContent = "Vui lòng nhập mật khẩu để đặt máy này làm máy chính.";
      feedbackEl.classList.remove("hidden");
    }
    return;
  }

  const snap = FocusDeskSession.snapshot();
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Đang xác nhận...";
  }

  try {
    const ok = await FocusDeskDeviceRole.claimPrimary(password, snap);
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (ok) {
        showToast("Đã đặt máy này làm máy chính!");
      } else if (feedbackEl) {
        feedbackEl.textContent = "Không thể đặt máy này làm máy chính. Vui lòng thử lại.";
        feedbackEl.classList.remove("hidden");
      }
    });
    if (ok && window.FocusDeckSync) FocusDeckSync.sync().catch(() => {});
  } catch (err) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      const msg = (err && err.message) || "Không thể kết nối máy chủ để đặt máy chính.";
      if (feedbackEl) {
        feedbackEl.textContent = msg;
        feedbackEl.classList.remove("hidden");
      }
      showToast(msg, 4500);
    });
  } finally {
    releaseButton("claimPrimarySubmitBtn", snap);
  }
}
