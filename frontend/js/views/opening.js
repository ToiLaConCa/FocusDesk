/**
 * FocusDeskOpening - The way into the installed app (CONTRACT C31, C35): what the desk with the flame (views/desk.js) may
 * ask of the server and of the app, and when. Nothing of the person's data is asked for before the lock is open.
 */
(function (root) {
  "use strict";

  const NOT_REACHED = "App chưa trả lời. Hãy thử lại.";
  const APP_MS = 5000; // the desk waits this long for the first numbers, then goes on without them
  const said = (id) => JSON.parse(document.getElementById(id).textContent);
  let loading = null; // initApp, once it may read the data
  let scene = null;
  let namedHere = false;

  /** `{ ok, text, ...what the server said }`. The PIN and the recovery code pass through here and stay nowhere. */
  async function ask(path, body = {}) {
    try {
      const res = await fetch(`/api/desktop/${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const answer = await res.json();
      return { ...answer, ok: res.ok, text: typeof answer.detail === "string" ? answer.detail : NOT_REACHED };
    } catch (_) {
      return { ok: false, text: NOT_REACHED };
    }
  }

  async function setName(name) {
    const answer = await ask("name", { name });
    if (!answer.ok) return { ...answer, text: answer.code ? answer.text : "Tên cần có từ 1 đến 40 ký tự." };
    namedHere = true;
    FocusDeskDesktop.know(answer.user);
    return { ok: true, name: answer.user.name };
  }

  /** The app starts behind the desk. Ends with what the greeting of the day needs, or null when there is none to give. */
  async function entered() {
    loading ??= initApp();
    await Promise.race([loading, new Promise((resolve) => setTimeout(resolve, APP_MS))]);
    if (namedHere) {
      namedHere = false;
      await FocusDeskGuide.tour();
    }
    return greetingAtStart();
  }

  async function addSubject(name, color) {
    const snap = FocusDeskSession.snapshot();
    try {
      const subject = await api("/api/subjects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, description: "", icon: state.selectedEmoji, color }),
      }, snap);
      await refreshAll();
      return { ok: true, id: subject.id };
    } catch (err) {
      return { ok: false, text: err.message };
    }
  }

  /** `taken` ends when the server has the file, `done` when its questions are there or it could not be read. */
  function feed(file, subjectId) {
    const snap = FocusDeskSession.snapshot();
    let job = null;
    const send = async () => {
      job = await sendDocument(file, subjectId, await computeFileSHA256(file), newUploadId(), snap);
      startUploadPolling();
      return { ok: true };
    };
    const taken = send().catch((err) => ({ ok: false, text: err.message }));
    const step = () => activeUploadJobs[job]?.status;
    const done = taken.then((answer) => new Promise((resolve) => {
      const look = () => {
        const { status, result, error } = activeUploadJobs[job] || {};
        if (!answer.ok) resolve(answer);
        else if (status === "ready") resolve({ ok: true, count: result?.questions_count || 0, text: result?.message || "Tài liệu này chưa ra được câu hỏi nào." });
        else if (status === "failed") resolve({ ok: false, text: jobErrorText(error) });
        else setTimeout(look, 300);
      };
      look();
    }));
    return { taken, step, done };
  }

  /** The app behind the wall of fire: the page that was meant is drawn before the wall goes. */
  async function leave(to, subjectId) {
    if (subjectId) chooseSubject(subjectId);
    await Promise.race([switchTab(to === "study" ? "home" : to), new Promise((resolve) => setTimeout(resolve, 1500))]);
    if (Object.keys(activeUploadJobs).length) startUploadPolling(); // Another page stops it.
    if (to === "study") continueFromProgress();
  }

  /** The page was dark from its first line on (api_desktop.page). */
  const uncover = () => document.documentElement.classList.remove("starting");

  const how = {
    setName, entered, addSubject, feed, leave,
    guide: () => FocusDeskGuide.open(),
    setPin: (pin) => ask("pin", { pin }),
    skipPin: () => ask("pin/skip"),
    unlock: (pin) => ask("unlock", { pin }),
    recover: (code, pin) => ask("recover", { code, pin }),
    check(file) {
      const { valid, message } = validateUploadFiles([file]);
      return valid ? "" : message;
    },
    mood: (mood) => selectMood(mood),
    quit: () => fetch("/__dong", { method: "POST" }), // packaging/app/khoi_dong.py closes the window
    closed() {
      scene = null;
      document.documentElement.classList.remove("desk-open");
      FocusDeskNewAccount.update();
    },
  };

  function show(more) {
    scene = FocusDeskDesk.open({ ...how, shown: uncover, day: new Date().getDate(), ...more });
    document.documentElement.classList.add("desk-open"); // no scroll bar of the page behind it
  }

  /** The same desk inside Trang chủ, at the step that was skipped (views/new-account.js). */
  function inside(page, subject, { feeds, leaves, closed }) {
    return FocusDeskDesk.open({
      ...how, scene: "nothing", inside: page, name: state.authUser?.username, subject: subject.name, subjectId: subject.id, day: new Date().getDate(), closed,
      feed(file, subjectId) {
        feeds();
        return feed(file, subjectId);
      },
      leave(to, subjectId) {
        leaves();
        return leave(to, subjectId);
      },
    });
  }

  /** The flame greets whoever comes back on a new day while the app stayed open. */
  function greet(today) {
    if (!scene) show({ scene: "greet", name: state.authUser?.username, today });
  }

  /** Every start of the app begins with the film. The page loaded again in the same window goes on where it was. */
  async function start() {
    if (!FocusDeskDesktop.on) return initApp();
    const user = said("desktopUser");
    const lock = said("desktopLock");
    FocusDeskSound.use(lock.sound || {});
    const again = sessionStorage.getItem("film") === "seen";
    sessionStorage.setItem("film", "seen");
    if (again && user && !lock.locked && !lock.restart && lock.pin !== "new" && lock.pin !== "damaged") {
      const today = await entered().finally(uncover);
      return today && greet(today);
    }
    show({ scene: user && (again || lock.pin === "damaged" || lock.restart) ? "door" : "film", sound: true, name: user?.name, lock });
  }

  root.FocusDeskOpening = { start, greet, inside, ask };
})(window);
