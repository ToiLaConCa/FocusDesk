/**
 * FocusDesk statistics (CONTRACT C32) and the three schedulers compared in a simulation (C33), on one sheet with two tabs.
 * Every text from the server is written with textContent.
 */
(function (root) {
  "use strict";

  const NAMES = { sm2: "SM-2", leitner: "Leitner", fixed: "Lịch cố định" };
  const LEARNERS = { "fast-forget": "Mau quên", medium: "Vừa", "slow-forget": "Nhớ lâu", "slower-forget": "Nhớ lâu hơn", "slowest-forget": "Nhớ rất lâu" };
  const TABS = { mine: "/api/stats", compare: "/api/compare" };
  const view = { tab: "mine", learner: "medium", data: null };

  const $ = (id) => document.getElementById(id);
  const number = (value, digits = 0) => Number(value).toLocaleString("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const percent = (part, whole) => (whole ? `${number((part / whole) * 100)}%` : "–");
  const dayLabel = (iso) => iso.slice(5).split("-").reverse().join("/");

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (name in node) node[name] = value;
      else node.setAttribute(name, value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined));
    return node;
  }

  function svg(tag, attributes, ...children) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    node.append(...children);
    return node;
  }

  const section = (title, ...children) => el("section", { className: "numbers-part" }, el("h3", { textContent: title }), ...children);
  const note = (text) => el("p", { className: "numbers-note", textContent: text });

  function table(caption, heads, rows) {
    const cell = (value, first) => (value instanceof Node ? value : el(first ? "th" : "td", first ? { scope: "row", textContent: value } : { textContent: value }));
    return el("div", { className: "numbers-table" }, el("table", {},
      el("caption", { className: "sr-only", textContent: caption }),
      el("thead", {}, el("tr", {}, ...heads.map((head) => el("th", { scope: "col", textContent: head })))),
      el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map((value, i) => cell(value, i === 0)))))));
  }

  const legend = (items) => el("p", { className: "numbers-legend" }, ...items.map(([key, text]) => el("span", {}, el("i", { className: `key-${key}` }), text)));

  // ---- What the learner did ----

  // One column a day, `parts` from the bottom up. The words of a column are its tooltip and what a screen reader says.
  function columns(label, days, parts, words) {
    const top = Math.max(1, ...days.map((day) => parts.reduce((sum, [key]) => sum + day[key], 0)));
    const tip = el("p", { className: "numbers-tip", ariaHidden: "true" });
    const bars = days.map((day, i) => {
      const bar = el("li", { tabIndex: i === days.length - 1 ? 0 : -1, ariaLabel: words(day) },
        ...parts.filter(([key]) => day[key]).map(([key, className]) => el("i", { className, style: `height:${(day[key] / top) * 100}%` })));
      const show = () => { tip.textContent = words(day); };
      const hide = () => { tip.textContent = ""; };
      bar.addEventListener("pointerenter", show);
      bar.addEventListener("focus", show);
      bar.addEventListener("pointerleave", hide);
      bar.addEventListener("blur", hide);
      if ((days.length - 1 - i) % Math.ceil(days.length / 6) === 0) bar.append(el("small", { textContent: dayLabel(day.date), ariaHidden: "true" }));
      return bar;
    });
    const list = el("ol", { className: "numbers-columns", ariaLabel: `${label}, dùng phím mũi tên để xem từng ngày` }, ...bars);
    list.addEventListener("keydown", (event) => { // One stop for Tab, the arrows go from day to day.
      const next = bars[bars.indexOf(event.target) + ({ ArrowLeft: -1, ArrowRight: 1 }[event.key] || 0)];
      if (!next || next === event.target) return;
      event.target.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    });
    return el("div", { className: "numbers-chart" }, el("div", { className: "numbers-top" }, el("span", { textContent: `cao nhất ${number(top)} câu` }), tip),
      list);
  }

  function tile(value, label, hint) {
    return el("div", { className: "numbers-tile" }, el("b", { textContent: value }), el("span", { textContent: label }), hint ? el("small", { textContent: hint }) : null);
  }

  function drawMine(data) {
    const sum = (list, key) => list.reduce((total, item) => total + item[key], 0);
    const answered = sum(data.days, "answered");
    const right = sum(data.days, "right");
    const known = sum(data.subjects, "known");
    const total = sum(data.subjects, "total");
    const rules = data.rule_questions;
    return [
      el("div", { className: "numbers-tiles" },
        tile(number(answered), "lượt trả lời", "30 ngày qua"),
        tile(percent(right, answered), "trả lời đúng", "30 ngày qua"),
        tile(percent(known, total), "đã ghi nhớ", `${number(known)}/${number(total)} câu`),
        tile(data.reviews_to_known === null ? "–" : number(data.reviews_to_known, 1), "lượt để nhớ một câu", data.reviews_to_known === null ? "chưa có câu nào đã ghi nhớ" : "trung bình")),
      section("Mỗi ngày", answered
        ? el("div", {}, legend([["right", "Đúng"], ["wrong", "Sai"]]),
          columns("Số lượt trả lời mỗi ngày", data.days.map((day) => ({ ...day, wrong: day.answered - day.right })), [["right", "key-right"], ["wrong", "key-wrong"]],
            (day) => (day.answered ? `${dayLabel(day.date)}: ${day.right} đúng, ${day.wrong} sai` : `${dayLabel(day.date)}: không học`)))
        : note("30 ngày qua chưa có câu trả lời nào.")),
      section("Từng môn", data.subjects.length
        ? table("Tỷ lệ đúng và tỷ lệ đã ghi nhớ của từng môn", ["Môn", "Lượt trả lời", "Đúng", "Đã ghi nhớ"],
          data.subjects.map((s) => [s.name, number(s.answered), percent(s.right, s.answered), `${percent(s.known, s.total)} (${s.known}/${s.total})`]))
        : note("Chưa có môn nào.")),
      section("Câu đến hạn, 14 ngày tới", sum(data.due, "count")
        ? columns("Số câu đến hạn mỗi ngày", data.due, [["count", "key-due"]], (day) => `${dayLabel(day.date)}: ${day.count} câu đến hạn`)
        : note("Chưa có câu nào đến hạn trong 14 ngày tới.")),
      section("Câu hay sai", data.often_wrong.length
        ? el("ol", { className: "numbers-wrong" }, ...data.often_wrong.map((q) => el("li", {}, el("span", { textContent: q.question }), el("em", { textContent: `${q.wrong_count} lần` }))))
        : note("Chưa có câu hay sai.")),
      rules.total ? note(`Bộ sinh câu đã tạo ${number(rules.total)} câu từ tài liệu của bạn. Bạn đã bỏ hoặc báo hỏng ${number(rules.reported)} câu.`) : null,
    ];
  }

  // ---- The three schedulers ----

  const BOX = { width: 720, height: 250, left: 44, right: 12, top: 12, bottom: 30 };

  function lines(learner, days) {
    const x = (i) => BOX.left + (i / (days - 1)) * (BOX.width - BOX.left - BOX.right);
    const y = (share) => BOX.top + (1 - share) * (BOX.height - BOX.top - BOX.bottom);
    const picture = svg("svg", { viewBox: `0 0 ${BOX.width} ${BOX.height}`, role: "img", "aria-label": "Tỷ lệ còn nhớ trước khi ôn theo ngày của ba thuật toán; số nằm trong bảng bên dưới" });
    for (const share of [0, 0.25, 0.5, 0.75, 1]) {
      picture.append(svg("line", { class: "grid", x1: BOX.left, x2: BOX.width - BOX.right, y1: y(share), y2: y(share) }),
        svg("text", { x: BOX.left - 8, y: y(share) + 4, "text-anchor": "end" }, `${share * 100}%`));
    }
    for (const day of [1, 15, 30, 45, 60].filter((d) => d <= days)) picture.append(svg("text", { x: x(day - 1), y: BOX.height - 8, "text-anchor": day === days ? "end" : "middle" }, `ngày ${day}`));
    for (const a of learner.algorithms) picture.append(svg("polyline", { class: `line-${a.id}`, points: a.daily.map((share, i) => `${x(i).toFixed(1)},${y(share).toFixed(1)}`).join(" ") }));
    const hair = svg("line", { class: "hair", y1: BOX.top, y2: BOX.height - BOX.bottom, visibility: "hidden" });
    picture.append(hair);

    const tip = el("p", { className: "numbers-tip" });
    const slider = el("input", { type: "range", min: 1, max: days, value: days, ariaLabel: "Xem số của ngày" });
    const read = (day) => {
      hair.setAttribute("x1", x(day - 1));
      hair.setAttribute("x2", x(day - 1));
      hair.setAttribute("visibility", "visible");
      slider.value = day;
      const words = learner.algorithms.map((a) => `${NAMES[a.id]} ${number(a.daily[day - 1] * 100)}%`).join(" · ");
      tip.textContent = `Ngày ${day}: ${words}`;
      slider.setAttribute("aria-valuetext", tip.textContent);
    };
    picture.addEventListener("pointermove", (event) => {
      const area = picture.getBoundingClientRect();
      const at = ((event.clientX - area.left) / area.width) * BOX.width;
      read(Math.min(days, Math.max(1, Math.round(((at - BOX.left) / (BOX.width - BOX.left - BOX.right)) * (days - 1)) + 1)));
    });
    slider.addEventListener("input", () => read(Number(slider.value)));
    read(days);
    return el("div", { className: "numbers-chart" }, legend(learner.algorithms.map((a) => [a.id, NAMES[a.id]])), picture, slider, tip);
  }

  const best = (algorithms, key) => algorithms.reduce((top, a) => (a[key] > top[key] ? a : top));
  /** SM-2 against Leitner before the reviews. A gap within the two spreads counts as even (docs/sim.md). */
  const duel = (learner) => {
    const [sm2, leitner] = ["sm2", "leitner"].map((id) => learner.algorithms.find((a) => a.id === id));
    const gap = sm2.before - leitner.before;
    return Math.abs(gap) <= sm2.before_sd + leitner.before_sd ? "even" : gap > 0 ? "sm2" : "leitner";
  };

  /** Printed in bold; nobody when SM-2 and Leitner are even before the reviews. */
  const winner = (learner, key) => (key === "before" && duel(learner) === "even" ? null : best(learner.algorithms, key));

  /** Share still known after one day when the stability is S days: R = exp(-1/S) (docs/sim.md). */
  const afterADay = (stability) => `${number(Math.exp(-1 / stability) * 100)}%`;

  const plain = (value) => value.toLocaleString("vi-VN");

  /** The groups are assumptions, not measured people: say which numbers were chosen. */
  const assumed = (learner) => note(`Nhóm “${LEARNERS[learner.id].toLowerCase()}” là giả định, không đo trên người thật. Độ bền trí nhớ S lúc đầu là ${plain(learner.s0)} ngày (qua một ngày còn nhớ ${afterADay(learner.s0)}). Nhớ đúng thì S nhân ${plain(learner.growth)}. Quên thì S về ${plain(learner.s0 / 2)} ngày (qua một ngày còn ${afterADay(learner.s0 / 2)}).`);

  function drawCompare(data) {
    const learner = data.cases.find((c) => c.id === view.learner);
    const named = (a) => el("th", { scope: "row" }, el("i", { className: `key-${a.id}` }), NAMES[a.id]);
    const strong = (text, on) => el("td", {}, on ? el("b", { textContent: text }) : text);
    const thrifty = best(learner.algorithms, "per_review");
    const lowest = learner.algorithms.reduce((low, a) => (a.retention < low.retention ? a : low));
    const names = (cases) => cases.map((c) => LEARNERS[c.id].toLowerCase()).join(", ") || "không có";
    const groups = (result) => names(data.cases.filter((c) => duel(c) === result));
    const [fast, medium] = ["fast-forget", "medium"].map((id) => data.cases.find((c) => c.id === id));
    const later = () => note(`* Thêm sau khi đã xem kết quả của ba nhóm đầu: ${names(data.cases.filter((c) => c.added_later))}. Số đo trước khi ôn cũng thêm sau.`);
    const byLearner = (key) => table(key === "before" ? "Tỷ lệ nhớ trước khi ôn theo kiểu người học" : "Tỷ lệ nhớ sau khi ôn theo kiểu người học",
      ["Người học", ...learner.algorithms.map((a) => NAMES[a.id])], data.cases.map((c) => [
        `${LEARNERS[c.id]}${c.added_later ? " *" : ""}`, ...c.algorithms.map((a) => strong(`${number(a[key] * 100, 1)}%`, a === winner(c, key)))]));
    return [
      note(`Người học giả lập, ${data.items} câu trong ${data.days} ngày, trung bình ${data.seeds} lần chạy. Cả ba dùng cùng bộ câu và cùng may rủi. Đây không phải số liệu của bạn, và kết luận chỉ đúng trong phạm vi mô phỏng.`),
      el("div", { className: "numbers-choice", role: "group", ariaLabel: "Kiểu người học" }, ...data.cases.map((c) => el("button", {
        type: "button", textContent: LEARNERS[c.id], ariaPressed: String(c.id === view.learner), onclick: () => pick(c.id) }))),
      assumed(learner),
      section("Tỷ lệ còn nhớ theo ngày, đo trước khi ôn", lines(learner, data.days)),
      section("Kết quả", table("Kết quả của ba thuật toán", ["Thuật toán", "Nhớ trước khi ôn", "Nhớ sau khi ôn", "Tổng lượt ôn", "Nhớ sau khi ôn, trên 100 lượt"], learner.algorithms.map((a) => [
        named(a), ...["before", "retention"].map((key) => strong(`${number(a[key] * 100, 1)}%`, a === winner(learner, key))), number(a.reviews), strong(`${number(a.per_review * 100, 2)}%`, a === thrifty)])),
      note("Hãy so bằng cột “trước khi ôn”. Cột “sau khi ôn” tính câu vừa ôn là nhớ, kể cả khi vừa trả lời sai, nên ôn càng nhiều thì số càng cao."),
      thrifty === lowest ? note(`${NAMES[thrifty.id]} đứng đầu cột cuối vì ôn rất ít, không phải vì nhớ tốt: sau khi ôn cũng chỉ nhớ ${number(thrifty.retention * 100, 1)}%.`) : null),
      section("Đổi kiểu người học thì sao: nhớ trước khi ôn", byLearner("before"),
        note(`Trước khi ôn, SM-2 thua Leitner về tỷ lệ nhớ ở nhóm: ${groups("leitner")}. Hơn ở nhóm: ${groups("sm2")}. Ngang nhau ở nhóm: ${groups("even")}.`),
        note(`Vì sao hai nhóm “mau quên” và “vừa” thấp ở mọi cách: qua một ngày đã chỉ còn ${afterADay(fast.s0)} và ${afterADay(medium.s0)}. Mỗi lần quên, S lại về một nửa S lúc đầu, nên hôm sau chỉ còn ${afterADay(fast.s0 / 2)} và ${afterADay(medium.s0 / 2)}. Không cách nào ôn dày hơn một lần mỗi ngày.`), later()),
      section("Đổi kiểu người học thì sao: nhớ sau khi ôn", byLearner("retention"), later()),
    ];
  }

  function pick(id) {
    view.learner = id;
    draw();
    $("numbersBody").querySelector("[aria-pressed='true']").focus({ preventScroll: true });
  }

  // ---- The sheet ----

  function draw() {
    $("numbersBody").replaceChildren(...(view.tab === "mine" ? drawMine : drawCompare)(view.data).filter(Boolean));
  }

  async function show(tab) {
    Object.assign(view, { tab, data: null });
    for (const name of Object.keys(TABS)) {
      const button = $(`numbersTab-${name}`);
      button.setAttribute("aria-selected", String(name === tab));
      button.tabIndex = name === tab ? 0 : -1;
    }
    const body = $("numbersBody");
    body.setAttribute("aria-labelledby", `numbersTab-${tab}`);
    body.scrollTop = 0;
    body.replaceChildren(note("Đang tải…"));
    const snap = FocusDeskSession.snapshot(() => view.tab === tab);
    try {
      const data = await api(TABS[tab], { timeoutMs: 20000 }, snap);
      FocusDeskSession.commitIfCurrent(snap, () => {
        view.data = data;
        draw();
      });
    } catch (_) {
      FocusDeskSession.commitIfCurrent(snap, () => body.replaceChildren(note("Chưa lấy được số liệu."),
        el("button", { type: "button", className: "btn btn-ghost", textContent: "Thử lại", onclick: () => show(tab) })));
    }
  }

  function open(tab) {
    openModal("numbersModal");
    return show(tab);
  }

  /** A new day began: the open sheet shows the numbers of the old one. */
  function refresh() {
    if (!$("numbersModal").classList.contains("hidden")) show(view.tab);
  }

  function arrows(event) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    show(view.tab === "mine" ? "compare" : "mine");
    $(`numbersTab-${view.tab}`).focus();
  }

  root.FocusDeskStats = { open, show, refresh, arrows };
})(window);
