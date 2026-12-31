/**
 * FocusDesk review screen: look through the questions of a document before learning them (CONTRACT C28, C30).
 * Every text from the server is written with textContent.
 */
(function (root) {
  "use strict";

  const PAGE = 50;
  const KINDS = { trac_nghiem: "Trắc nghiệm", tu_go: "Tự gõ đáp án", lat_the: "Lật thẻ", liet_ke: "Liệt kê" };
  const view = { docId: null, subjectId: null, parts: [], chosen: new Set(), next: null, changed: false, listSeq: 0, jobTimer: null };

  const $ = (id) => document.getElementById(id);

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name in node) node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  function button(label, icon, className, onclick) {
    const mark = el("span", { className: "review-icon", innerHTML: FocusDeckIcons.svg(icon) });
    return el("button", { type: "button", className: `btn btn-sm ${className}`, onclick }, mark, el("span", { textContent: label }));
  }

  function get(url, snap) {
    return api(url, { timeoutMs: 20000 }, snap);
  }

  function send(method, url, body, snap) {
    return api(url, { method, timeoutMs: 20000, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }, snap);
  }

  function plain(error) {
    if (!error.status) return "Không kết nối được máy chủ. Hãy thử lại.";
    return typeof error.detail === "string" ? error.detail : error.message;
  }

  function say(text) {
    const line = $("reviewStatus");
    if (line.textContent !== text) line.textContent = text;
  }

  // Work that belongs to this account and this document: what comes back later changes nothing else.
  function current(still = () => true) {
    const { docId } = view;
    return FocusDeskSession.snapshot(() => view.docId === docId && still());
  }

  // ---- Open and close ----

  async function open(docId) {
    if (!navigator.onLine) return showToast("Cần kết nối máy chủ để xem lại câu hỏi.");
    Object.assign(view, { docId, subjectId: null, parts: [], chosen: new Set(), next: null, changed: false });
    $("reviewFile").textContent = "";
    $("reviewCount").textContent = "";
    for (const id of ["reviewParts", "reviewList", "reviewAddForm"]) $(id).replaceChildren();
    for (const id of ["reviewGenerateBtn", "reviewStudyBtn", "reviewAllBtn", "reviewMoreBtn", "reviewJob", "reviewLeave"]) $(id).classList.add("hidden");
    $("reviewAddBtn").disabled = true;
    say("Đang tải...");
    openModal("reviewModal");
    const snap = current();
    try {
      let data = await get(`/api/documents/${docId}/parts`, snap);
      if (!data.parts.length) data = await divide(docId, data, snap);
      FocusDeskSession.commitIfCurrent(snap, () => showDocument(data));
    } catch (error) {
      FocusDeskSession.commitIfCurrent(snap, () => say(plain(error)));
    }
  }

  // A document from before the parts existed. Without its file the questions can still be looked through.
  async function divide(docId, data, snap) {
    try {
      return await send("POST", `/api/documents/${docId}/parts`, {}, snap);
    } catch (error) {
      return { ...data, problem: plain(error) };
    }
  }

  function showDocument(data) {
    view.subjectId = data.subject_id;
    $("reviewFile").textContent = data.filename;
    $("reviewAddBtn").disabled = false;
    say(data.problem || "");
    showParts(data.parts, true);
    if (data.job_id) watchJob(data.job_id);
    loadQuestions();
  }

  const unsaved = () => [...$("reviewModal").querySelectorAll("form")].some((form) => form.dataset.dirty);

  function close(force = false) {
    if (!force && unsaved()) {
      $("reviewLeave").classList.remove("hidden");
      $("reviewStayBtn").focus();
      return;
    }
    clearTimeout(view.jobTimer);
    const { changed, subjectId } = view;
    view.docId = null;
    closeModal("reviewModal");
    if (!changed) return;
    if (state.detailSubjectId === subjectId) {
      loadDetailDocs(subjectId);
      loadDetailQuestions(subjectId, state.detailChapterFilter || "");
    }
    refreshAll();
  }

  function stay() {
    $("reviewLeave").classList.add("hidden");
    $("reviewModal").querySelector("form[data-dirty] textarea").focus();
  }

  // ---- Parts ----

  const chosenIds = () => view.parts.filter((part) => view.chosen.has(part.id)).map((part) => part.id);
  const allChosen = () => view.chosen.size === view.parts.length;

  function partInfo(part) {
    const pages = part.trang_dau === null ? null : part.trang_dau === part.trang_cuoi ? `Trang ${part.trang_dau}` : `Trang ${part.trang_dau}–${part.trang_cuoi}`;
    const questions = part.trang_thai === "chua_tao" && !part.questions ? "chưa tạo câu" : `${part.questions} câu`;
    return [pages, `${part.so_tu.toLocaleString("vi-VN")} từ`, questions].filter(Boolean).join(" · ");
  }

  function showParts(parts, chooseAll = false) {
    view.parts = parts;
    if (chooseAll) view.chosen = new Set(parts.map((part) => part.id));
    const focused = document.activeElement?.dataset?.partId;
    $("reviewParts").replaceChildren(...parts.map((part) => el("li", {}, el("label", { className: "review-part" },
      el("input", {
        type: "checkbox", checked: view.chosen.has(part.id), "data-part-id": part.id,
        onchange: (event) => {
          view.chosen[event.target.checked ? "add" : "delete"](part.id);
          choiceChanged();
        },
      }),
      el("span", { className: "review-part-text" },
        el("b", { textContent: part.tieu_de }),
        el("small", { textContent: partInfo(part) }),
        part.loi_nhan ? el("small", { textContent: part.loi_nhan }) : null)))));
    if (focused) $("reviewParts").querySelector(`[data-part-id="${Number(focused)}"]`)?.focus();
    showPartButtons();
  }

  function showPartButtons() {
    const chosen = view.parts.filter((part) => view.chosen.has(part.id));
    const running = !$("reviewJob").classList.contains("hidden");
    $("reviewAllBtn").classList.toggle("hidden", view.parts.length < 2);
    $("reviewAllBtn").textContent = allChosen() ? "Bỏ chọn hết" : "Chọn tất cả";
    $("reviewGenerateBtn").classList.toggle("hidden", !view.parts.some((part) => part.trang_thai === "chua_tao"));
    $("reviewGenerateBtn").disabled = running || !chosen.some((part) => part.trang_thai === "chua_tao");
    $("reviewStudyBtn").classList.toggle("hidden", !view.parts.length);
    $("reviewStudyBtn").disabled = !chosen.some((part) => part.questions > 0);
  }

  function choiceChanged() {
    showPartButtons();
    loadQuestions();
  }

  function toggleAll() {
    view.chosen = new Set(allChosen() ? [] : view.parts.map((part) => part.id));
    for (const box of $("reviewParts").querySelectorAll("input")) box.checked = view.chosen.has(Number(box.dataset.partId));
    choiceChanged();
  }

  async function reloadParts() {
    const snap = current();
    try {
      const data = await get(`/api/documents/${view.docId}/parts`, snap);
      FocusDeskSession.commitIfCurrent(snap, () => showParts(data.parts));
    } catch (_) { /* The numbers stay as they were; the next change asks again. */ }
  }

  // ---- Questions for the parts that have none ----

  async function generate() {
    const snap = current();
    $("reviewGenerateBtn").disabled = true;
    try {
      const { job_id: jobId } = await send("POST", `/api/documents/${view.docId}/generate`, { phan_ids: chosenIds() }, snap);
      FocusDeskSession.commitIfCurrent(snap, () => watchJob(jobId));
    } catch (error) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        say(plain(error));
        showPartButtons();
      });
    }
  }

  function watchJob(jobId) {
    const snap = current();
    clearTimeout(view.jobTimer);
    $("reviewJob").classList.remove("hidden");
    $("reviewJobFill").style.transform = "scaleX(0)";
    showPartButtons();
    say("Đang tạo câu...");
    const ask = async () => {
      const job = await api(`/api/jobs/${encodeURIComponent(jobId)}`, { timeoutMs: 5000 }, snap)
        .catch((error) => (error.status === 404 ? { status: "failed" } : null));
      FocusDeskSession.commitIfCurrent(snap, () => {
        if (job && (job.status === "ready" || job.status === "failed")) return finishJob(job);
        showProgress(job);
        view.jobTimer = setTimeout(ask, 1000);
      });
    };
    ask();
  }

  function showProgress(job) {
    if (!job) return say("Mất kết nối, đang thử lại...");
    const { parts_done: done = 0, parts_total: total } = job.result || {};
    say(total ? `Đang tạo câu: phần ${Math.min(done + 1, total)}/${total}` : "Đang tạo câu...");
    $("reviewJobFill").style.transform = `scaleX(${total ? done / total : 0})`;
  }

  function finishJob(job) {
    $("reviewJob").classList.add("hidden");
    view.changed = true;
    say(job.status === "ready" ? job.result?.message || "Đã tạo xong." : jobErrorText(job.error));
    showPartButtons();
    reloadParts();
    loadQuestions();
  }

  async function study() {
    if (unsaved()) return close();
    const snap = current();
    $("reviewStudyBtn").disabled = true;
    await launchDaySession(view.subjectId, undefined, null, null, chosenIds());
    FocusDeskSession.commitIfCurrent(snap, () => {
      showPartButtons();
      if ($("studyModal").classList.contains("hidden")) return;
      close(true);
      closeModal("subjectDetailModal");
    });
  }

  // ---- The list ----

  async function loadQuestions(more = false) {
    const seq = ++view.listSeq;
    const { docId, subjectId } = view;
    if (!subjectId) return;
    const parts = view.parts.length && !allChosen() ? chosenIds() : null;
    if (parts && !parts.length) {
      showQuestions([], false);
      $("reviewCount").textContent = "Chọn ít nhất một phần để xem câu hỏi.";
      $("reviewMoreBtn").classList.add("hidden");
      return;
    }
    const query = new URLSearchParams({ document_id: docId, limit: PAGE });
    if (parts) query.set("phan_ids", parts.join(","));
    if (more && view.next) query.set("cursor", view.next);
    const snap = current(() => seq === view.listSeq);
    try {
      const data = await get(`/api/subjects/${subjectId}/review?${query}`, snap);
      FocusDeskSession.commitIfCurrent(snap, () => {
        view.next = data.next_cursor;
        showQuestions(data.questions, more);
        $("reviewCount").textContent = data.total ? `${data.total} câu` : "Chưa có câu hỏi nào ở đây.";
        $("reviewMoreBtn").classList.toggle("hidden", !data.next_cursor);
      });
    } catch (error) {
      FocusDeskSession.commitIfCurrent(snap, () => { $("reviewCount").textContent = plain(error); });
    }
  }

  // A card with an open form stays as it is, whatever is loaded meanwhile.
  function showQuestions(questions, more) {
    const list = $("reviewList");
    const open = new Map([...list.children].filter((card) => card.querySelector("form")).map((card) => [card.dataset.id, card]));
    const cards = questions.map((question) => open.get(String(question.id)) || card(question));
    if (more) {
      list.append(...cards.filter((item) => !item.isConnected));
      cards[0]?.querySelector("button")?.focus({ preventScroll: true });
      return;
    }
    const lost = [...open.values()].filter((item) => !cards.includes(item));
    list.replaceChildren(...lost, ...cards);
  }

  function marked(source, answers) {
    const text = source.toLowerCase();
    const spans = answers.map((answer) => [text.indexOf(answer.toLowerCase()), answer.length]).filter(([at, size]) => at >= 0 && size).sort((a, b) => a[0] - b[0]);
    const quote = el("blockquote", { className: "review-source" });
    let end = 0;
    for (const [at, size] of spans) {
      if (at < end) continue;
      quote.append(source.slice(end, at), el("mark", { textContent: source.slice(at, at + size) }));
      end = at + size;
    }
    quote.append(source.slice(end));
    return quote;
  }

  function answerOf(question) {
    if (question.dang === "trac_nghiem") {
      return el("ul", { className: "review-options" }, ...question.options.map((option, i) => {
        const right = i === question.correct_index;
        return el("li", { className: right ? "is-right" : "" },
          el("span", { className: "review-icon", innerHTML: right ? FocusDeckIcons.svg("check") : "" }),
          el("span", {}, right ? el("span", { className: "sr-only", textContent: "Đáp án đúng: " }) : null, option));
      }));
    }
    if (question.dang === "liet_ke") return el("ul", { className: "review-options" }, ...question.options.map((option) => el("li", { className: "is-right", textContent: option })));
    return el("p", { className: "review-answer" }, "Đáp án: ", el("b", { textContent: question.options[0] || "" }));
  }

  function card(question) {
    const dropped = question.state === "bo";
    const answers = question.dang === "liet_ke" ? question.options : [question.options[question.correct_index] || ""];
    const item = el("li", { className: `review-card-item${dropped ? " is-dropped" : ""}`, "data-id": question.id },
      el("div", { className: "review-item-head" },
        el("span", { className: "review-kind", textContent: KINDS[question.dang] || question.dang }),
        dropped ? el("span", { className: "review-kind", textContent: "Đã bỏ" }) : null),
      el("p", { className: "review-question", textContent: question.question }),
      answerOf(question),
      question.explanation ? el("p", { className: "review-explain", textContent: question.explanation }) : null,
      question.source_excerpt ? marked(question.source_excerpt, answers) : null);
    const turn = button(dropped ? "Lấy lại" : "Bỏ", dropped ? "rotate-ccw" : "x", "btn-ghost", () => setDropped(item, question, !dropped));
    const edit = dropped ? null : button("Sửa", "pencil", "btn-ghost", () => editCard(item, question));
    for (const control of [turn, edit]) control?.setAttribute("aria-label", `${control.textContent}: ${question.question}`);
    turn.dataset.act = "turn";
    if (edit) edit.dataset.act = "edit";
    item.append(el("div", { className: "review-item-actions" }, edit, turn));
    return item;
  }

  function replaceCard(item, question, act) {
    const fresh = card(question);
    const focused = item.contains(document.activeElement) || document.activeElement === document.body;
    item.replaceWith(fresh);
    if (focused) fresh.querySelector(`[data-act="${act}"]`)?.focus({ preventScroll: true });
  }

  async function setDropped(item, question, drop) {
    const control = item.querySelector('[data-act="turn"]');
    if (control.disabled) return;
    control.disabled = true;
    const snap = current();
    try {
      await send("POST", `/api/questions/${drop ? "drop" : "restore"}`, { ids: [question.id] }, snap);
      FocusDeskSession.commitIfCurrent(snap, () => {
        view.changed = true;
        // New or learned: only the server knows, and the screen shows both the same.
        replaceCard(item, { ...question, state: drop ? "bo" : "moi" }, "turn");
        say(drop ? "Đã bỏ câu hỏi." : "Đã lấy lại câu hỏi.");
        reloadParts();
      });
    } catch (error) {
      FocusDeskSession.commitIfCurrent(snap, () => {
        control.disabled = false;
        say(plain(error));
      });
    }
  }

  // ---- Forms ----

  function field(label, control) {
    return el("label", { className: "review-field" }, el("span", { textContent: label }), control);
  }

  function answerFields(kind, question) {
    const options = question?.options || [];
    if (kind === "trac_nghiem") {
      const group = `right-${crypto.randomUUID()}`;
      return el("fieldset", { className: "review-choices" },
        el("legend", { textContent: "4 lựa chọn, chọn nút tròn ở đáp án đúng" }),
        ...[0, 1, 2, 3].map((i) => el("div", { className: "review-choice" },
          el("input", { type: "radio", name: group, value: String(i), checked: i === (question?.correct_index ?? 0), "aria-label": `Lựa chọn ${i + 1} là đáp án đúng` }),
          el("input", { type: "text", value: options[i] || "", maxLength: 200, autocomplete: "off", "aria-label": `Lựa chọn ${i + 1}` }))));
    }
    if (kind === "liet_ke") return field("Các ý, mỗi dòng một ý", el("textarea", { rows: 4, value: options.join("\n") }));
    return field("Đáp án", el("input", { type: "text", value: options[0] || "", maxLength: 200, autocomplete: "off" }));
  }

  function read(form, kind) {
    const areas = form.querySelector(".review-answers");
    const typed = kind === "liet_ke"
      ? areas.querySelector("textarea").value.split("\n").map((line) => line.trim()).filter(Boolean)
      : [...areas.querySelectorAll("input[type='text']")].map((input) => input.value);
    return {
      question: form.querySelector("[data-question]").value,
      options: typed,
      correct_index: Number(areas.querySelector("input[type='radio']:checked")?.value || 0),
      explanation: form.querySelector("[data-explain]").value,
    };
  }

  // `request` sends, `saved` shows the answer. The form keeps every word until the server has them.
  function form({ kind, question, request, saved, cancel, extra = [] }) {
    let shownKind = kind;
    const answers = el("div", { className: "review-answers" }, answerFields(kind, question));
    const problem = el("p", { className: "review-error", role: "alert" });
    const submit = el("button", { type: "submit", className: "btn btn-sm btn-primary", textContent: "Lưu" });
    const node = el("form", { className: "review-form", noValidate: true },
      ...extra,
      field("Câu hỏi", el("textarea", { rows: 2, value: question?.question || "", maxLength: 500, "data-question": "1" })),
      answers,
      field("Giải thích (không bắt buộc)", el("textarea", { rows: 2, value: question?.explanation || "", maxLength: 1000, "data-explain": "1" })),
      problem,
      el("div", { className: "review-item-actions" }, button("Hủy", "x", "btn-ghost", cancel), submit));
    node.addEventListener("input", () => { node.dataset.dirty = "1"; });
    node.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      problem.textContent = "";
      const snap = current();
      try {
        const stored = await request(read(node, shownKind), snap);
        FocusDeskSession.commitIfCurrent(snap, () => {
          view.changed = true;
          saved(stored);
          reloadParts();
        });
      } catch (error) {
        FocusDeskSession.commitIfCurrent(snap, () => {
          problem.textContent = plain(error);
          submit.disabled = false;
        });
      }
    });
    node.setKind = (next) => {
      shownKind = next;
      answers.replaceChildren(answerFields(next, null));
    };
    return node;
  }

  function editCard(item, question) {
    item.replaceChildren(form({
      kind: question.dang,
      question,
      cancel: () => replaceCard(item, question, "edit"),
      request: (values, snap) => send("PATCH", `/api/questions/${question.id}`, values, snap),
      saved: (stored) => {
        replaceCard(item, stored, "edit");
        say("Đã lưu câu hỏi.");
      },
    }));
    item.querySelector("textarea").focus();
  }

  function addQuestion() {
    const place = $("reviewAddForm");
    if (place.firstChild) return place.querySelector("[data-question]").focus();
    const clientId = crypto.randomUUID(); // The same for every try of this form: a second click makes no second question.
    const done = () => {
      place.replaceChildren();
      $("reviewAddBtn").focus();
    };
    const kinds = el("select", { onchange: () => node.setKind(kinds.value) }, ...Object.entries(KINDS).map(([value, textContent]) => el("option", { value, textContent })));
    const parts = el("select", {}, ...view.parts.map((part) => el("option", { value: String(part.id), textContent: part.tieu_de })));
    parts.value = String(chosenIds()[0] ?? view.parts[0]?.id ?? "");
    const node = form({
      kind: kinds.value,
      question: null,
      extra: [field("Dạng câu", kinds), view.parts.length ? field("Thuộc phần", parts) : null],
      cancel: done,
      request: (values, snap) => send("POST", `/api/subjects/${view.subjectId}/questions`,
        { ...values, client_id: clientId, dang: kinds.value, phan_id: view.parts.length ? Number(parts.value) : null }, snap),
      saved: (stored) => {
        done();
        $("reviewList").prepend(card(stored));
        say("Đã thêm câu hỏi.");
      },
    });
    place.replaceChildren(node);
    node.querySelector("[data-question]").focus();
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("reviewModal").addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || event.isComposing) return;
      event.preventDefault(); // app.js closes other paper dialogs with this key.
      if ($("reviewLeave").classList.contains("hidden")) close();
      else stay();
    });
  });

  root.FocusDeskReview = { open, close, stay, toggleAll, generate, study, addQuestion, more: () => loadQuestions(true) };
})(typeof globalThis !== "undefined" ? globalThis : window);
