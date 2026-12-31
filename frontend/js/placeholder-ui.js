/**
 * FocusDeskPlaceholderUI - Empty slot for temporary feature UI (P0 0.10).
 * Feature tasks mount temporary controls into #placeholderUiRoot here.
 */
(function (root) {
  "use strict";

  const FocusDeskPlaceholderUI = {
    version: 1,
    slots: Object.create(null),
    getRoot: function () {
      return typeof document !== "undefined" ? document.getElementById("placeholderUiRoot") : null;
    },
    register: function (name, renderer) {
      if (name && typeof renderer === "function") {
        this.slots[name] = renderer;
      }
    },
    clear: function () {
      const el = this.getRoot();
      if (el) {
        el.innerHTML = "";
        el.classList.add("hidden");
      }
    },
  };

  root.FocusDeskPlaceholderUI = FocusDeskPlaceholderUI;
})(typeof globalThis !== "undefined" ? globalThis : window);
