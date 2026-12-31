/**
 * FocusDeskOneTab - Single-window warning using Web Locks (ifAvailable, then wait).
 * Non-blocking, dismissible, auto-clears when the first tab closes, no-op if navigator.locks is missing.
 */
(function (root) {
  "use strict";

  const LOCK_NAME = "focusdesk-single-tab";
  let dismissed = false;
  let hasSecondTabWarning = false;

  function renderNotice() {
    const notice = document.getElementById("oneTabNotice");
    if (!notice) return;
    if (!hasSecondTabWarning || dismissed) {
      notice.classList.add("hidden");
      notice.innerHTML = "";
      return;
    }

    const iconHtml = root.FocusDeckIcons ? root.FocusDeckIcons.svg("alert-triangle") : "";
    notice.innerHTML = `
      <div class="app-notice-inner">
        <span class="inline-icon-label app-notice-text">
          ${iconHtml}
          <span>Bạn đang mở FocusDesk ở một cửa sổ hoặc tab khác. Hãy dùng một cửa sổ để tránh lệch tiến độ.</span>
        </span>
        <button type="button" class="btn btn-sm btn-ghost app-notice-btn" id="oneTabDismissBtn" aria-label="Đóng cảnh báo">Đóng</button>
      </div>
    `;
    const btn = document.getElementById("oneTabDismissBtn");
    if (btn) {
      btn.addEventListener("click", () => {
        dismissed = true;
        renderNotice();
      });
    }
    notice.classList.remove("hidden");
  }

  function init() {
    if (
      typeof navigator === "undefined" ||
      !navigator.locks ||
      typeof navigator.locks.request !== "function"
    ) {
      return;
    }

    navigator.locks
      .request(LOCK_NAME, { ifAvailable: true }, (lock) => {
        if (lock) {
          hasSecondTabWarning = false;
          renderNotice();
          return new Promise(() => {});
        }

        hasSecondTabWarning = true;
        renderNotice();

        return navigator.locks.request(LOCK_NAME, () => {
          hasSecondTabWarning = false;
          dismissed = false;
          renderNotice();
          return new Promise(() => {});
        });
      })
      .catch(() => {});
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
      init();
    }
  }

  root.FocusDeskOneTab = {
    init,
    isWarningShown: () => hasSecondTabWarning && !dismissed,
  };
})(typeof globalThis !== "undefined" ? globalThis : window);
