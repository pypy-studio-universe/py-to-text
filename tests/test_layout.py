"""Rows, paragraphs, hyphens and vertical writing."""
from py_to_text.layout import Line, compose, is_vertical, merge_rows


def block(*texts, x=10, y=10, h=20, gap=8, w=400):
    return [Line(t, x, y + i * (h + gap), w, h) for i, t in enumerate(texts)]


def test_line_breaks_are_kept():
    assert compose(block("one", "two", "three"), True) == "one\ntwo\nthree"


def test_lines_join_into_a_paragraph():
    assert compose(block("The quick brown", "fox jumps over", "the dog."), False) == \
        "The quick brown fox jumps over the dog."


def test_hyphenated_words_are_repaired():
    assert compose(block("This is an exam-", "ple of it"), False) == "This is an example of it"


def test_real_hyphens_and_dashes_survive():
    assert compose(block("Anglo-", "Saxon"), False) == "Anglo- Saxon"
    assert compose(block("wait -", "what"), False) == "wait - what"


def test_extra_space_starts_a_paragraph():
    lines = block("first a", "first b") + block("second a", "second b", y=110)
    assert compose(lines, False) == "first a first b\nsecond a second b"


def test_double_spaced_text_is_one_paragraph():
    assert compose(block("a line of", "double spaced", "text here", gap=18), False) == \
        "a line of double spaced text here"


def test_bullets_and_numbers_stay_on_their_own_line():
    assert compose(block("• milk", "• eggs and", "butter", "1. first"), False) == \
        "• milk\n• eggs and butter\n1. first"


def test_short_last_line_ends_the_paragraph():
    lines = block("A long line of text", "the end.", "Another paragraph")
    lines[1].w = 80
    assert compose(lines, False) == "A long line of text the end.\nAnother paragraph"


def test_heading_is_separate():
    lines = [Line("Title", 10, 10, 200, 40), *block("body one", "body two", y=58)]
    assert compose(lines, False) == "Title\nbody one body two"


def test_columns_are_not_mixed():
    lines = block("left one", "left two", w=180) + block("right one", "right two", x=300, w=180)
    assert compose(lines, False) == "left one left two\nright one right two"


def test_pieces_of_one_row_are_joined():
    row = [Line("Total", 10, 10, 60, 20), Line("$42", 90, 11, 40, 20)]
    assert [ln.text for ln in merge_rows(row)] == ["Total $42"]
    far = [Line("Name", 10, 10, 60, 20), Line("Price", 400, 10, 60, 20)]
    assert len(merge_rows(far)) == 2


def test_chinese_and_japanese_join_without_spaces():
    assert compose(block("今日は天気が", "いいですね"), False) == "今日は天気がいいですね"
    assert compose(block("한국어 문장", "입니다"), False) == "한국어 문장 입니다"


def test_vertical_columns_read_right_to_left():
    lines = [Line("二列目", 100, 10, 30, 200), Line("一列目", 160, 10, 30, 200)]
    assert is_vertical(lines)
    assert compose(lines, True) == "一列目\n二列目"
    assert compose(lines, False) == "一列目二列目"
    assert not is_vertical([Line("Side", 10, 10, 20, 200)])


def test_nothing():
    assert compose([], True) == compose([], False) == ""
