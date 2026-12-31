"""C18 queue state and server schedules in real IndexedDB."""

import pytest
import test_f9_sync_engine as f9

from tests.e2e.isolated_server import ONLY_MY_SYNCS

# Reuse the F9 fixtures (module attributes, so pytest still discovers them here).
browser_page = f9.browser_page
logged_in_token = f9.logged_in_token

QUESTION = {"id": 42, "prompt": "Keep me", "repetitions": 0, "interval_days": 0,
            "ease_factor": 2.5, "next_review_date": None}
FIRST = {"repetitions": 1, "interval_days": 1, "ease_factor": 2.6, "next_review_date": "2027-01-02"}
SECOND = {"repetitions": 2, "interval_days": 6, "ease_factor": 2.7, "next_review_date": "2027-01-08"}


@pytest.fixture
def page(browser_page):
    browser_page.evaluate(ONLY_MY_SYNCS)  # a run of the app that read the queue before the test would take the test's place
    browser_page.evaluate("""async () => {
        await FocusDeckDB.clear("sync_queue");
        await FocusDeckDB.delete("meta", "sync_failed");
    }""")
    browser_page.route("**/api/sync/pull*", lambda route: route.fulfill(json={"changes": {}}))
    browser_page.evaluate("q => FocusDeckDB.saveQuestions([q])", QUESTION)
    yield browser_page
    browser_page.unroute("**/api/sync/push")
    browser_page.unroute("**/api/sync/pull*")
    browser_page.evaluate("clearTimeout(FocusDeckSync.retryTimer)")


def enqueue(page, question_id=42):
    return page.evaluate("id => FocusDeckDB.enqueueSyncEvent('answer', {question_id:id})", question_id)


def pending(page):
    return page.evaluate("async () => [...await FocusDeckDB.getPendingAnswerQuestionIds()].sort()")


def push(page, response, during_push=None):
    def reply(route):
        if during_push:
            during_push(page)
        route.fulfill(json=response)

    page.route("**/api/sync/push", reply)
    page.evaluate("FocusDeckSync.sync(false, {skipRefresh:true})")


def cached(page):
    return page.evaluate("FocusDeckDB.get('questions', 42)")


def test_pending_from_queue(page):
    a, b = enqueue(page), enqueue(page)
    enqueue(page, 43)
    page.evaluate("FocusDeckDB.enqueueSyncEvent('mood', {question_id:44})")
    assert pending(page) == [42, 43]
    page.evaluate("id => FocusDeckDB.removeSyncEvents([id])", a)
    assert pending(page) == [42, 43]
    page.evaluate("id => FocusDeckDB.removeSyncEvents([id])", b)
    assert pending(page) == [43]


@pytest.mark.parametrize("status", ["accepted", "duplicate"])
def test_server_result(page, status):
    event = enqueue(page)
    push(page, {status: [event], "results": {event: dict(FIRST, quality=5, result="correct")}})
    assert cached(page) == {**QUESTION, **FIRST}
    assert pending(page) == []


def test_last_result_in_queue_order(page):
    a, b = enqueue(page), enqueue(page)
    push(page, {"accepted": [b], "duplicate": [a], "results": {b: SECOND, a: FIRST}})
    assert cached(page) == {**QUESTION, **SECOND}
    assert pending(page) == []


@pytest.mark.parametrize("when", ["in_flight", "backoff"])
def test_newer_answer_blocks_result(page, when):
    event = enqueue(page)
    if when == "backoff":
        enqueue(page)
        page.evaluate("""async () => {
            const [, later] = await FocusDeckDB.getPendingSyncEvents();
            await FocusDeckDB.put('sync_queue', {...later, next_retry_at: Date.now() + 60000});
        }""")
    push(page, {"accepted": [event], "results": {event: FIRST}},
         enqueue if when == "in_flight" else None)
    assert cached(page) == QUESTION
    queue = page.evaluate("FocusDeckDB.getPendingSyncEvents()")
    assert len(queue) == 1 and queue[0]["event_id"] != event
    assert pending(page) == [42]


@pytest.mark.parametrize("status", ["rejected", "duplicate"])
def test_no_result(page, status):
    event = enqueue(page)
    item = {"event_id": event, "code": "INVALID_PAYLOAD"} if status == "rejected" else event
    push(page, {status: [item]})
    assert cached(page) == QUESTION
    assert pending(page) == []
    failed = page.evaluate("FocusDeckDB.getMeta('sync_failed', [])")
    assert [row["event_id"] for row in failed] == ([event] if status == "rejected" else [])


def test_apply_missing_question(page):
    page.evaluate("r => FocusDeckDB.applyAnswerResult(99, r)", FIRST)
    assert page.evaluate("FocusDeckDB.get('questions', 99)") is None


def test_ask_confidence(page):
    assert page.evaluate("FocusDeckDB.getAskConfidence()") is True
    page.evaluate("FocusDeckDB.setAskConfidence(false)")
    # The server still says true, and its word wins when it arrives: here only what the device kept is looked at.
    page.route("**/api/bootstrap", lambda route: route.abort())
    page.reload()
    assert page.evaluate("FocusDeckDB.getAskConfidence()") is False
    assert page.evaluate("FocusDeckDB.getMeta('ask_confidence')") is False
    page.unroute("**/api/bootstrap")
