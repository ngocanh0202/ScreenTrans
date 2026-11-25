"""The analysis page (estimate, run on click, review with checkboxes, apply)."""
import threading

from app.analysis.analyser import LineStat, Proposal
from app.gui.analysis_page import AnalysisPage

LINES = [LineStat(f"Line {i}.", None, 1, i) for i in range(120)]
PROPOSAL = Proposal(notes="Ghi chú mới.", speakers=["Sonetto"],
                    terms=[{"source": "Arcanist", "type": "map", "target": "Thuật sĩ"},
                           {"source": "Druvis III", "type": "keep", "target": None}],
                    retranslations=[("Line 1.", "Cũ 1", "Mới 1"), ("Line 2.", "Cũ 2", "Mới 2")], analysed_until=119)


def _page(qtbot, engines=(("gemini", "Gemini"),), lines=LINES, remaining=100_000, est=5000, runner=None,
          pending=None, can_images=lambda e: False):
    calls = []

    def default_runner(engine, include_existing, send_images, progress, stop):
        calls.append((engine, include_existing, send_images))
        progress("Đang phân tích…")
        return PROPOSAL

    page = AnalysisPage("Reverse: 1999", list(engines), engines[0][0] if engines else "", lines,
                        retranslate_for=lambda include: lines[:10], estimate=lambda engine, include: est,
                        remaining=remaining, runner=runner or default_runner, pending=pending, can_images=can_images)
    qtbot.addWidget(page)
    return page, calls


def test_estimate_and_button_locked_over_limit(qtbot):
    page, _ = _page(qtbot)
    assert "120 câu mới" in page.estimate_label.text() and "5.000 ký tự" in page.estimate_label.text()
    assert page.run_button.isEnabled()
    page, _ = _page(qtbot, remaining=1000)
    assert not page.run_button.isEnabled() and "hạn mức" in page.estimate_label.text()


def test_no_engine_message(qtbot):
    page, _ = _page(qtbot, engines=())
    assert not page.run_button.isEnabled() and "Cài đặt → Dịch bằng" in page.status.text()


def test_few_lines_note_but_still_runs(qtbot):
    page, _ = _page(qtbot, lines=LINES[:20])
    assert "nên chơi thêm" in page.status.text() and page.run_button.isEnabled()


def test_runs_on_click_only(qtbot):
    page, calls = _page(qtbot)
    assert calls == []
    page.include_existing.setChecked(True)
    page.run_button.click()
    qtbot.waitUntil(lambda: page.proposal() is not None, timeout=3000)
    assert calls == [("gemini", True, False)]


def test_review_lists_checkboxes_and_choice(qtbot):
    page, _ = _page(qtbot)
    page.run_button.click()
    qtbot.waitUntil(lambda: page.terms_list.count() == 2, timeout=3000)
    assert page.notes_edit.toPlainText() == "Ghi chú mới."
    page.terms_list.item(1).setCheckState(page.terms_list.item(1).checkState().Unchecked)
    page.retranslations_list.item(0).setCheckState(page.retranslations_list.item(0).checkState().Unchecked)
    page.notes_edit.setPlainText("Ghi chú đã sửa.")
    with qtbot.waitSignal(page.apply_requested) as sig:
        page.apply_button.click()
    choice = sig.args[0]
    assert [t["source"] for t in choice.terms] == ["Arcanist"]
    assert choice.retranslations == [("Line 2.", "Mới 2")] and choice.notes == "Ghi chú đã sửa."


def test_pending_proposal_shown_without_running(qtbot):
    page, calls = _page(qtbot, pending=PROPOSAL)
    assert calls == [] and page.terms_list.count() == 2 and page.apply_button.isEnabled()


def test_stop_and_error_keep_partial(qtbot):
    started = threading.Event()

    def runner(engine, include_existing, send_images, progress, stop):
        started.set()
        stop.wait(3)
        return Proposal(retranslations=[("Line 1.", "Cũ", "Mới")], error="Dừng giữa chừng.")

    page, _ = _page(qtbot, runner=runner)
    page.run_button.click()
    qtbot.waitUntil(started.is_set, timeout=3000)
    page.stop_button.click()
    qtbot.waitUntil(lambda: page.proposal() is not None, timeout=3000)
    assert page.retranslations_list.count() == 1 and "Dừng giữa chừng." in page.status.text()


def test_images_checkbox_follows_the_engine(qtbot):
    page, calls = _page(qtbot, engines=(("kaggle", "Custom server"), ("gemini", "Gemini")),
                        can_images=lambda e: e == "gemini")
    assert not page.send_images.isEnabled()
    page.engine.setCurrentIndex(1)
    assert page.send_images.isEnabled()
    page.send_images.setChecked(True)
    page.run_button.click()
    qtbot.waitUntil(lambda: page.proposal() is not None, timeout=3000)
    assert calls == [("gemini", False, True)]
