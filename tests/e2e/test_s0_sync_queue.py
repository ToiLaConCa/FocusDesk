"""Exercise the real IndexedDB queue and sync timer with controlled push results."""

import pytest
from playwright.sync_api import sync_playwright


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


@pytest.fixture
def page(browser, live_server):
    page = browser.new_page()
    # Leave app startup disabled so only the test drives sync.
    page.route("**/js/app.js", lambda route: route.fulfill(body=""))
    page.goto(live_server)
    page.evaluate("""() => {
        localStorage.setItem("auth_token", "test");
        window.enqueue = id => FocusDeckDB.enqueueSyncEvent(
            'answer', {question_id: 42}, '2026-01-01T00:00:00Z', id);
        window.now = Date.now();
        Date.now = () => window.now;
        window.pushes = [];
        window.pulls = 0;
        window.delays = [];
        window.setTimeout = (fn, delay) => {
            delays.push(delay);
            window.retry = fn;
            return delays.length;
        };
        window.api = async (url, options) => {
            if (url.startsWith('/api/sync/pull')) pulls++;
            if (url !== '/api/sync/push') return {changes: {}};
            pushes.push(JSON.parse(options.body).events.map(e => e.event_id));
            if (window.failure) throw Object.assign(new Error(failure.message), failure);
            return window.result;
        };
    }""")
    yield page
    page.close()


def test_enqueue_order_across_reload(page):
    page.evaluate("""async () => {
        await Promise.all(['c','b','a'].map(enqueue));
        for (const [event_id, client_ts] of [['y','2030'],['z','2029'],['x','2030']])
            await FocusDeckDB.put('sync_queue', {event_id, client_ts});
    }""")
    page.reload()
    page.evaluate("FocusDeckDB.enqueueSyncEvent('answer', {}, '2000', 'd')")
    events = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert [e["event_id"] for e in events] == ["z", "x", "y", "c", "b", "a", "d"]
    assert [e["seq"] for e in events[3:]] == [1, 2, 3, 4]
    assert page.evaluate("FocusDeckDB.getMeta('sync_seq')") == 4


def test_permanent_and_success(page):
    page.evaluate("""async () => {
        await Promise.all(['a','b','c'].map(enqueue));
        window.result = {accepted:['a'], duplicate:['b'],
                         rejected:[{event_id:'c', code:'DAY_LOCKED'}]};
        await FocusDeckSync.sync();
    }""")
    assert page.evaluate("FocusDeckDB.getPendingSyncEvents()") == []
    failed = page.evaluate("FocusDeckDB.getMeta('sync_failed', [])")
    assert len(failed) == 1
    assert failed[0].pop("at")
    assert failed == [{"event_id": "c", "code": "DAY_LOCKED", "reason": "permanent",
                       "type": "answer", "payload": {"question_id": 42}}]
    assert page.locator("#syncStatusText").text_content() == "1 thao tác chưa đồng bộ được"


def test_an_answer_the_server_fails_on_waits_until_it_is_taken(page):
    """C20: a waiting answer is never given up. The wait doubles up to one minute."""
    page.evaluate("""async () => {
        await enqueue('a');
        window.result = {rejected:[{event_id:'a', code:'INTERNAL_ERROR'}]};
        await FocusDeckSync.sync();
    }""")
    for attempt in range(1, 9):
        pending = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
        assert [e["attempts"] for e in pending] == [attempt]
        assert page.evaluate("delays.at(-1)") == min(2000 * 2 ** (attempt - 1), 60000)
        page.evaluate("now += delays.at(-1); retry()")
        page.wait_for_function("!FocusDeckSync.isSyncing")
    assert page.evaluate("FocusDeckDB.getMeta('sync_failed', [])") == []
    assert page.locator("#syncStatusText").text_content() == "Chờ đồng bộ (1 mục)"
    page.evaluate("result = {accepted:['a']}; now += delays.at(-1); retry()")
    page.wait_for_function("!FocusDeckSync.isSyncing")
    assert page.evaluate("FocusDeckDB.getPendingSyncEvents()") == []


@pytest.mark.parametrize("error", [{"status": 503}, {"status": 429}, {"message": "database is locked"}])
def test_request_retry_network_does_not_count(page, error):
    page.evaluate("""async error => {
        await enqueue('a');
        window.failure = error;
        await FocusDeckSync.sync();
        now += delays.at(-1);
        window.failure = {message:'Failed to fetch'};
        await FocusDeckSync.sync();
    }""", error)
    assert page.evaluate("(async () => (await FocusDeckDB.getPendingSyncEvents())[0].attempts)()") == 1


@pytest.mark.parametrize("status", [429, None], ids=["429", "internal-error"])
def test_rapid_sync_respects_backoff(page, status):
    page.evaluate("""async status => {
        await enqueue('a');
        if (status) window.failure = {status};
        else window.result = {rejected:[{event_id:'a', code:'INTERNAL_ERROR'}]};
        await FocusDeckSync.sync();
        await enqueue('b');
        now += 500;
        for (let i = 0; i < 5; i++) await FocusDeckSync.sync(true);
    }""", status)
    assert page.evaluate("pushes") == [["a"]]
    assert page.evaluate("pulls") >= 5
    assert page.evaluate("delays.at(-1)") == 1500
    for attempt in range(1, 7):
        pending = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
        assert pending[0]["event_id"] == "a"
        assert pending[0]["attempts"] == attempt
        assert page.evaluate("FocusDeckDB.getMeta('sync_failed', [])") == []
        page.evaluate("deadline => { now = deadline + 1; return FocusDeckSync.sync(); }",
                      pending[0]["next_retry_at"])
    assert page.evaluate("pushes.length") == 7
    assert [e["event_id"] for e in page.evaluate("FocusDeckDB.getPendingSyncEvents()")] == ["a", "b"]


def test_duplicate_enqueue_preserves_record(page):
    page.evaluate("""async () => {
        await enqueue('a');
        await FocusDeckDB.recordSyncFailures([{event_id:'a', transient:true}]);
    }""")
    original = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert page.evaluate("FocusDeckDB.enqueueSyncEvent('answer', {}, '2030', 'a')") == "a"
    assert page.evaluate("FocusDeckDB.getPendingSyncEvents()") == original
    assert page.evaluate("FocusDeckDB.getMeta('sync_seq')") == 1


def test_missing_failure_ids_and_status_label(page):
    button = page.locator("#syncStatusBtn")
    original = button.get_attribute("aria-label")
    page.evaluate("""async () => {
        await enqueue('a');
        await FocusDeckDB.recordSyncFailures([{event_id:'a'}, {event_id:null}, {}]);
        await FocusDeckSync.updateStatusUI();
    }""")
    assert button.get_attribute("aria-label") == "1 thao tác chưa đồng bộ được"
    for pending in [True, False]:
        page.evaluate("""async pending => {
            await FocusDeckDB.setMeta('sync_failed', []);
            if (pending) await enqueue('b');
            else await FocusDeckDB.removeSyncEvents(['b']);
            await FocusDeckSync.updateStatusUI();
        }""", pending)
        assert button.get_attribute("aria-label") == original
        page.evaluate("""async () => {
            await FocusDeckDB.setMeta('sync_failed', [{}]);
            await FocusDeckSync.updateStatusUI();
        }""")
