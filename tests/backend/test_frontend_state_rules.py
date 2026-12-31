"""docs/ARCHITECTURE.md rule 3, checked on the source: after an await, app state changes only inside commitIfCurrent."""

import re
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[2] / "frontend" / "js"
SCENES = {"desk.js", "corner.js"}  # closed scenes: see test_the_scenes_touch_nothing_of_the_app
FILES = [path for path in sorted(JS.rglob("*.js")) if path.name not in {"db.js", "session.js", "study-session.js"}]
# Same sources as the queue or the row itself: they name their owner inside.
OWNED_WRITES = (
    r"FocusDeckDB\.(?:save\w+|put|putMany|delete|clear|setMeta|setAskConfidence|setSyncCursor|setLastSyncedAt"
    r"|applyPull|applyAnswerResult|enqueueSyncEvent|enqueueUpload|removeSyncEvents)\("
)


def code_only(source):
    """The source with comments, strings and template text blanked out; positions do not move."""
    out, i, stack = list(source), 0, []  # stack: brace depth at each open ${

    def blank(start, end):
        for k in range(start, end):
            if out[k] != "\n":
                out[k] = " "

    def template(start):
        """Blanks template text from ``start`` to the closing backtick or the next ${; returns where code goes on."""
        k = start
        while source[k] != "`" and source[k:k + 2] != "${":
            k += 2 if source[k] == "\\" else 1
        blank(start, k)
        if source[k] == "`":
            return k + 1
        stack.append(0)
        return k + 2

    while i < len(source):
        c, two = source[i], source[i:i + 2]
        if two in ("//", "/*"):
            end = source.find("\n" if two == "//" else "*/", i)
            end = len(source) if end < 0 else end + (0 if two == "//" else 2)
            blank(i, end)
            i = end
        elif c in "\"'":
            end = i + 1
            while source[end] != c:
                end += 2 if source[end] == "\\" else 1
            blank(i + 1, end)
            i = end + 1
        elif c == "/" and re.search(r"[(,=:\[!&|?{};]\s*$|return\s*$", source[max(0, i - 12):i]):
            end, in_class = i + 1, False
            while source[end] != "/" or in_class:
                in_class = source[end] == "[" or (in_class and source[end] != "]")
                end += 2 if source[end] == "\\" else 1
            blank(i + 1, end)
            i = end + 1
        elif c == "`":
            i = template(i + 1)
        elif c == "}" and stack and stack[-1] == 0:
            stack.pop()
            i = template(i + 1)
        else:
            if stack and c in "{}":
                stack[-1] += 1 if c == "{" else -1
            i += 1
    return "".join(out)


def closing(code, start):
    """Index after the bracket that closes the one at ``start``."""
    depth, pairs = 0, {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}
    for i in range(start, len(code)):
        depth += pairs.get(code[i], 0)
        if depth == 0:
            return i + 1
    raise AssertionError("unbalanced source")


def functions(code):
    """(name, is async, body start, body end) of every function, method and arrow function with a body."""
    pattern = r"(async\s+)?function\s*(\w*)\s*(\()|(async\s*)?(\()(?=[^()]*(?:\([^()]*\)[^()]*)*\)\s*=>)|(async\s+)?\b\w+\s*=>\s*\{"
    for m in re.finditer(pattern, code):
        opening = m.start(3) if m.group(3) else m.start(5) if m.group(5) else None
        after = closing(code, opening) if opening is not None else m.start()
        brace = re.compile(r"\s*(?:=>\s*)?\{" if opening is not None else r"(?:async\s+)?\w+\s*=>\s*\{").match(code, after)
        if brace:
            start = brace.end() - 1
            yield m.group(2) or "", bool(m.group(1) or m.group(4) or m.group(6)), start, closing(code, start)


def spans(code, pattern, start, end):
    """Spans of the bracket that ends each match of ``pattern``."""
    return [(m.end() - 1, closing(code, m.end() - 1)) for m in re.compile(pattern).finditer(code, start, end)]


# Timers and layout measurements: not data of an account or a subject.
SCREEN_ONLY = {"_arenaFooterObserver", "lastHomeCompactViewport", "uploadPollingTimer"}
# The one function that changes who is signed in; it cannot be tied to the earlier sign-in.
SIGN_IN = {"signIn"}
# They only return data (or a hash) to a caller that commits it through the gate.
READERS = {
    "computeFileSHA256", "readSubjectChapters", "hasQueuedMoodForToday", "buildOfflinePathData",
    "getCachedSessionsForSubject", "readDailyPlan",
}
# The check stands right before the call: `if (isCurrent(snap)) call()` or `if (!isCurrent(snap)) return; await call()`.
GUARDED = re.compile(r"isCurrent\(snap\)[^;{}]*(?:return[^;]*;|\{[^;{}]*return[^;]*;\s*\})?[^;]*$")


