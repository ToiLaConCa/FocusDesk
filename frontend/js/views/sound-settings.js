/**
 * Sound and music of the person (CONTRACT C36). sounds.js and music.js play them; here is when and how loud.
 * The two controls below are those of the browser version; the installed app has its radio in views/corner.js.
 */
(function (root) {
  "use strict";

  const CONTROLS = { soundOn: "sound_on", soundVolume: "sound_volume" };
  const valueOf = (input) => (input.type === "checkbox" ? input.checked : Number(input.value) / 100);

  function use(settings) {
    if (settings?.sound_on == null) return; // nothing stored yet, or stored by a version from before the sounds
    AM.tat = !settings.sound_on;
    AM.muc = settings.sound_volume;
    AM.tatNhac = !settings.music_on;
    AM.mucNhac = settings.music_volume;
    AM.chinhNhac();
  }

  /** The n-th right answer in a row is one note higher. */
  const answer = (isCorrect, inARow = 1) => (isCorrect ? AM.phat("dung", Math.max(0, inARow - 1)) : AM.phat("sai"));

  const TUNE_MS = 6800; // the opening tune has died away
  let tuneEnds = 0;

  /** The flame catches: the opening tune, and after it the music. */
  function opening() {
    AM.nhac(null);
    AM.vao();
    tuneEnds = performance.now() + TUNE_MS;
    setTimeout(startMusic, TUNE_MS + 20);
  }

  /** Only in the installed app. Also asked for once Trang chủ rests, for a page that was loaded again. */
  function startMusic() {
    if (FocusDeskDesktop.on && performance.now() >= tuneEnds) AM.nhac("dem", 3).catch((err) => console.warn("Chưa bật được nhạc nền:", err));
  }

  function show() {
    for (const [id, name] of Object.entries(CONTROLS)) {
      const input = document.getElementById(id);
      const value = state.bootstrap?.[name];
      if (value == null) continue;
      if (input.type === "checkbox") input.checked = Boolean(value);
      else input.value = Math.round(value * 100);
    }
    lockVolume();
  }

  function lockVolume() {
    document.getElementById("soundVolume").disabled = !document.getElementById("soundOn").checked;
  }

  /** Heard while it is moved, stored when it is let go. */
  function hear() {
    use({ ...state.bootstrap, ...Object.fromEntries(Object.entries(CONTROLS).map(([id, name]) => [name, valueOf(document.getElementById(id))])) });
    lockVolume();
  }

  /** Stores one of the four values. Ends with "", or with what to tell: then the old value is heard again. */
  async function keep(name, value) {
    const snap = FocusDeskSession.snapshot();
    try {
      await api("/api/settings", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ [name]: value }) }, snap);
      FocusDeskSession.commitIfCurrent(snap, () => {
        if (state.bootstrap) state.bootstrap[name] = value;
      });
      return "";
    } catch (_) {
      return FocusDeskSession.commitIfCurrent(snap, () => use(state.bootstrap)) ? "Chưa lưu được cài đặt âm thanh. Hãy thử lại." : "";
    }
  }

  async function store(event) {
    const input = event.target;
    if (input.id === "soundOn" || input.id === "soundVolume") AM.phat("dung", 0);
    const snap = FocusDeskSession.snapshot();
    const problem = await keep(CONTROLS[input.id], valueOf(input));
    if (problem) FocusDeskSession.commitIfCurrent(snap, () => { show(); showToast(problem); });
  }

  const box = document.getElementById("soundControls");
  box.addEventListener("input", hear);
  box.addEventListener("change", store);

  root.FocusDeskSound = { use, answer, opening, startMusic, show, keep };
})(window);
