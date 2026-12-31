/**
 * AI settings dialog. NOT LOADED: this version has no AI (AI_ENABLED off, no /api/ai-config route).
 * Taken out of app.js as it was; the markup is in ai-settings.html. Load after app.js to use it again.
 */

/** The line above a lesson that said where its questions came from; called by _openSessionArena before openModal. */
function showAiBanner(questions, aiSource, aiError) {
  const bannerEl = document.getElementById("arenaAiBanner");
  if (bannerEl) {
    if (aiError || aiSource === "offline-fallback" || (questions && questions.some((q) => q.gen_source === "offline-fallback"))) {
      const detail = aiError ? ` (${aiError.code}: ${aiError.detail})` : "";
      bannerEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("alert-triangle")}<span>Đang học ở chế độ Offline Fallback${escapeHtml(detail)}.</span></span> <a href="javascript:void(0)" onclick="openApiKeyModal()" class="inline-icon-label">${FocusDeckIcons.svg("settings")}<span>Cài đặt API Key</span></a>`;
      bannerEl.classList.remove("hidden");
    } else {
      bannerEl.classList.add("hidden");
    }
  }
}

async function openApiKeyModal() {
  const snap = FocusDeskSession.snapshot();
  try {
    const cfg = await api("/api/ai-config", {}, snap);
    FocusDeskSession.commitIfCurrent(snap, () => {
      document.getElementById("aiProviderSelect").value = cfg.provider || "gemini";
      document.getElementById("aiModelInput").value = cfg.model || "";
      document.getElementById("aiBaseUrlInput").value = cfg.base_url || "";
      document.getElementById("aiApiKeyInput").value = "";

      const hintBadge = document.getElementById("aiKeyHintBadge");
      const clearBtn = document.getElementById("aiClearKeyBtn");
      const keyInput = document.getElementById("aiApiKeyInput");

      if (cfg.has_key) {
        hintBadge.textContent = `Đã lưu: ${cfg.key_hint}`;
        hintBadge.style.display = "inline-block";
        clearBtn.style.display = "inline-block";
        keyInput.placeholder = "Đã lưu (nhập mới để đổi)...";
      } else {
        hintBadge.style.display = "none";
        clearBtn.style.display = "none";
        keyInput.placeholder = "Nhập API Key mới...";
      }

      const testResEl = document.getElementById("aiTestResult");
      testResEl.className = "test-key-result hidden";
      testResEl.textContent = "";

      handleAiProviderChange();
      openModal("apiKeyModal");
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast("Không thể tải cấu hình AI: " + err.message);
  }
}

function handleAiProviderChange() {
  const provider = document.getElementById("aiProviderSelect").value;
  const modelGroup = document.getElementById("aiModelGroup");
  const baseUrlGroup = document.getElementById("aiBaseUrlGroup");
  const keyGroup = document.getElementById("aiKeyGroup");
  const geminiKeyLink = document.getElementById("geminiGetKeyLink");
  const testBtn = document.getElementById("aiTestBtn");
  const modelInput = document.getElementById("aiModelInput");
  const baseUrlInput = document.getElementById("aiBaseUrlInput");

  if (geminiKeyLink) {
    geminiKeyLink.style.display = provider === "gemini" ? "inline-flex" : "none";
  }

  if (provider === "offline") {
    modelGroup.style.display = "none";
    baseUrlGroup.style.display = "none";
    keyGroup.style.display = "none";
    testBtn.style.display = "none";
  } else if (provider === "gemini") {
    modelGroup.style.display = "block";
    baseUrlGroup.style.display = "none";
    keyGroup.style.display = "block";
    testBtn.style.display = "inline-block";
    modelInput.placeholder = "VD: gemini-3.5-flash-lite";
  } else if (provider === "openai") {
    modelGroup.style.display = "block";
    baseUrlGroup.style.display = "block";
    keyGroup.style.display = "block";
    testBtn.style.display = "inline-block";
    modelInput.placeholder = "VD: gpt-4o-mini hoặc deepseek-chat";
    baseUrlInput.placeholder = "https://openrouter.ai/api/v1 hoặc https://api.openai.com/v1";
  } else if (provider === "ollama") {
    modelGroup.style.display = "block";
    baseUrlGroup.style.display = "block";
    keyGroup.style.display = "none";
    testBtn.style.display = "inline-block";
    modelInput.placeholder = "VD: qwen2.5:7b";
    baseUrlInput.placeholder = "http://localhost:11434";
  }
}

function toggleApiKeyVisibility() {
  const input = document.getElementById("aiApiKeyInput");
  const btn = document.getElementById("aiKeyToggleBtn");
  if (input.type === "password") {
    input.type = "text";
    btn.innerHTML = FocusDeckIcons.svg("eye-off");
  } else {
    input.type = "password";
    btn.innerHTML = FocusDeckIcons.svg("eye");
  }
}

async function handleTestAiKey() {
  const snap = FocusDeskSession.snapshot();
  const provider = document.getElementById("aiProviderSelect").value;
  const model = document.getElementById("aiModelInput").value.trim() || null;
  const baseUrl = document.getElementById("aiBaseUrlInput").value.trim() || null;
  const apiKey = document.getElementById("aiApiKeyInput").value.trim() || null;

  const testResEl = document.getElementById("aiTestResult");
  testResEl.className = "test-key-result";
  testResEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("clock")}<span>Đang kiểm tra kết nối...</span></span>`;
  testResEl.classList.remove("hidden");

  try {
    const res = await api("/api/ai-config/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        provider,
        model,
        base_url: baseUrl,
        api_key: apiKey,
      }),
    }, snap);

    FocusDeskSession.commitIfCurrent(snap, () => {
      if (res.ok) {
        testResEl.className = "test-key-result success";
        testResEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("check-circle")}<span>Kết nối thành công! (${escapeHtml(res.latency_ms)}ms, model: ${escapeHtml(res.model)})</span></span>`;
      } else {
        testResEl.className = "test-key-result error";
        testResEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("x-circle")}<span>Lỗi [${escapeHtml(res.code)}]: ${escapeHtml(res.detail)}</span></span>`;
      }
    });
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    FocusDeskSession.commitIfCurrent(snap, () => {
      testResEl.className = "test-key-result error";
      testResEl.innerHTML = `<span class="inline-icon-label">${FocusDeckIcons.svg("x-circle")}<span>Lỗi kết nối test: ${escapeHtml(err.message)}</span></span>`;
    });
  }
}

