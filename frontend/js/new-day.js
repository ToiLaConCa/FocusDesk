/**
 * The day turned over while the app stayed open (CONTRACT C34): every number of the day changes in one go, and the first
 * time someone comes back to the window that day they are greeted. After a sleep no timer ran, so coming back asks too.
 */
const NEW_DAY_WAIT_MS = 5000;
const GREETING_RETRY_MS = 60000;
const AWAY_MS = 5 * 60000; // without a mouse or a key for this long, the next one is someone coming back
let _newDayLoading = null; // the refresh for the new day that is on its way
let _greetedFor = null; // "user day" already asked for on this page
let _greetingRetryAt = 0;
let _greetingReady = null; // "user day" the server said yes to while the user was at work
let _greetingDue = null; // "user day" on which someone came back, or was at work when the day turned over
let _lastSign = Date.now();

/** Due questions, today's answers, streak and statistics come with one refresh and are drawn together. */
function showNewDay() {
  if (_newDayLoading) return _newDayLoading;
  if (!state.dailyPlan || state.dailyPlan.today === localToday()) return Promise.resolve();
  const loading = refreshAll().catch(() => {});
  const late = new Promise((resolve) => setTimeout(resolve, NEW_DAY_WAIT_MS));
  _newDayLoading = Promise.race([loading, late])
    .then(() => {
      if (state.dailyPlan?.today !== localToday()) return refreshDailyPlan({ alone: true }); // no server: today starts at 0 all the same
    })
    .then(() => {
      if (window._currentTabName === "path") loadPathPage({ preserveHint: true }).catch(() => {}); // It is only drawn when it is opened.
      FocusDeskStats.refresh();
    })
    .catch(() => {})
    .finally(() => { _newDayLoading = null; });
  return _newDayLoading;
}

/** In a lesson, a boss battle, a paper or a dialog, while typing, while a file is on its way or a lesson opens: the greeting waits. */
function isBusyNow() {
  const at = document.activeElement;
  const typing = at && at.matches("input:not([type='checkbox'], [type='radio'], [type='range']), textarea, [contenteditable='true']") && (at.value ?? at.textContent);
  return Boolean(typing || FocusDeskSession.isUserWaiting() || document.body.matches(".study-open, .boss-open") || document.querySelector(".desk-host, .modal-backdrop:not(.hidden)"));
}

function greetNow() {
  _greetingReady = null;
  if (state.subjects.length === 0 || state.today_mood) return;
  if (FocusDeskDesktop.on) FocusDeskOpening.greet(greetingFacts());
  else openMoodModal();
}

/** What the flame needs to know of the days before: the streak, whether today and yesterday count, and how many whole days were missed. */
function greetingFacts() {
  const [year, month, day] = localToday().split("-").map(Number);
  const studied = new Set((state.game?.days || []).filter((d) => d.count > 0).map((d) => d.date));
  const isStudied = (ago) => studied.has(formatLocalDate(new Date(year, month - 1, day - ago)));
  const streak = state.game?.streak || 0;
  let missed = 0;
  if (streak === 0 && studied.size > 0) while (missed < 365 && !isStudied(missed + 1)) missed += 1;
  const subject = state.subjects.find((s) => s.id === state.activeSubjectId) || state.subjects[0];
  return { streak, studied: isStudied(0), yesterday: isStudied(1), missed, subject: subject.name, sizes: Object.values(state.bootstrap.lesson_sizes), colors: FocusDeskSubjectColor.assign(state.subjects)[subject.id] };
}

/** The installed app was just opened: like greetOnce, but the desk is already there and gives the greeting itself. */
async function greetingAtStart() {
  const snap = FocusDeskSession.snapshot();
  if (!snap.user || state.bootstrap?.today !== localToday()) return null;
  _greetedFor = `${snap.user} ${localToday()}`;
  const answer = await api("/api/greeting", { method: "POST" }, snap).catch(() => null);
  return answer?.show && FocusDeskSession.isCurrent(snap) && state.subjects.length > 0 && !state.today_mood ? greetingFacts() : null;
}

/** Once a day, kept by the server: the packaged app starts with an empty browser every time. */
async function greetOnce() {
  const day = localToday();
  const snap = FocusDeskSession.snapshot(() => localToday() === day);
  const key = `${snap.user} ${day}`;
  if (_greetingReady === key && !document.hidden && !isBusyNow()) return greetNow();
  if (!snap.user || _greetedFor === key || Date.now() < _greetingRetryAt || document.hidden || isBusyNow()) return;
  if (state.bootstrap?.today !== day) return; // still the numbers of another day
  _greetedFor = key;
  try {
    const { show } = await api("/api/greeting", { method: "POST" }, snap);
    FocusDeskSession.commitIfCurrent(snap, () => {
      if (!show) return;
      if (isBusyNow()) _greetingReady = key;
      else greetNow();
    });
  } catch (_) {
    FocusDeskSession.commitIfCurrent(snap, () => {
      _greetedFor = null;
      _greetingDue = key;
      _greetingRetryAt = Date.now() + GREETING_RETRY_MS;
    });
  }
}

/**
 * Someone is at the window: it was given the focus, or the mouse or a key moved in it. A clock alone greets nobody, and
 * neither does someone who simply goes on using the app over midnight: they are greeted the next time they come back.
 */
function someoneIsBack(event) {
  if (document.hidden) return;
  const now = Date.now();
  const cameBack = ["focus", "visibilitychange"].includes(event.type) || now - _lastSign >= AWAY_MS;
  _lastSign = now;
  if (!state.bootstrap) return;
  const key = `${getAuthenticatedUserKey()} ${localToday()}`;
  if (state.dailyPlan?.today === localToday() && _greetedFor === key && _greetingReady !== key) return;
  if (cameBack || isBusyNow()) _greetingDue = key;
  showNewDay().then(() => { if (_greetingDue === key) return greetOnce(); });
}

setInterval(showNewDay, 30000);
document.addEventListener("visibilitychange", someoneIsBack);
window.addEventListener("focus", someoneIsBack);
for (const sign of ["pointermove", "click", "keyup"]) document.addEventListener(sign, someoneIsBack, { passive: true });
