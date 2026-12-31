import pytest
import test_m_sm2_c1b as c1b
from playwright.sync_api import expect

https_server = c1b.https_server
offline_page = c1b.offline_page


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 800)])
@pytest.mark.parametrize("motion", ["no-preference", "reduce"])
def test_quiz_actions(offline_page, width, height, motion):
    page = offline_page
    page.set_viewport_size({"width": width, "height": height})
    page.emulate_media(reduced_motion=motion)
    c1b.show_quiz(page, 81, 31, True)
    card = page.locator("#studyModal .modal-card")

    for name in ("Không biết", "Chắc chắn", "Đoán"):
        if name == "Chắc chắn":  # The two buttons sit on the answer that was picked.
            card.locator(".quiz-opt").first.click()
        button = card.get_by_role("button", name=name, exact=True)
        expect(button).to_be_visible()
        expect(button).to_be_in_viewport()
        # The size at rest: while the card scales in, or springs back after a tap, the box is a little smaller.
        card.evaluate("""el => Promise.allSettled(el.getAnimations({ subtree: true })
            .filter((a) => a.effect.getComputedTiming().endTime !== Infinity).map((a) => a.finished))""")
        assert button.bounding_box()["height"] >= 44
        assert card.evaluate("el => el.scrollWidth <= el.clientWidth")
        assert button.evaluate("""el => {
            const style = getComputedStyle(el);
            return style.animationName === "none" &&
                style.transitionProperty.split(", ").every(p => ["transform", "opacity", "none"].includes(p));
        }""")
        if motion == "reduce":
            button.hover()
            assert button.evaluate("""el =>
                getComputedStyle(el).transitionDuration.split(", ").every(t => parseFloat(t) <= 0.00001)
                && el.getAnimations().every(a => a.effect.getTiming().duration <= 0.01)
            """)
        if name == "Đoán":
            card.get_by_role("button", name="Chắc chắn", exact=True).click()
            expect(card.locator("#quizFeedback .feedback-box")).to_be_visible()
            expect(card.get_by_role("button", name="Không biết", exact=True)).to_be_hidden()

    if motion == "no-preference":
        page.screenshot(path=f".shots/m-sm2-c2-{width}.png", animations="disabled")
