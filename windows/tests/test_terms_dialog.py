"""Terms page: the learned speakers (remove a wrong one) and clearing the analyser's auto translations."""
from app.gui.terms_dialog import TermsDialog


def test_speakers_removed_and_auto_cleared(qtbot):
    d = TermsDialog([("Arcanist", "Thuật sĩ", True)], "Reverse", speakers=["Okay", "Sonetto"], auto_count=3)
    qtbot.addWidget(d)
    d.speaker_list.item(0).setSelected(True)
    d.remove_speaker()
    assert d.removed_speakers() == ["Okay"] and d.speaker_list.count() == 1
    assert "(3)" in d.clear_auto_button.text() and not d.clear_auto()
    d.clear_auto_button.click()
    assert d.clear_auto() and not d.clear_auto_button.isEnabled()


def test_without_analyser_data_the_page_is_as_before(qtbot):
    d = TermsDialog([], "Reverse")
    qtbot.addWidget(d)
    assert not hasattr(d, "speaker_list") and d.removed_speakers() == [] and not d.clear_auto()
