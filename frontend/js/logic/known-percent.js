/**
 * FocusDeskKnown - "Đã thuộc x%", the same on every page: whole percent, a half goes up (docs/CONTRACT.md C21).
 * Pure: no DOM, no storage.
 */
(function (root) {
  "use strict";

  function percent(known, total) {
    if (!(total > 0)) return 0;
    const part = Math.min(Math.max(known, 0), total);
    return Math.floor((200 * part + total) / (2 * total)); // Whole numbers: 0.145 * 100 is not 14.5.
  }

  const FocusDeskKnown = { percent };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskKnown;
  root.FocusDeskKnown = FocusDeskKnown;
})(typeof globalThis !== "undefined" ? globalThis : window);
