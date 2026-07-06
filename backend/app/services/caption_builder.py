"""Word-level animated caption builder (Phase C).

Turns the pipeline's word timestamps into an ASS (Advanced SubStation Alpha)
subtitle document that libass burns into the final render. Two styles:

- ``pop``     : words grouped into 1-3 word "pages"; every word gets its own
                Dialogue event re-rendering the page with the ACTIVE word
                color-swapped and scale-pulsed — the TikTok-style pop.
- ``karaoke`` : one Dialogue per page with ``\\k`` centisecond sweeps filling
                each word as it is spoken.

Pure functions only — no I/O, no settings reads. Callers pass everything in,
which keeps this unit-testable and reusable across render paths.
"""
import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from backend.app.providers.speech import WordTimestamp

# Pagination tuning (spec'd in the Phase C design):
MAX_WORDS_PER_PAGE = 3
PAGE_GAP_SECONDS = 0.35  # a silence gap longer than this starts a new page
_BREAK_PUNCTUATION = ".!?,;:"

# Emphasis: active word gets a color swap plus a quick 12% scale pulse.
_POP_PULSE_TAG = r"\t(0,120,\fscx112\fscy112)"


@dataclass(frozen=True)
class CaptionLayout:
    """Resolution-dependent numbers for one output frame size."""
    play_res_x: int
    play_res_y: int
    font_size: int
    margin_v: int      # distance from the BOTTOM edge (Alignment=2)
    margin_side: int
    outline: int = 3
    shadow: int = 1


def layout_for_resolution(width: int, height: int) -> CaptionLayout:
    """Computes safe caption geometry for any of the three aspect ratios.

    The caption block anchors bottom-center with its baseline around 72% of
    frame height for 9:16 (the platform-safe zone above TikTok/Reels UI
    chrome), and proportionally for 16:9 / 1:1.
    """
    # Anchor the block ~28% up from the bottom edge (== top of text at ~72%
    # of frame height), never letting side margins pinch the line width.
    margin_v = round(height * 0.28)
    font_size = round(min(width, height) * 0.089)
    margin_side = round(width * 0.055)
    return CaptionLayout(
        play_res_x=width,
        play_res_y=height,
        font_size=font_size,
        margin_v=margin_v,
        margin_side=margin_side,
    )


def paginate_words(
    words: Sequence[WordTimestamp],
    max_words: int = MAX_WORDS_PER_PAGE,
    gap_seconds: float = PAGE_GAP_SECONDS,
) -> List[List[WordTimestamp]]:
    """Groups words into caption pages of 1..max_words.

    A page breaks when: the previous word ends with sentence/phrase
    punctuation, the inter-word silence exceeds ``gap_seconds``, or the page
    is full. Words with empty text are dropped.
    """
    pages: List[List[WordTimestamp]] = []
    current: List[WordTimestamp] = []
    for w in words:
        text = (w.word or "").strip()
        if not text:
            continue
        if current:
            gap = w.start_time - current[-1].end_time
            prev_breaks = current[-1].word.strip()[-1] in _BREAK_PUNCTUATION
            if prev_breaks or gap > gap_seconds or len(current) >= max_words:
                pages.append(current)
                current = []
        current.append(w)
    if current:
        pages.append(current)
    return pages