async function handleSaveAiConfig(e) {
  e.preventDefault();
  const snap = FocusDeskSession.snapshot();
  const provider = document.getElementById("aiProviderSelect").value;
  const model = document.getElementById("aiModelInput").value.trim() || null;
  const baseUrl = document.getElementById("aiBaseUrlInput").value.trim() || null;
  const apiKey = document.getElementById("aiApiKeyInput").value.trim();

  const payload = { provider, model, base_url: baseUrl };
  if (apiKey) {
    payload.api_key = apiKey;
  }

  try {
    await api("/api/ai-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      closeModal("apiKeyModal");
      showToast("Đã lưu cấu hình AI thành công!");
    })) return;
    await refreshAll();
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast("Lỗi lưu cấu hình: " + err.message);
  }
}

async function handleClearAiKey() {
  const snap = FocusDeskSession.snapshot();
  const provider = document.getElementById("aiProviderSelect").value;
  if (!(await askConfirm("Xóa API Key đã lưu?", "", "Xóa key")) || !FocusDeskSession.isCurrent(snap)) return;
  try {
    await api("/api/ai-config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider, clear_key: true }),
    }, snap);
    if (!FocusDeskSession.commitIfCurrent(snap, () => {
      showToast("Đã xóa API Key.");
    })) return;
    await openApiKeyModal();
  } catch (err) {
    if (!FocusDeskSession.isCurrent(snap)) return;
    showToast("Lỗi xóa key: " + err.message);
  }
}
