"""A lecture script written into the speaker notes of the deck it was made from.

The presenter view of PowerPoint then shows each slide's lines under it, so the lecturer can read
them while recording. The deck itself is not touched: only the notes of the slides change, and the
notes a slide already had are kept above the script.
"""

from __future__ import annotations

import io
from typing import Any, Dict, List, Optional

from services.lecture_script import SCENE_INTRO, SCENE_OUTRO

# Everything from this line on is the script; an export of an already exported deck replaces it.
SCRIPT_MARK = {"vi": "— Lời thoại —", "en": "— Script —"}
_ALT_MARK = {"vi": "Phụ đề (English):", "en": "Subtitles (Tiếng Việt):"}
_INTRO = {"vi": "[Lời mở đầu]", "en": "[Opening]"}
_OUTRO = {"vi": "[Lời kết]", "en": "[Closing]"}


class DeckMismatch(ValueError):
    """The rows point at slides the uploaded deck does not have."""


def notes_by_slide(rows: List[Dict[str, Any]], slide_count: int, language: str = "vi",
                   with_subtitles: bool = False) -> Dict[int, List[str]]:
    """{slide number: paragraphs to write} in the order the video is cut.

    The opening goes with the slide it is spoken over (the cover, else the first slide) and the
    closing with the last slide; a row the user added without a slide joins the slide before it.
    """
    language = "en" if language == "en" else "vi"
    out: Dict[int, List[str]] = {}
    current = 1
    for row in rows:
        scene = str(row.get("scene") or "").strip()
        script = str(row.get("script") or "").strip()
        alt = str(row.get("alt") or row.get("en") or "").strip()
        if not script and not (with_subtitles and alt):
            continue
        slide = row.get("slide")
        if scene == SCENE_OUTRO:
            number, label = slide_count, _OUTRO[language]
        elif scene == SCENE_INTRO:
            number, label = int(slide) if slide else 1, _INTRO[language]
        elif slide:
            number, label = int(slide), ""
            current = number
        else:
            number, label = current, f"[{scene}]" if scene else ""
        if not 1 <= number <= slide_count:
            raise DeckMismatch(
                f"File PPTX này có {slide_count} slide nhưng kịch bản có lời thoại cho slide {number}. "
                "Hãy chọn đúng file slide đã dùng để tạo kịch bản."
            )
        part: List[str] = [label] if label else []
        if script:
            part.extend(paragraph for paragraph in script.split("\n") if paragraph.strip())
        if with_subtitles and alt:
            part.append(_ALT_MARK[language])
            part.extend(paragraph for paragraph in alt.split("\n") if paragraph.strip())
        out.setdefault(number, []).extend(part)
    return out


def _drop_previous_script(text_frame) -> None:
    """Remove a script an earlier export left in these notes (from its mark to the end)."""
    paragraphs = list(text_frame.paragraphs)
    marks = set(SCRIPT_MARK.values())
    start: Optional[int] = next((i for i, p in enumerate(paragraphs) if p.text.strip() in marks), None)
    if start is None:
        return
    for paragraph in paragraphs[start:]:
        if paragraph is paragraphs[0]:
            for run in list(paragraph.runs):
                run._r.getparent().remove(run._r)
        else:
            paragraph._p.getparent().remove(paragraph._p)
    # A blank line left right above the old mark goes too.
    remaining = list(text_frame.paragraphs)
    while len(remaining) > 1 and not remaining[-1].text.strip():
        remaining[-1]._p.getparent().remove(remaining[-1]._p)
        remaining = list(text_frame.paragraphs)


def _ensure_notes_body(notes_slide) -> None:
    """A notes body to write into: a notes slide cloned from an empty notes master has none."""
    if notes_slide.notes_placeholder is not None:
        return
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    tree = notes_slide.shapes._spTree
    next_id = max([int(element.get("id")) for element in tree.iter() if element.tag.endswith("}cNvPr") and str(element.get("id", "")).isdigit()] or [1]) + 1
    tree.append(parse_xml(
        f'<p:sp {nsdecls("p", "a")}><p:nvSpPr><p:cNvPr id="{next_id}" name="Notes Placeholder {next_id}"/>'
        '<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        '<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p/></p:txBody></p:sp>'
    ))


def _place_notes_shapes(deck, notes_slide) -> None:
    """Give the slide picture and the notes body a place when the deck's notes master has none.

    Decks exported from Canva or Google Slides often carry an empty notes master, and a notes
    placeholder with nothing to inherit has no position: the notes page then prints blank.
    """
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.util import Emu

    master_types = {shape.placeholder_format.type for shape in deck.notes_master.placeholders}
    size = deck.part._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}notesSz")
    width = int(size.get("cx")) if size is not None else 6858000
    height = int(size.get("cy")) if size is not None else 9144000
    margin = width // 12
    picture_height = int((width - 2 * margin) * 9 / 16)
    for shape in notes_slide.placeholders:
        kind = shape.placeholder_format.type
        if kind in master_types or shape.width:
            continue
        if kind == PP_PLACEHOLDER.SLIDE_IMAGE:
            shape.left, shape.top, shape.width, shape.height = Emu(margin), Emu(margin), Emu(width - 2 * margin), Emu(picture_height)
        elif kind == PP_PLACEHOLDER.BODY:
            top = 2 * margin + picture_height
            shape.left, shape.top, shape.width, shape.height = Emu(margin), Emu(top), Emu(width - 2 * margin), Emu(max(margin, height - top - margin))


def write_script_into_deck(data: bytes, rows: List[Dict[str, Any]], *, language: str = "vi",
                           with_subtitles: bool = False) -> bytes:
    """The deck in `data` with the script in its speaker notes."""
    from pptx import Presentation
    from pptx.util import Pt

    deck = Presentation(io.BytesIO(data))
    slides = list(deck.slides)
    language = "en" if language == "en" else "vi"
    plan = notes_by_slide(rows, len(slides), language, with_subtitles)
    for number, paragraphs in plan.items():
        notes_slide = slides[number - 1].notes_slide
        _ensure_notes_body(notes_slide)
        _place_notes_shapes(deck, notes_slide)
        frame = notes_slide.notes_text_frame
        _drop_previous_script(frame)
        kept = frame.text.strip()
        lines = ([""] if kept else []) + [SCRIPT_MARK[language]] + paragraphs
        first = 0
        written = []
        if not kept:
            # An empty notes body already has one paragraph: the mark goes there.
            frame.paragraphs[0].text = lines[0]
            written.append(frame.paragraphs[0])
            first = 1
        for line in lines[first:]:
            paragraph = frame.add_paragraph()
            paragraph.text = line
            written.append(paragraph)
        # The size notes are printed at; an empty notes master would leave PowerPoint's 18pt default.
        for paragraph in written:
            for run in paragraph.runs:
                run.font.size = Pt(12)
    buffer = io.BytesIO()
    deck.save(buffer)
    return buffer.getvalue()
