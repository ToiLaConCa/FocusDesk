/**
 * FocusDeskSession: the only gate for changing app state after an await (docs/ARCHITECTURE.md rule 3).
 *
 * Take a snapshot when the work starts. Read, fetch and compute as long as needed, then change `state` and
 * the screen inside commitIfCurrent. If the account changed meanwhile, or the caller's own condition
 * (`still`: the subject on screen, the newest request) no longer holds, nothing is changed.
 */
(function (window) {
  "use strict";

  const requests = new AbortController();
  const work = new Set();
  const inFront = new Set();

  const FocusDeskSession = {
    /** @param {() => boolean} [still] extra condition, e.g. the subject is still the one on screen */
    snapshot(still) {
      return {
        token: window.localStorage.getItem("auth_token"),
        user: window.FocusDeckDB ? window.FocusDeckDB.currentUserId() : null,
        owner: window.FocusDeckDB ? window.FocusDeckDB.currentOwner() : null,
        still,
      };
    },

    isCurrent(snap) {
      return window.localStorage.getItem("auth_token") === snap.token && (!snap.still || snap.still());
    },

    /** Runs the synchronous `change` and returns true, or returns false without running it. */
    commitIfCurrent(snap, change) {
      if (!this.isCurrent(snap)) return false;
      change();
      return true;
    },

    /** Requests of this page are sent with this signal, so that storeWorkNow can end them; with `ms` also after that time. */
    requestSignal(ms) {
      return ms && AbortSignal.any ? AbortSignal.any([requests.signal, AbortSignal.timeout(ms)]) : requests.signal;
    },

    /** The user's own work, queued on the device when its request fails: a reload waits until it is stored. */
    keep(promise) {
      const done = promise.catch(() => {}).finally(() => work.delete(done));
      work.add(done);
      return promise;
    },

    /** Waits for the kept work. Requests that still hang after `ms` are ended, which queues what they carried. */
    async storeWorkNow(ms) {
      const timer = setTimeout(() => requests.abort(), ms);
      while (work.size > 0) await Promise.all(work);
      clearTimeout(timer);
    },

    /** Starts the next step (it takes its own snapshot at once) and returns its promise, or undefined. */
    continueIfCurrent(snap, start) {
      return this.isCurrent(snap) ? start() : undefined;
    },

    /** A file on its way to the server or a lesson being opened: the user waits for this, nothing else may come up. */
    waitedFor(promise) {
      inFront.add(promise);
      promise.catch(() => {}).then(() => inFront.delete(promise));
      return promise;
    },

    isUserWaiting() {
      return inFront.size > 0;
    },
  };

  window.FocusDeskSession = FocusDeskSession;
})(window);
