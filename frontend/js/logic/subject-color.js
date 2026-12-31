/**
 * FocusDeskSubjectColor - One colour per subject, the same on every screen (docs/design/focusdesk-mau.html).
 * Pure: no DOM, no storage.
 */
(function (root) {
  "use strict";

  // [from, to] of the gradient. The first one is also the colour of bars and lines, and the value stored for the subject.
  const PALETTE = [
    ["#ffb454", "#ff7a45"],
    ["#5ee7d0", "#2bb3a3"],
    ["#ff9ac1", "#f2618f"],
    ["#b3a4ff", "#8069f0"],
    ["#8fd3ff", "#4a9df0"],
    ["#c9e86b", "#8fbf3a"],
    ["#ffe07a", "#e9b62f"],
    ["#ff9d8a", "#ec6552"],
  ];

  function chosen(subject) {
    return PALETTE.findIndex(([from]) => from === String(subject.color || "").toLowerCase());
  }

  /**
   * { subject id: [from, to] }. A colour of the palette that was chosen for a subject stays. The others (subjects from
   * before the palette) take the unused colours in the order the subjects were made; after the last one it starts again.
   */
  function assign(subjects) {
    const byAge = [...subjects].sort((a, b) => Number(a.id) - Number(b.id));
    const uses = PALETTE.map((_, i) => byAge.filter((s) => chosen(s) === i).length);
    const colors = {};
    for (const subject of byAge) {
      let index = chosen(subject);
      if (index < 0) {
        index = uses.indexOf(Math.min(...uses));
        uses[index] += 1;
      }
      colors[subject.id] = PALETTE[index];
    }
    return colors;
  }

  /** The colour to offer for a new subject: the first one used least. */
  function next(subjects) {
    const used = Object.values(assign(subjects)).map(([from]) => from);
    const uses = PALETTE.map(([from]) => used.filter((color) => color === from).length);
    return PALETTE[uses.indexOf(Math.min(...uses))][0];
  }

  const FocusDeskSubjectColor = { PALETTE, assign, next };
  if (typeof module !== "undefined" && module.exports) module.exports = FocusDeskSubjectColor;
  root.FocusDeskSubjectColor = FocusDeskSubjectColor;
})(typeof globalThis !== "undefined" ? globalThis : window);
