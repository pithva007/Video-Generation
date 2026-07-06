"""Unit tests for the Phase C word-level ASS caption builder (pure functions)."""
import re

import pytest

from backend.app.providers.speech import WordTimestamp
from backend.app.services.caption_builder import (
    _ass_time,
    build_ass_captions,
    layout_for_resolution,
    paginate_words,
)


def _w(word: str, start: float, end: float) -> WordTimestamp:
    return WordTimestamp(word=word, start_time=start, end_time=end)


def _words(*specs):
    return [_w(*s) for s in specs]


# --------------------------------------------------------------------------
# pagination
# --------------------------------------------------------------------------

def test_paginate_caps_pages_at_three_words():
    words = _words(("one", 0, .2), ("two", .2, .4), ("three", .4, .6), ("four", .6, .8))
    pages = paginate_words(words)
    assert [len(p) for p in pages] == [3, 1]


def test_paginate_breaks_on_punctuation():
    words = _words(("Bees", 0, .3), ("dance.", .3, .6), ("They", .6, .9), ("talk", .9, 1.2))
    pages = paginate_words(words)
    assert [[w.word for w in p] for p in pages] == [["Bees", "dance."], ["They", "talk"]]


def test_paginate_breaks_on_silence_gap():
    words = _words(("wait", 0, .3), ("for", .31, .5), ("it", 1.2, 1.4))  # 0.7s gap
    pages = paginate_words(words)
    assert [[w.word for w in p] for p in pages] == [["wait", "for"], ["it"]]


def test_paginate_drops_empty_words_and_handles_no_input():
    assert paginate_words([]) == []
    words = _words(("", 0, .1), ("  ", .1, .2), ("hi", .2, .3))
    assert [[w.word for w in p] for p in pages] if (pages := paginate_words(words)) else None
    assert [[w.word for w in p] for p in pages] == [["hi"]]


# --------------------------------------------------------------------------
# time + layout math
# --------------------------------------------------------------------------

def test_ass_time_formats_centiseconds():
    assert _ass_time(0.0) == "0:00:00.00"
    assert _ass_time(1.234) == "0:00:01.23"
    assert _ass_time(61.5) == "0:01:01.50"
    assert _ass_time(3600.0) == "1:00:00.00"
    assert _ass_time(-5.0) == "0:00:00.00"  # clamped


@pytest.mark.parametrize("width,height", [(1080, 1920), (1920, 1080), (1080, 1080)])
def test_layout_keeps_captions_in_safe_area(width, height):
    layout = layout_for_resolution(width, height)
    assert layout.play_res_x == width and layout.play_res_y == height
    # anchored ~28% above the bottom edge → block sits around 72% down
    assert layout.margin_v == round(height * 0.28)
    # a caption line (font + margins) must never exceed the frame
    assert layout.font_size < height * 0.15
    assert 2 * layout.margin_side < width * 0.25


# --------------------------------------------------------------------------
# pop style
# --------------------------------------------------------------------------

def test_pop_style_emits_one_event_per_word_with_active_emphasis():
    words = _words(("BEES", 0.0, 0.4), ("DANCE", 0.4, 0.9))
    doc = build_ass_captions(words, 1080, 1920, style="pop", active_color="&H0000D7FF&")

    events = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert len(events) == 2
    # first event: BEES active (colored + pulsed), DANCE plain
    assert re.search(r"\{\\1c&H0000D7FF&\\t\(0,120,\\fscx112\\fscy112\)\}BEES\{\\r\} DANCE", events[0])
    # second event: DANCE active, BEES plain
    assert re.search(r"BEES \{\\1c&H0000D7FF&\\t\(0,120,\\fscx112\\fscy112\)\}DANCE\{\\r\}", events[1])
    # page stays visible continuously: event 1 ends exactly when word 2 starts
    assert "Dialogue: 0,0:00:00.00,0:00:00.40" in events[0]
    assert "Dialogue: 0,0:00:00.40,0:00:00.90" in events[1]


def test_pop_style_uppercases_and_sanitizes():
    words = _words(("bees{\\pos}", 0, .5),)
    doc = build_ass_captions(words, 1080, 1920, style="pop", uppercase=True)
    assert "BEES" in doc
    assert "pos" not in doc.replace("PlayRes", "")  # control tags stripped from the word


def test_pop_style_header_matches_output_resolution():
    doc = build_ass_captions(_words(("hi", 0, .5)), 1920, 1080, style="pop")
    assert "PlayResX: 1920" in doc
    assert "PlayResY: 1080" in doc
    assert "[Events]" in doc


def test_pop_long_page_breaks_into_two_lines_max():
    words = _words(("EXTRAORDINARY", 0, .4), ("HONEYBEE", .4, .8), ("ARCHITECTURE", .8, 1.2))
    doc = build_ass_captions(words, 1080, 1920, style="pop")
    events = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    # a 34-char page must carry exactly one \N (2 lines), never more
    for ev in events:
        assert ev.count(r"\N") == 1


# --------------------------------------------------------------------------
# karaoke style
# --------------------------------------------------------------------------

def test_karaoke_style_k_durations_are_word_lengths_in_centiseconds():
    words = _words(("BEES", 0.0, 0.42), ("MAKE", 0.42, 0.9), ("HONEY", 0.9, 1.65))
    doc = build_ass_captions(words, 1080, 1920, style="karaoke")
    events = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert len(events) == 1  # one event per page
    assert r"{\k42}BEES" in events[0]
    assert r"{\k48}MAKE" in events[0]
    assert r"{\k75}HONEY" in events[0]
    # page spans first word start → last word end
    assert events[0].startswith("Dialogue: 0,0:00:00.00,0:00:01.65,")


def test_karaoke_zero_length_word_gets_minimum_sweep():
    doc = build_ass_captions(_words(("uh", 1.0, 1.0)), 1080, 1920, style="karaoke")
    assert r"{\k1}UH" in doc


def test_unknown_style_raises():
    with pytest.raises(ValueError, match="Unsupported caption style"):
        build_ass_captions([], 1080, 1920, style="rainbow")


def test_empty_words_yield_valid_document_without_events():
    doc = build_ass_captions([], 1080, 1920, style="pop")
    assert "[Events]" in doc
    assert "Dialogue:" not in doc
