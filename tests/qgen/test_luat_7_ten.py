"""Luật: tên giữ đúng dạng: số ít viết đúng, không cắt đôi chữ viết tắt có dấu chấm."""
import pytest

from backend.qgen import en
from mau_bai import EN, cau_tu


@pytest.mark.parametrize("nhieu,it", [
    ("viruses", "virus"), ("hypotheses", "hypothesis"), ("analyses", "analysis"), ("lenses", "lens"), ("theses", "thesis"),
    ("parentheses", "parenthesis"), ("campuses", "campus"), ("diseases", "disease"), ("houses", "house"), ("causes", "cause"),
    ("uses", "use"), ("phases", "phase"), ("databases", "database"), ("bases", "base"), ("classes", "class"), ("galaxies", "galaxy"),
])
def test_the_singular_is_a_word(nhieu, it):
    assert en.so_it(nhieu) == it
    assert en.so_it(it) == it


def test_a_title_ending_in_of_the_keeps_its_plural():
    assert en.dang_goc("tragedy of the commons") == "tragedy of the commons"
    assert en.dang_goc("war of the roses") == "war of the roses"


def test_the_answer_of_a_gap_is_spelt_correctly():
    cau = cau_tu(EN, "Papyruses fill the shelves of the library. Conservators unroll papyruses with damp cotton. Fungi destroy papyruses in humid rooms. "
                     "A codex is a book made of folded leaves that are sewn along one side.")
    assert not [q for q in cau if "papyruse" in str(q).lower().replace("papyruses", "")]


def test_initials_with_dots_are_not_cut():
    cau = cau_tu(EN, "The U.S. Mint strikes silver coins in Philadelphia. The U.S. Mint sells medals to collectors. U.S. collectors buy medals each spring. "
                     "The U.S. Treasury stores gold bars at Fort Knox. The U.S. Treasury prints a yearly report about gold.\n\n"
                     "A medal is a metal disc that is struck to honour a person or an event.\n\nA hoard is a group of coins that was buried together and found much later.\n\n"
                     "A die is an engraved stamp that presses the design into a blank coin.")
    chu = [q["dap_an"] for q in cau] + [x for q in cau for x in q.get("lua_chon") or []]
    assert not [x for x in chu if x.startswith(("S. ", "U. "))]


def test_a_species_name_with_a_dot_stays_whole():
    cau = cau_tu(EN, "The bookworm A. punctatum bores tunnels through wooden covers. A. punctatum lays eggs in the cracks of old shelves. "
                     "Cold storage kills A. punctatum within two weeks.")
    assert not [q for q in cau if q["dap_an"].lower() == "punctatum"]
