"""Terms page: the game's own glossary rows."""
from app.gui.terms_dialog import TermsDialog


def test_terms_page_lists_and_cleans_rows(qtbot):
    d = TermsDialog([("Arcanist", "Thuật sĩ", True)], "Reverse")
    qtbot.addWidget(d)
    d.add_row()
    assert d.rows() == [("Arcanist", "Thuật sĩ", True)]  # the empty new row is not saved