def writes_pattern(code):
    lets = [name for name in re.findall(r"^let (\w+)", code, re.MULTILINE) if name not in SCREEN_ONLY]
    names = "|".join([r"state", r"window\._(?!toastTimer)\w+", *lets])
    return re.compile(
        rf"(?<![\w.])(?:delete\s+)?(?:{names})(?:\.\w+|\[[^\]]*\])*\s*(?:=(?![=>])|\+\+|--|[-+*/|&?]{{1,2}}=)"
        r"|(?<![\w.])delete\s+(?:state|" + ("|".join(lets) or "state") + r")\b"
        r"|localStorage\.(?:setItem|removeItem)\("
    )


def writers(code):
    """Plain functions that change state, directly or through another one."""
    plain = {name: (start, end) for name, is_async, start, end in functions(code) if name and not is_async}
    pattern = writes_pattern(code)
    found = {name for name, span in plain.items() if pattern.search(code, *span)}
    while True:
        calls = re.compile(rf"(?<![\w.])(?:{'|'.join(sorted(found)) or '$^'})\(")
        more = {name for name, span in plain.items() if calls.search(code, *span)}
        if more <= found:
            return found
        found |= more


def late_spans(code):
    """(function, start, end) of the code that runs after an await or in a then()."""
    for name, is_async, start, end in functions(code):
        if is_async:
            loops = spans(code, r"\b(?:for|while)\s*(?:await\s*)?\(", start, end)
            waits = [m.start() for m in re.compile(r"\bawait\b").finditer(code, start, end)]
            for head, head_end in loops:
                body = re.compile(r"\s*\{").match(code, head_end)
                if body and any(head < wait < closing(code, body.end() - 1) for wait in waits):
                    waits.append(head)
            if waits:
                yield name or "(arrow)", min(waits), end
    for start, end in spans(code, r"\.then\s*\(", 0, len(code)):
        yield "then()", start, end
    for start, end in spans(code, r"\bset(?:Timeout|Interval)\s*\(", 0, len(code)):
        yield "timer", start, end


def late_writes(source):
    code = code_only(source)
    allowed = spans(code, r"(?:commitIfCurrent|commitToArena)\s*\(", 0, len(code))
    names = writers(code) - {"commitToArena"}  # a gate like commitIfCurrent: it checks, then closes the old lesson
    pattern = re.compile(writes_pattern(code).pattern + (rf"|(?<![\w.])(?:{'|'.join(sorted(names))})\(" if names else ""))
    found = {}
    for name, start, end in late_spans(code):
        if name in SIGN_IN:
            continue
        for m in pattern.finditer(code, start, end):
            if not any(start <= a < m.start() < b for a, b in allowed):
                line = source.count("\n", 0, m.start()) + 1
                found[line] = f"{line} {name}: {source.splitlines()[line - 1].strip()}"
    return [found[line] for line in sorted(found)]


@pytest.mark.parametrize("path", [path for path in FILES if path.name not in SCENES], ids=lambda path: path.name)
def test_state_changes_after_an_await_go_through_the_gate(path):
    assert late_writes(path.read_text()) == []


@pytest.mark.parametrize("path", [path for path in FILES if path.name not in SCENES], ids=lambda path: path.name)
def test_local_writes_and_later_requests_name_their_sign_in(path):
    """An owner is taken when the work starts; the default would take whoever is signed in by then."""
    source = path.read_text()
    code = code_only(source)
    missing = [
        source.splitlines()[source.count("\n", 0, start)].strip()
        for start, end in spans(code, OWNED_WRITES, 0, len(code))
        if not re.search(r"\b(?:owner|snap\.user)\b", code[start:end])
    ]
    late = [(start, end) for _, start, end in late_spans(code)]
    missing += [
        source.splitlines()[source.count("\n", 0, start)].strip()
        for start, end in spans(code, r"(?<![\w.])(?<!function )api\(", 0, len(code))
        if any(a < start < b for a, b in late) and not re.search(r"\bsnap\b", code[start:end])
    ]
    assert missing == []


