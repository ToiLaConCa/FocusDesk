/**
 * FocusDeskFileDrop - drop zone state and file summary for paper upload areas.
 */
(function (root) {
  "use strict";

  function isTouchScreen() {
    return Boolean(root.matchMedia && root.matchMedia("(hover: none) and (pointer: coarse)").matches);
  }

  function formatLabel(files) {
    if (!files || files.length === 0) {
      return isTouchScreen() ? "Chọn tệp trong máy" : "Thả tệp vào đây, hoặc bấm để chọn";
    }
    if (files.length === 1) {
      return files[0].name || "";
    }
    return `${files.length} tệp`;
  }

  function resolveInput(target) {
    if (!target) return null;
    if (typeof target === "string") return document.getElementById(target);
    return target;
  }

  function sync(target) {
    const input = resolveInput(target);
    if (!input) return;
    const drop = input.closest(".file-drop");
    const bold = drop ? drop.querySelector("b") : null;
    if (bold) bold.textContent = formatLabel(input.files);
  }

  function clear(target) {
    const input = resolveInput(target);
    if (!input) return;
    input.value = "";
    sync(input);
  }

  function refresh() {
    document.querySelectorAll(".file-drop input[type='file']").forEach(sync);
  }

  function bind(drop) {
    if (!drop || drop.dataset.fileDropBound) return;
    const input = drop.querySelector("input[type='file']");
    if (!input) return;
    drop.dataset.fileDropBound = "1";

    input.addEventListener("change", () => sync(input));
    if (input.form) {
      input.form.addEventListener("reset", () => {
        setTimeout(() => sync(input), 0);
      });
    }

    drop.addEventListener("dragenter", (e) => {
      e.preventDefault();
      drop.classList.add("is-over");
    });
    drop.addEventListener("dragover", (e) => {
      e.preventDefault();
      drop.classList.add("is-over");
    });
    drop.addEventListener("dragleave", (e) => {
      if (!e.relatedTarget || !drop.contains(e.relatedTarget)) {
        drop.classList.remove("is-over");
      }
    });
    // The input takes no dropped file by itself once dragover was answered here: it is handed over, as if it had been chosen.
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("is-over");
      if (!e.dataTransfer.files.length) return;
      input.files = e.dataTransfer.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });

    sync(input);
  }

  /** A file let go beside a drop zone must not open in place of the app. */
  function refuse(e) {
    if (e.defaultPrevented || !e.dataTransfer?.types.includes("Files")) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "none";
  }
  root.addEventListener("dragover", refuse);
  root.addEventListener("drop", refuse);

  function init() {
    document.querySelectorAll(".file-drop").forEach(bind);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  root.FocusDeskFileDrop = { init, sync, clear, refresh };
})(typeof globalThis !== "undefined" ? globalThis : window);
