/**
 * FocusDeskProfilePage - The tab "Cá nhân" of the installed app: what the room (views/corner.js) shows and may ask for.
 * The numbers are those of /api/game, /api/progress, /api/usage, /api/boss/shelf and /api/bootstrap; the room stays empty
 * until all of them are there. In the browser version the tab keeps its cards.
 */
(function (root) {
  "use strict";

  const MOODS = ["tired", "normal", "hyped"];
  const BOOKS = 5; // as many as stand beside the flame: those studied last
  const LICENCES = { LICENSE: "Giấy phép của FocusDesk", NOTICE: "Ghi nhận bản quyền (NOTICE)", NGUON: "Nguồn dữ liệu từ", THU_VIEN: "Thư viện trong app", TOAN_VAN: "Toàn văn giấy phép" };
  const FAILED = "Chưa lưu được. Hãy thử lại.";
  let room = null;
  let building = false;
  let photo = "";
  let extra = null; // { usage, shelf, pin }
  let won = null; // the boss just beaten: its globe lands at the next visit
  let shelfIsOld = false; // read before that win: the room waits for the new one
  let shown = false; // the room stands open and filled

  const isOpen = () => window._currentTabName === "profile";

  function facts() {
    const { bootstrap: boot, game, progress } = state;
    if (!boot?.lesson_sizes || !game?.days || !progress?.subjects || !extra) return null;
    const { usage, shelf, pin } = extra;
    const done = progress.subjects.reduce((sum, s) => sum + s.total_attempts, 0);
    const right = progress.subjects.reduce((sum, s) => sum + s.correct_attempts, 0);
    const days = game.days.slice(-60);
    const most = Math.max(1, ...days.map((d) => d.count));
    const month = localToday().slice(0, 7);
    const colors = FocusDeskSubjectColor.assign(state.subjects);
    const known = new Map(progress.subjects.map((s) => [s.id, s.known_pct]));
    const books = [...state.subjects].sort((a, b) => String(b.last_study_day || "").localeCompare(String(a.last_study_day || ""))).slice(0, BOOKS);
    const isNew = state.subjects.length === 0;
    const dayOf = (date) => date.split("-").slice(1).reverse().map(Number).join("/");
    const bosses = shelf.items.map((b) => ({ id: b.subject_id, mon: b.subject, ngay: b.day, chinh: b.kind === "main", sao: b.stars, luc: b.date && dayOf(b.date), con: b.days_left }));
    return {
      ten: state.authUser.username, cap: game.level, exp: game.exp_into_level, moc: game.exp_for_next,
      lam: done, dung: done ? Math.round((right / done) * 100) : 0, chuoi: game.streak, dai: game.longest_streak,
      can: 1, nay: game.days.at(-1).count, // one answer keeps the streak
      ngay60: days.map((d) => (d.count ? 0.4 + (0.6 * d.count) / most : 0)),
      thangnay: game.days.filter((d) => d.count && d.date.startsWith(month)).length,
      trong: isNew, moi: done === 0,
      mon: usage.subjects, tep: usage.documents,
      mb: Math.round(usage.storage_bytes / 104857.6) / 10, mbmax: Math.round(usage.limits.max_upload_bytes / 1048576),
      cau: boot.lesson_size, co: MOODS.map((mood) => boot.lesson_sizes[mood]),
      mood: state.today_mood ? MOODS.indexOf(state.today_mood) : null,
      anh: photo, pin,
      tieng: Boolean(boot.sound_on), toTieng: Math.max(5, Math.round(boot.sound_volume * 100)),
      nhac: Boolean(boot.music_on), toNhac: Math.max(5, Math.round(boot.music_volume * 100)),
      sach: books.map((s) => [s.name, known.get(s.id) || 0, s.doc_count, ...colors[s.id], s.id, s.remembering_count, s.question_count, s.mastered_count]),
      ha: shelf.won,
      boss: isNew ? [{ mon: "Kẻ Lãng Quên", ngay: 15 }, { mon: "Boss chính", ngay: 30, chinh: true }] : bosses,
    };
  }

  function showPhoto(url) {
    if (photo) URL.revokeObjectURL(photo);
    photo = url;
    const small = document.getElementById("topAvatarPhoto");
    small.hidden = !url;
    small.src = url || "";
  }

  async function loadPhoto(snap) {
    const res = await fetch("/api/profile/photo").catch(() => null);
    const image = res?.status === 200 ? await res.blob() : null;
    FocusDeskSession.commitIfCurrent(snap, () => showPhoto(image ? URL.createObjectURL(image) : ""));
  }

  /** What only this page shows. Without the server the numbers of the last visit stay. */
  async function load() {
    const snap = FocusDeskSession.snapshot();
    const [usage, shelf, desktop] = await Promise.all(["/api/usage", "/api/boss/shelf", "/api/desktop"].map((url) => api(url, {}, snap).catch(() => null)));
    FocusDeskSession.commitIfCurrent(snap, () => {
      shelfIsOld = false;
      if (usage && shelf && desktop) extra = { usage, shelf, pin: desktop.pin === "on" };
      update();
    });
  }

  /** The numbers changed somewhere in the app. */
  function update() {
    if (!room || shelfIsOld) return;
    if (isOpen() && !shown) enter();
    else if (shown) room.update();
  }

  function enter() {
    shown = room.open(won);
    if (shown) won = null;
  }

  function opened() {
    if (!room) return start();
    if (!shelfIsOld) enter();
    load();
  }

  function left() {
    if (room && shown) room.rest();
    shown = false;
  }

  /** One of the sheets, over the room: "hoc", "amthanh", "tam", "pin", "saoluu", "gioithieu", "anh". */
  function paper(name) {
    if (!isOpen()) switchTab("profile");
    room?.paper(name);
  }

  async function putSettings(change) {
    const snap = FocusDeskSession.snapshot();
    try {
      await api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) }, snap);
      return "";
    } catch (_) {
      return FAILED;
    }
  }

  /** Goes to one of the pages; "quiz" goes on with the lesson, "path:7" and "subject:7" are about one subject. */
  async function go(where) {
    const [page, id] = where.split(":");
    if (page === "subject") return openSubjectDetail(Number(id));
    if (id) chooseSubject(Number(id));
    await switchTab(page === "quiz" || page === "add" ? "home" : page);
    if (page === "quiz") continueFromProgress();
    if (page === "add" && !FocusDeskNewAccount.missing()) openAddSubjectModal(); // else Trang chủ is that form
  }

  async function backup() {
    try {
      const res = await fetch("/api/desktop/backup");
      if (!res.ok) return { ok: false, text: (await res.json()).detail };
      const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition"))[1];
      const file = await res.blob();
      const save = () => {
        const link = Object.assign(document.createElement("a"), { href: URL.createObjectURL(file), download: name });
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 600000); // the window asks where to put it first
      };
      return { ok: true, name, save };
    } catch (_) {
      return { ok: false, text: "Chưa gói được. Hãy thử lại." };
    }
  }

  async function restore(file) {
    try {
      const res = await fetch("/api/desktop/restore", { method: "POST", body: file });
      const answer = await res.json();
      return { ...answer, ok: res.ok, text: answer.detail };
    } catch (_) {
      return { ok: false, text: "App chưa trả lời. Dữ liệu của bạn vẫn nguyên, hãy thử lại." };
    }
  }

  const how = {
    facts, go, backup, restore,
    now: () => new Date(),
    music: () => FocusDeskSound.startMusic(),
    hear: (settings) => FocusDeskSound.use(settings),
    keepSound: (name, value) => FocusDeskSound.keep(name, value),
    mood: (k) => selectMood(MOODS[k]),
    async lesson(size) {
      const problem = await putSettings({ lesson_size: size });
      if (!problem) await refreshAll().catch(() => {});
      return problem;
    },
    /** Ends with "" or with what went wrong. */
    async photo(image) {
      const snap = FocusDeskSession.snapshot();
      try {
        await api("/api/profile/photo", image ? { method: "PUT", headers: { "Content-Type": "image/jpeg" }, body: image } : { method: "DELETE" }, snap);
        FocusDeskSession.commitIfCurrent(snap, () => showPhoto(image ? URL.createObjectURL(image) : ""));
        return "";
      } catch (err) {
        return err.code ? err.message : FAILED;
      }
    },
    async setPin(pin, old) {
      const answer = await FocusDeskOpening.ask("pin", { pin, old });
      if (answer.ok) extra = { ...extra, pin: true };
      return answer;
    },
    async pinOff(pin) {
      const answer = await FocusDeskOpening.ask("pin/off", { pin });
      if (answer.ok) extra = { ...extra, pin: false };
      return answer;
    },
    guide: () => FocusDeskGuide.open(),
    covered: () => Boolean(document.querySelector("dialog[open]")), // a dialog of the app lies on top: Escape is for it
    async lock() {
      if ((await FocusDeskOpening.ask("lock")).ok) window.location.reload();
    },
    erase: (pin) => FocusDeskOpening.ask("erase", { pin }),
    quit: () => fetch("/__dong", { method: "POST" }).then((res) => res.ok, () => false),
    async about() {
      const about = await api("/api/desktop/about").catch(() => null);
      return about && { ...about, licences: about.licences.map(({ name, text }) => ({ title: LICENCES[name] || name, text })) };
    },
  };

  /** Built while Trang chủ rests, so that the first visit only fills it. */
  async function start() {
    if (!FocusDeskDesktop.on || building) return;
    building = true;
    const snap = FocusDeskSession.snapshot();
    const measure = () => document.documentElement.style.setProperty("--top", `${document.querySelector(".topbar").offsetHeight}px`);
    measure();
    window.addEventListener("resize", measure);
    loadPhoto(snap);
    const built = await FocusDeskCorner.mount(document.getElementById("corner"), how);
    FocusDeskSession.commitIfCurrent(snap, () => {
      room = built;
      update();
      load();
      FocusDeskWarm.corner(room.parts);
    });
  }

  root.FocusDeskProfilePage = { start, opened, left, update, paper, bossWon(id, day) { won = { id, ngay: day }; shelfIsOld = true; } };
})(window);