def late_starts(source):
    """Late calls of async functions with something from before the wait (a subject id, a question).

    Each takes its own snapshot, so it would use that for whoever is signed in by then. Without an argument
    (refreshAll) it only works for the current account.
    """
    code = code_only(source)
    names = {name for name, is_async, _, _ in functions(code) if name and is_async} - {"api"} - READERS
    allowed = spans(code, r"(?:commitIfCurrent|continueIfCurrent|commitToArena)\s*\(", 0, len(code))
    found = {}
    for name, start, end in late_spans(code) if names else ():
        if name in SIGN_IN:
            continue
        for m in re.compile(rf"(?<![\w.])(?:{'|'.join(sorted(names))})\(").finditer(code, start, end):
            if code.startswith("await", start) and m.start() < code.index(";", start):
                continue  # Part of the first awaited expression: it starts before the wait.
            call = code[m.start():closing(code, m.end() - 1)]
            carries = re.search(r"\((?!\s*\)$)(?!\s*\{\s*clearAuth)", call)
            guarded = GUARDED.search(code[start:m.start()])
            if carries and not guarded and not re.search(r"\bsnap\b", call) and not any(start <= a < m.start() < b for a, b in allowed):
                line = source.count("\n", 0, m.start()) + 1
                found[line] = f"{line} {name}: {source.splitlines()[line - 1].strip()}"
    return [found[line] for line in sorted(found)]


@pytest.mark.parametrize("path", [path for path in FILES if path.name not in SCENES], ids=lambda path: path.name)
def test_work_started_after_an_await_belongs_to_the_same_sign_in(path):
    assert late_starts(path.read_text()) == []


@pytest.mark.parametrize(("snippet", "caught"), [
    ("async function g() {}\nasync function f() { await x; await g(id); }", 1),
    ("async function g() {}\nasync function f() { await x; await g(); }", 0),
    ("async function g() {}\nasync function f() { await x; await S.continueIfCurrent(snap, () => g(id)); }", 0),
    ("async function g() {}\nasync function f() { await x; await g(id, snap); }", 0),
    ("async function g() {}\nasync function f() { await x; if (!S.isCurrent(snap)) return; await g(id); }", 0),
    ("async function g() {}\nasync function f() { await x; if (!S.isCurrent(snap)) return; await y(); await g(id); }", 1),
    ("async function g() {}\nfunction f() { setTimeout(() => g(id), 150); }", 1),
    ("async function g() {}\nfunction f() { S.commitIfCurrent(snap, () => { setTimeout(() => g(id), 150); }); }", 1),
])
def test_the_scan_of_later_starts(snippet, caught):
    assert len(late_starts(snippet)) == caught


@pytest.mark.parametrize(("snippet", "caught"), [
    ("async function f() { const a = await g(); state.x = a; }", 1),
    ("async function f() { state.x = 1; await g(); }", 0),
    ("async function f() { for (const a of b) { state.x = a; await g(); } }", 1),
    ("async function f() { await g(); S.commitIfCurrent(snap, () => { state.x = 1; }); }", 0),
    ("function f() { S.commitIfCurrent(snap, () => { g().then((r) => { state.x = r; }); }); }", 1),
    ("function h() { state.x = 1; }\nfunction k() { h(); }\nasync function f() { await g(); k(); }", 1),
    ("let cache = null;\nasync function f() { cache = await g(); cache = 1; }", 1),
    ("async function f() { await g(); if (state.x === 1) return `state.x = ${1}`; }", 0),
    ("function f() { g().then((r) => { state.x = r; }); }", 1),
    ("const f = async () => { await g(); delete state.x[1]; };", 1),
])
def test_the_scan_itself(snippet, caught):
    assert len(late_writes(snippet)) == caught


def test_one_place_counts_the_questions_of_a_session():
    """docs/ARCHITECTURE.md rule 4."""
    sources = {path.relative_to(JS).as_posix(): path.read_text() for path in sorted(JS.rglob("*.js"))}
    raw_key = {name for name, text in sources.items() if re.search(r"[\"'`]counted:", text)}
    assert raw_key == {"db.js", "logic/session-count.js"}  # db.js: which keys a sign-out keeps, and the old form.
    adders = {name for name, text in sources.items() if re.search(r"completed_questions\s*:", code_only(text))}
    assert adders == {"logic/session-count.js"}
    # Server rows and refusals. Everything else goes through these two.
    writers = re.findall(r"function (\w+)|\bsessions\.put\(|objectStore\(\"sessions\"\)\.put\(", sources["db.js"])
    owners = [writers[:n][::-1] for n, name in enumerate(writers) if not name]
    assert [next(name for name in before if name) for before in owners] == ["_putServerSessions", "_uncountRefused"]
    assert not [name for name, text in sources.items() if "answered_today" in text or "todayAnswerStats" in text]


DRAWS = re.compile(
    r"\.(?:innerHTML|textContent|value|disabled|title|open)\s*=(?!=)|classList\.\w+\("
    r"|(?<![\w.])(?:showToast|openModal|closeModal|openAuthModal|(?:render|paint|update)\w+)\("
)