def _ass_time(seconds: float) -> str:
    """ASS timestamp: H:MM:SS.cc (centiseconds)."""
    seconds = max(0.0, seconds)
    cs = int(round(seconds * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _sanitize(word: str, uppercase: bool) -> str:
    """Strips ASS control characters a word could smuggle into the filter."""
    clean = re.sub(r"[{}\\]", "", word).strip()
    return clean.upper() if uppercase else clean


def _page_lines(texts: Sequence[str], max_line_chars: int = 14) -> Tuple[Optional[int], ...]:
    """Decides where (if anywhere) to insert the single allowed line break.

    Returns per-word line indices (0 or 1). Pages are at most 3 short words,
    so two lines is always enough; break only when the one-line form would
    run long.
    """
    total = sum(len(t) for t in texts) + len(texts) - 1
    if len(texts) < 2 or total <= max_line_chars:
        return tuple(0 for _ in texts)
    # break before the word that first pushes past the midpoint
    midpoint = total / 2
    running = 0
    break_at = len(texts) - 1
    for i, t in enumerate(texts[:-1]):
        running += len(t) + 1
        if running >= midpoint:
            break_at = i + 1
            break
    return tuple(0 if i < break_at else 1 for i in range(len(texts)))


def _pop_events(
    pages: List[List[WordTimestamp]],
    uppercase: bool,
    active_color: str,
    style_name: str,
) -> List[str]:
    """One Dialogue per (page, active word): the page text re-rendered with
    the currently spoken word emphasized, shown until the next word starts so
    the page never flickers between words."""
    events: List[str] = []
    for page in pages:
        texts = [_sanitize(w.word, uppercase) for w in page]
        lines = _page_lines(texts)
        page_end = page[-1].end_time
        for idx, word in enumerate(page):
            start = page[idx].start_time
            end = page[idx + 1].start_time if idx + 1 < len(page) else page_end
            if end <= start:
                end = start + 0.04  # zero-length events are dropped by libass
            parts: List[str] = []
            for j, text in enumerate(texts):
                if j > 0:
                    parts.append(r"\N" if lines[j] != lines[j - 1] else " ")
                if j == idx:
                    parts.append(rf"{{\1c{active_color}{_POP_PULSE_TAG}}}{text}{{\r}}")
                else:
                    parts.append(text)
            events.append(
                f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},{style_name},,0,0,0,,{''.join(parts)}"
            )
    return events


def _karaoke_events(
    pages: List[List[WordTimestamp]],
    uppercase: bool,
    style_name: str,
) -> List[str]:
    r"""One Dialogue per page; each word carries a ``\k`` sweep whose duration
    is the word's spoken length in centiseconds."""
    events: List[str] = []
    for page in pages:
        start = page[0].start_time
        end = page[-1].end_time
        parts: List[str] = []
        for w in page:
            k_cs = max(1, round((w.end_time - w.start_time) * 100))
            parts.append(rf"{{\k{k_cs}}}{_sanitize(w.word, uppercase)}")
        events.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},{style_name},,0,0,0,,{' '.join(parts)}"
        )
    return events


def build_ass_captions(
    words: Sequence[WordTimestamp],
    width: int,
    height: int,
    style: str = "pop",
    font_name: str = "Anton",
    uppercase: bool = True,
    active_color: str = "&H0000D7FF&",
) -> str:
    """Builds the complete .ass document for the given word timeline.

    Args:
        words: Global word timestamps across the whole video.
        width: OUTPUT video width — PlayResX matches so coordinates are 1:1.
        height: OUTPUT video height.
        style: "pop" (per-word emphasis) or "karaoke" (``\\k`` sweeps).
        font_name: Family name of the bundled display font.
        uppercase: Render words in ALL CAPS.
        active_color: ASS ``&HAABBGGRR&`` override for the active word (pop)
            and the karaoke fill (SecondaryColour swap).

    Returns:
        The full ASS document text (empty-events document for no words).

    Raises:
        ValueError: If style is not "pop" or "karaoke".
    """
    if style not in ("pop", "karaoke"):
        raise ValueError(f"Unsupported caption style: {style}")

    layout = layout_for_resolution(width, height)
    style_name = "Captions"

    # Karaoke uses SecondaryColour as the pre-sweep color (white) and
    # PrimaryColour as the filled color, so the sweep paints the active hue.
    primary = active_color if style == "karaoke" else "&H00FFFFFF&"
    secondary = "&H00FFFFFF&"

    header = "\n".join([
        "[Script Info]",
        "; Generated by caption_builder (Phase C engagement upgrade)",
        "ScriptType: v4.00+",
        f"PlayResX: {layout.play_res_x}",
        f"PlayResY: {layout.play_res_y}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: {style_name},{font_name},{layout.font_size},{primary},{secondary},"
        f"&H00000000&,&H80000000&,-1,0,0,0,100,100,0,0,1,{layout.outline},{layout.shadow},"
        f"2,{layout.margin_side},{layout.margin_side},{layout.margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ])

    pages = paginate_words(words)
    if style == "pop":
        events = _pop_events(pages, uppercase, active_color, style_name)
    else:
        events = _karaoke_events(pages, uppercase, style_name)

    return header + "\n" + "\n".join(events) + "\n"
