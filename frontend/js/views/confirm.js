/* The question before something is deleted or signed out: #confirmDialog in index.html. */

/** Asks before something that cannot be taken back, in place of confirm(). True only when the button of the action was pressed. */
function askConfirm(title, text, yes) {
  const box = document.getElementById("confirmDialog");
  if (box.open) return Promise.resolve(false);
  document.getElementById("confirmTitle").textContent = title;
  document.getElementById("confirmText").textContent = text;
  document.getElementById("confirmYes").textContent = yes;
  box.returnValue = "";
  box.showModal();
  return new Promise((resolve) => box.addEventListener("close", () => resolve(box.returnValue === "yes"), { once: true }));
}
