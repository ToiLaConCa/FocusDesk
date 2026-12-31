/**
 * FocusDeskDesktop - The installed app (CONTRACT C31): one person known by a name, no login, the server in the same
 * program. Its port is another one at every start, so to the browser every start is a new page: nothing may live only
 * here, and an answer is shown as done only after the server has it. Loaded first; elsewhere `on` is false.
 */
(function (root) {
  "use strict";

  const on = "desktop" in document.documentElement.dataset;

  /** Who sits here. The server asks for no token; the pages only look whether there is one. */
  function know(user) {
    localStorage.setItem("auth_token", "desktop");
    localStorage.setItem("auth_user", JSON.stringify({ id: user.id, username: user.name }));
    if (typeof state !== "undefined") state.authUser = { id: user.id, username: user.name };
  }

  async function isWaiting(eventId, snap) {
    return FocusDeskSession.isCurrent(snap) && (await FocusDeckDB.getPendingSyncEvents()).some((event) => event.event_id === eventId);
  }

  function askToRetry() {
    return new Promise((again) => {
      const timer = setTimeout(again, 3000);
      showActionToast("Máy chưa lưu được câu trả lời này.", 3500, "Thử lại", () => { clearTimeout(timer); again(); });
    });
  }

  /** The server refused the answer for good: the card is open again, as after any other failed save. */
  function takeBack(res) {
    if (res.retryAdded) res.session.entries.pop();
    res.entry.state = "open";
    res.entry.failures += 1;
    return { ...res, ok: false, error: new Error("Máy chưa nhận câu trả lời này. Nếu vẫn báo lỗi, hãy đóng bài rồi mở lại.") };
  }

  /** The result of `StudySession.submit`, held back until the server has the answer. It is sent again under the same event_id. */
  async function untilStored(saving) {
    const snap = FocusDeskSession.snapshot();
    const res = await saving;
    if (!on || !res.ok) return res;
    // The first run may have started before this answer was there.
    for (let tries = 1; await isWaiting(res.eventId, snap); tries += 1) {
      if (tries > 2) await askToRetry();
      await FocusDeckSync.sync().catch(() => {});
    }
    if (!FocusDeskSession.isCurrent(snap)) return res;
    return (await FocusDeckDB.getSyncFailed()).some((event) => event.event_id === res.eventId) ? takeBack(res) : res;
  }

  root.FocusDeskDesktop = { on, know, untilStored };
  if (!on) return;

  const user = JSON.parse(document.getElementById("desktopUser").textContent);
  if (user) know(user);
  else localStorage.clear();
  // Without a network the server is still here.
  Object.defineProperty(navigator, "onLine", { get: () => true });
  root.addEventListener("offline", (event) => event.stopImmediatePropagation(), true);
})(window);