def late_draws(source):
    code = code_only(source)
    allowed = spans(code, r"(?:commitIfCurrent|continueIfCurrent|commitToArena)\s*\(", 0, len(code))
    found = {}
    for name, start, end in late_spans(code):
        for m in DRAWS.finditer(code, start, end):
            if name == "timer" or any(start <= a < m.start() < b for a, b in allowed):
                continue  # Timers here only end an animation.
            line = source.count("\n", 0, m.start()) + 1
            found[line] = f"{line} {name}: {source.splitlines()[line - 1].strip()}"
    return [found[line] for line in sorted(found)]


# ai-settings.js is not loaded: moved out of app.js as it was.
@pytest.mark.parametrize("path", sorted(p for p in (JS / "views").glob("*.js") if p.name not in {"ai-settings.js", *SCENES}), ids=lambda path: path.name)
def test_a_screen_is_drawn_after_an_await_only_through_the_gate(path):
    """docs/ARCHITECTURE.md rule 3. app.js is not scanned: sign-in itself draws after its own request."""
    assert late_draws(path.read_text()) == []


@pytest.mark.parametrize("name", sorted(SCENES))
def test_the_scenes_touch_nothing_of_the_app(name):
    """Why the scans above leave them out: such a scene draws only inside its own shadow root and reaches the app through `how` alone."""
    code = code_only((JS / "views" / name).read_text(encoding="utf-8"))
    assert re.findall(r"\b(?:state|api|fetch|localStorage|sessionStorage|indexedDB|FocusDeskSession|FocusDeckDB)\b(?!\s*:)", code) == []
    assert re.findall(r"\bdocument\.(?!createElement|createRange|execCommand|hidden|body|fonts|addEventListener|removeEventListener)\w+", code) == []


def test_the_scan_of_late_draws():
    assert len(late_draws("async function f() { await x; renderAll(); el.textContent = 1; }")) == 1
    assert late_draws("async function f() { await x; S.commitIfCurrent(snap, () => { renderAll(); }); }") == []


@pytest.mark.parametrize("path", sorted((JS / "logic").glob("*.js")), ids=lambda path: path.name)
def test_logic_files_only_compute(path):
    """docs/ARCHITECTURE.md rule 5."""
    code = code_only(path.read_text())
    assert not re.findall(r"\b(?:document|localStorage|indexedDB|FocusDeckDB|fetch|api|async|await|state)\b(?!\s*:)", code)


def test_every_request_of_a_sync_has_a_time_limit():
    """One request without a reply would hold the answers that wait for the next sync: only ask() may call api()."""
    code = code_only((JS / "sync.js").read_text(encoding="utf-8"))
    assert re.findall(r".*\bapi\(.*", code) == [
        "      const ask = (url, options = {}) => api(url, { timeoutMs: this.requestTimeoutMs, ...options }, snap);"
    ]


def test_app_js_only_gets_shorter():
    """docs/ARCHITECTURE.md rule 5: a screen's code goes to views/. Lower the number after moving code out, never raise it."""
    assert len((JS / "app.js").read_text().splitlines()) <= 2527


# Counters, timers, positions: they hold nothing of an account.
NO_ACCOUNT_DATA = SCREEN_ONLY | {
    "_moodChangeSeq", "_dailyPlanSeq", "_arenaStartSeq", "_noteDialogSeq", "_notesLoadSeq", "_uploadDocSeq",
    "_pathLoadSeq", "_pathScrollFrom", "_pathMotionCleanup", "_pathNodeInView",
}


def test_a_sign_out_empties_every_module_variable():
    """docs/ARCHITECTURE.md rule 3: a new variable is reset at sign-out, or listed above."""
    sources = [(JS / "app.js").read_text(), *(path.read_text() for path in sorted((JS / "views").glob("*.js")))]
    bodies = "".join(
        source[start:end]
        for source in sources
        for name, _, start, end in functions(code_only(source))
        if name in {"resetInMemoryUserState", "leavePathOfAccount"}
    )
    names = {name for source in sources for name in re.findall(r"^let (\w+)", source, re.MULTILINE)}
    assert not [name for name in sorted(names - NO_ACCOUNT_DATA) if not re.search(rf"\b{name} = ", bodies)]


def test_work_queued_after_a_failed_request_holds_back_a_reload():
    """Another tab's sign-in reloads this page: whatever queues work after an await runs inside keep()."""
    code = code_only("\n".join(path.read_text(encoding="utf-8") for path in FILES if path.name != "sync.js"))
    late = {
        name for name, body in re.findall(r"^async function (\w+)\([^)]*\) \{\n(.*?)^\}", code, re.DOTALL | re.MULTILINE)
        if re.search(r"\bawait\b.*FocusDeckDB\.enqueue(?:SyncEvent|Upload)\(", body, re.DOTALL)
    }
    kept = set(re.findall(r"FocusDeskSession\.keep\((\w+)\(", code))
    assert late and late <= kept
