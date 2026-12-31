/**
 * FocusDeskDoneToday - Nothing new to learn and nothing due today (CONTRACT C15, DONE_TODAY): says so instead of asking
 * the same questions again, and leaves the choice to the learner.
 */
(function (root) {
  "use strict";

  let asked = null; // what launchDaySession was called with

  function show(text, args) {
    asked = args;
    document.getElementById("toast").classList.add("hidden");
    document.getElementById("doneTodayText").textContent = text;
    openModal("doneTodayModal");
  }

  function addDocument() {
    closeModal("doneTodayModal");
    openSubjectDetail(asked[0]);
  }

  function again() {
    closeModal("doneTodayModal");
    launchDaySession(...asked, true);
  }

  root.FocusDeskDoneToday = { show, addDocument, again };
})(window);
