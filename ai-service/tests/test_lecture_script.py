"""Kiểm tra viết kịch bản thuyết trình: lời nói không còn ký hiệu định dạng, cảnh mở đầu, thời lượng theo tốc độ nói, xuất Excel."""

import asyncio
import io
import json
import unittest

from services.lecture_script.writer import (
    _drop_template_pictures, describe_figures, is_smooth_picture, read_pptx, shrink_image,
    translate_scripts,
    SCENE_INTRO, SCENE_OUTRO, assemble_rows, estimated_minutes, has_cover, tidy_script, write_script,
)
from services.lecture_script.xlsx_export import build_workbook_of, sheet_name


def build_workbook(script):
    """One script as a one-sheet workbook."""
    return build_workbook_of([script])

LONG = "Mời các em quan sát nội dung này và ghi nhớ ý chính của phần học hôm nay nhé."


def _slides(count=4, cover=True):
    slides = [{"number": 1, "title": "Chương 2", "text": "Chương 2\nCác dạng tấn công" if cover else "từ " * 80, "notes": "", "has_figure": False}]
    for number in range(2, count + 1):
        slides.append({
            "number": number, "title": f"Mục {number}", "text": f"Nội dung tiếng Việt của mục {number} về mối đe dọa và lỗ hổng",
            "notes": "", "has_figure": number == 3,
        })
    return slides


class _Extractor:
    """Answers the slide batches and the intro/outro call; `skip` leaves those slides out."""

    gemini_available = True

    def __init__(self, skip=(), kind="lecture", school=True):
        self.skip = set(skip)
        self.kind = kind
        self.school = school
        self.calls = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        self.calls.append(kwargs.get("call_purpose"))
        if kwargs.get("call_purpose") == "lecture_script_frame":
            self.frame_prompt = messages[0]["content"]
            self.frame_payload = json.loads(messages[1]["content"])
        payload = json.loads(messages[1]["content"])
        if "source_sample" in payload:
            self.mode_payload = payload
            return json.dumps({"mode": self.kind, "confidence": 0.9, "reason": "test"})
        if "audience_sample" in payload:
            self.audience_asked = True
            return json.dumps({"school": self.school})
        if kwargs.get("call_purpose") == "lecture_script_slides":
            self.slides_prompt = messages[0]["content"]
        if kwargs.get("call_purpose") == "lecture_script_frame":
            return json.dumps({"title": "Mối đe dọa và Lỗ hổng", "intro": "Chào các em.\n\n" + LONG, "outro": LONG})
        return json.dumps({"items": [
            {"slide": slide["slide"], "script": f"**Slide {slide['slide']}** mới.\n- {LONG}"}
            for slide in payload["slides"] if slide["slide"] not in self.skip
        ]})


class LectureScriptTests(unittest.TestCase):
    def test_spoken_text_loses_markdown_bullets_and_stage_directions(self):
        self.assertEqual(tidy_script("**Chào** các em.\n- ý một\n\n\na[0]."), "Chào các em.\n\ný một\n\na[0].")

    def test_title_slide_becomes_the_opening_scene(self):
        slides = _slides()
        self.assertTrue(has_cover(slides))
        rows = assemble_rows(slides, {2: "a", 3: "b", 4: "c"}, {"intro": "i", "outro": "o"})
        self.assertEqual([row["scene"] for row in rows], [SCENE_INTRO, "Slide 2", "Slide 3", "Slide 4", SCENE_OUTRO])
        self.assertEqual([row["note"] for row in rows], ["", "", "", "", ""])  # left for the user

    def test_a_first_slide_with_real_content_keeps_its_own_scene(self):
        slides = _slides(cover=False)
        self.assertFalse(has_cover(slides))
        rows = assemble_rows(slides, {}, {})
        self.assertEqual([row["scene"] for row in rows][:2], [SCENE_INTRO, "Slide 1"])

    def test_duration_follows_the_speaking_pace(self):
        self.assertEqual(estimated_minutes([{"script": "từ " * 1120}]), 8)
        self.assertEqual(estimated_minutes([{"script": ""}]), 0)

    def test_script_is_written_for_every_slide(self):
        script = asyncio.run(write_script(_Extractor(), _slides(8), filename="bai.pptx"))
        self.assertEqual(script["title"], "Mối đe dọa và Lỗ hổng")
        self.assertEqual(script["language"], "vi")
        self.assertEqual(len(script["rows"]), 9)
        self.assertEqual(script["missing"], [])
        self.assertTrue(script["rows"][1]["script"].startswith("Slide 2 mới."))
        self.assertNotIn("**", script["rows"][1]["script"])

    def test_only_the_opening_lecture_introduces_the_lecturer_and_the_course(self):
        later = _Extractor()
        asyncio.run(write_script(later, _slides(4), mode="lecture"))
        self.assertIn("không giới thiệu tên giảng viên", later.frame_prompt)
        self.assertNotIn("cover_slide_text", later.frame_payload)
        first = _Extractor()
        asyncio.run(write_script(first, _slides(4), first_video=True, mode="lecture"))
        self.assertIn("giới thiệu giảng viên và học phần", first.frame_prompt)
        self.assertIn("cover_slide_text", first.frame_payload)

    def test_the_kind_of_deck_is_read_from_the_request_and_the_slides(self):
        extractor = _Extractor(kind="presentation")
        script = asyncio.run(write_script(extractor, _slides(4), prompt="báo cáo trước ban giám đốc"))
        self.assertEqual(script["mode"], "presentation")
        self.assertEqual(extractor.mode_payload["user_instruction"], "báo cáo trước ban giám đốc")
        self.assertIn("Nội dung tiếng Việt của mục 2", extractor.mode_payload["source_sample"])

    def test_a_presentation_is_not_voiced_as_a_class(self):
        extractor = _Extractor(kind="presentation")
        asyncio.run(write_script(extractor, _slides(4)))
        for prompt in (extractor.slides_prompt, extractor.frame_prompt):
            self.assertIn("người trình bày", prompt)
            self.assertNotIn("trước người học", prompt)
        self.assertIn("cảm ơn người nghe", extractor.frame_prompt)
        self.assertIn("cover_slide_text", extractor.frame_payload)

    def test_a_lecture_keeps_the_lecturers_voice(self):
        extractor = _Extractor(kind="lecture")
        script = asyncio.run(write_script(extractor, _slides(4)))
        self.assertEqual(script["mode"], "lecture")
        self.assertIn('xưng "thầy"', extractor.slides_prompt)

    def test_adults_in_training_are_not_addressed_as_pupils(self):
        extractor = _Extractor(kind="lecture", school=False)
        asyncio.run(write_script(extractor, _slides(4)))
        for prompt in (extractor.slides_prompt, extractor.frame_prompt):
            self.assertNotIn("thầy", prompt.lower())
            self.assertNotIn("các em", prompt.lower())

    def test_a_rewrite_keeps_addressing_the_pupils_of_the_earlier_script(self):
        extractor = _Extractor(kind="lecture", school=False)
        previous = [{"scene": "Slide 2", "slide": 2, "script": "Các em hãy xem lại phần trước."}]
        asyncio.run(write_script(extractor, _slides(3), prompt="ngắn hơn", previous_rows=previous, mode="lecture"))
        self.assertIn('xưng "thầy"', extractor.slides_prompt)
        self.assertFalse(hasattr(extractor, "audience_asked"))

    def test_a_kind_that_was_already_decided_is_not_asked_again(self):
        extractor = _Extractor(kind="lecture")
        script = asyncio.run(write_script(extractor, _slides(4), mode="presentation"))
        self.assertEqual(script["mode"], "presentation")
        self.assertFalse(hasattr(extractor, "mode_payload"))

    def test_when_the_kind_cannot_be_told_the_neutral_presenter_speaks(self):
        extractor = _Extractor(kind="unclear")
        self.assertEqual(asyncio.run(write_script(extractor, _slides(4)))["mode"], "presentation")

    def test_no_prompt_mentions_recording(self):
        for kind in ("lecture", "presentation"):
            for slides in (_slides(4), [{**slide, "title": f"Part {slide['number']}", "text": "Plain English words about the topic"} for slide in _slides(4)]):
                extractor = _Extractor(kind=kind)
                asyncio.run(write_script(extractor, slides))
                for prompt in (extractor.slides_prompt, extractor.frame_prompt):
                    for word in ("video", "ống kính", "on camera", "subtitle"):
                        self.assertNotIn(word, prompt.lower())

    def test_a_slide_the_model_skips_is_reported_and_left_for_the_user(self):
        script = asyncio.run(write_script(_Extractor(skip={3}), _slides(5)))
        self.assertEqual(script["missing"], ["Slide 3"])
        self.assertEqual(script["rows"][2]["script"], "")

    def test_rewriting_keeps_the_old_text_of_a_slide_the_model_skips(self):
        previous = [
            {"scene": SCENE_INTRO, "slide": 1, "script": "Lời cũ mở đầu"},
            {"scene": "Slide 2", "slide": 2, "script": "Lời cũ slide hai"},
            {"scene": "Slide 3", "slide": 3, "script": "Lời cũ slide ba"},
            {"scene": SCENE_OUTRO, "slide": None, "script": "Lời cũ kết"},
        ]
        script = asyncio.run(write_script(_Extractor(skip={3}), _slides(3), prompt="ngắn hơn", previous_rows=previous))
        by_scene = {row["scene"]: row["script"] for row in script["rows"]}
        self.assertTrue(by_scene["Slide 2"].startswith("Slide 2 mới."))
        self.assertEqual(by_scene["Slide 3"], "Lời cũ slide ba")
        self.assertEqual(script["missing"], [])


    def test_a_slide_without_words_gets_no_invented_script(self):
        slides = _slides(5)
        slides[3]["text"] = ""
        extractor = _Extractor()
        script = asyncio.run(write_script(extractor, slides))
        self.assertEqual(script["missing"], ["Slide 4"])
        self.assertEqual(script["rows"][3]["script"], "")


def _png(width=1600, height=1000, color=(200, 30, 30)):
    """A picture with sharp edges (white boxes on `color`), the way a diagram has."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (width, height), color)
    draw = ImageDraw.Draw(image)
    for index in range(4):
        left = 80 + 300 * index
        draw.rectangle([left, 200, left + 160, 400], fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _gradient_png():
    from PIL import Image

    image = Image.new("RGB", (800, 500))
    for x in range(800):
        for y in range(0, 500, 50):
            image.paste((230, 150 + x // 12, 180), (x, y, x + 1, y + 50))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class _Vision:
    """Answers the figure calls the way the model does: JSON with one item per picture.

    `answers` maps a slide title to the reply for its picture (an Exception makes the whole call fail)."""

    model_name = "Qwen3.5-9B"

    def __init__(self, answers):
        self.answers = answers
        self.sent = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        content = messages[0]["content"]
        labels = [part["text"] for part in content[1:] if part["type"] == "text"]
        images = [part for part in content if part["type"] == "image_url"]
        self.sent.append({"kwargs": kwargs, "images": images, "text": content[0]["text"], "labels": labels})
        items = []
        for number, label in enumerate(labels, start=1):
            reply = "TRANG TRÍ"
            for title, answer in self.answers.items():
                if label.endswith(f": {title}"):
                    if isinstance(answer, Exception):
                        raise answer
                    reply = answer
            kind = "decoration" if reply == "TRANG TRÍ" else ("diagram_without_text" if reply.startswith("[no text]") else "diagram")
            item = {"k": number, "kind": "diagram" if kind != "decoration" else "decoration", "has_text": kind != "diagram_without_text", "description": reply.replace("[no text]", "").strip()}
            items.append(item)
        return json.dumps({"items": items})


class FigureTests(unittest.TestCase):
    def test_big_pictures_are_read_from_a_pptx_and_icons_and_backgrounds_are_not(self):
        from pptx import Presentation
        from pptx.util import Emu

        deck = Presentation()
        deck.slide_width, deck.slide_height = Emu(9144000), Emu(5143500)
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        png = _png(400, 300)
        slide.shapes.add_picture(io.BytesIO(png), Emu(500000), Emu(500000), Emu(4500000), Emu(3000000))   # a figure
        slide.shapes.add_picture(io.BytesIO(png), Emu(100000), Emu(100000), Emu(400000), Emu(400000))     # an icon
        slide.shapes.add_picture(io.BytesIO(png), 0, 0, deck.slide_width, deck.slide_height)               # a background
        out = io.BytesIO()
        deck.save(out)
        slides = read_pptx(out.getvalue())
        self.assertEqual(len(slides[0]["images"]), 1)
        self.assertTrue(slides[0]["has_figure"])

    def test_a_picture_is_shrunk_before_the_model_sees_it(self):
        import base64
        from PIL import Image

        url = shrink_image(_png(3000, 2000))
        self.assertTrue(url.startswith("data:image/jpeg;base64,"))
        shrunk = Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1])))
        self.assertLessEqual(max(shrunk.size), 768)
        self.assertIsNone(shrink_image(b"not an image"))

    def test_a_soft_backdrop_is_recognised_without_asking_the_model(self):
        from PIL import Image

        flat = io.BytesIO()
        Image.new("RGB", (600, 400), (240, 200, 205)).save(flat, format="PNG")
        self.assertTrue(is_smooth_picture(flat.getvalue()))
        self.assertTrue(is_smooth_picture(_gradient_png()))
        self.assertFalse(is_smooth_picture(_png()))
        self.assertFalse(is_smooth_picture(b"not an image"))       # unknown: left to the model

    def test_pictures_of_a_deck_travel_in_one_call_and_decorations_are_left_out(self):
        slides = _slides(4)
        for index, slide in enumerate(slides[1:]):
            slide["images"] = [_png(color=(40 * index, 30, 30))]      # each its own picture, none a repeated logo
        slides[1]["images"].append(_gradient_png())                    # a soft backdrop: never sent
        vision = _Vision({"Mục 2": "Sơ đồ ba khối nối nhau bằng mũi tên: mối đe dọa khai thác lỗ hổng dẫn tới tấn công.", "Mục 3": "TRANG TRÍ"})
        described = asyncio.run(describe_figures(vision, slides, True))
        self.assertEqual(described, 1)          # Mục 3 and Mục 4 are decorations to the model
        self.assertEqual(len(vision.sent), 1)                           # one call for all of it
        self.assertEqual(len(vision.sent[0]["images"]), 3)              # the backdrop was not sent
        self.assertIn("mối đe dọa khai thác lỗ hổng", slides[1]["figure"])
        self.assertNotIn("figure", slides[2])                           # TRANG TRÍ: nothing to say about it
        self.assertTrue(all("images" not in slide for slide in slides))
        self.assertNotIn("model_override", vision.sent[0]["kwargs"])   # the normal order: self-hosted, then Gemini
        self.assertTrue(vision.sent[0]["images"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_a_diagram_with_no_word_in_it_is_a_drawing_not_something_to_teach_from(self):
        slides = _slides(3)
        for index, slide in enumerate(slides[1:]):
            slide["images"] = [_png(color=(40 * index, 30, 30))]
        vision = _Vision({"Mục 2": "[no text] Sơ đồ ba mũi tên xanh xếp song song trên nền đen, không có nhãn.", "Mục 3": "Sơ đồ có nhãn Threat, Vulnerability, Attack nối bằng mũi tên."})
        described = asyncio.run(describe_figures(vision, slides, True))
        self.assertEqual(described, 1)
        self.assertNotIn("figure", slides[1])
        self.assertIn("Threat", slides[2]["figure"])

    def test_a_failed_call_leaves_the_slides_to_be_written_from_their_text(self):
        slides = _slides(3)
        for index, slide in enumerate(slides[1:]):
            slide["images"] = [_png(color=(40 * index, 30, 30))]
        vision = _Vision({"Mục 2": RuntimeError("model down")})
        self.assertEqual(asyncio.run(describe_figures(vision, slides, True)), 0)
        self.assertTrue(all("figure" not in slide and "images" not in slide for slide in slides))

    def test_many_pictures_are_split_into_calls_of_a_few(self):
        slides = _slides(1) + [
            {"number": number, "title": f"Mục {number}", "text": "chữ", "notes": "", "has_figure": True, "images": [_png(color=(10 * number, 20, 30))]}
            for number in range(2, 16)
        ]
        vision = _Vision({})
        asyncio.run(describe_figures(vision, slides, True))
        self.assertEqual([len(call["images"]) for call in vision.sent], [6, 6, 2])

    def test_a_powerpoint_chart_is_read_as_its_data(self):
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE
        from pptx.util import Emu

        deck = Presentation()
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        data = CategoryChartData()
        data.categories = ["2020", "2021", "2022"]
        data.add_series("Sản lượng", (1.76, 1.74, 1.85))
        slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Emu(500000), Emu(500000), Emu(5000000), Emu(3000000), data)
        out = io.BytesIO()
        deck.save(out)
        text = read_pptx(out.getvalue())[0]["text"]
        self.assertIn("Biểu đồ", text)
        self.assertIn("Sản lượng", text)
        self.assertIn("2021 = 1.74", text)

    def test_a_picture_repeated_on_several_slides_is_template_not_lesson(self):
        logo, figure = _png(color=(0, 0, 200)), _png(color=(0, 200, 0))
        slides = [{"images": [logo]}, {"images": [logo, figure]}, {"images": [logo]}, {"images": [figure]}]
        removed = _drop_template_pictures(slides)
        self.assertEqual(removed, 3)
        self.assertEqual([len(slide["images"]) for slide in slides], [0, 1, 0, 1])    # the figure is on two slides only

    def test_figures_can_be_switched_off(self):
        slides = _slides(3)
        slides[1]["images"] = [_png()]
        vision = _Extractor()
        script = asyncio.run(write_script(vision, slides, look_at_figures=False))
        self.assertEqual(script["figures_described"], 0)
        self.assertNotIn("images", slides[1])

    def test_the_title_slide_is_not_looked_at(self):
        slides = _slides(3)
        for index, slide in enumerate(slides):
            slide["images"] = [_png(color=(40 * index, 30, 30))]
        vision = _Vision({})
        asyncio.run(describe_figures(vision, slides, True))
        self.assertEqual(len(vision.sent[0]["images"]), 2)

    def test_a_slide_with_no_words_is_written_from_its_figure_and_left_empty_without_one(self):
        slides = _slides(4)
        slides[1]["text"] = ""                      # only a screenshot: the picture carries the content
        slides[1]["images"] = [_png(color=(10, 30, 30))]
        slides[2]["text"] = ""                      # only a decoration
        slides[2]["images"] = [_png(color=(90, 30, 30))]

        class Both(_Extractor, _Vision):
            def __init__(self):
                _Extractor.__init__(self)
                _Vision.__init__(self, {"Mục 2": "Ảnh chụp màn hình Android Studio với LinearLayout chứa hai Button xếp dọc."})

            async def _llm_completion_plain_text(self, messages, **kwargs):
                if isinstance(messages[0]["content"], list):
                    return await _Vision._llm_completion_plain_text(self, messages, **kwargs)
                return await _Extractor._llm_completion_plain_text(self, messages, **kwargs)

        script = asyncio.run(write_script(Both(), slides))
        by_scene = {row["scene"]: row["script"] for row in script["rows"]}
        self.assertTrue(by_scene["Slide 2"])
        self.assertEqual(by_scene["Slide 3"], "")
        self.assertEqual(script["missing"], ["Slide 3"])

    def test_the_description_is_given_to_the_script_writer(self):
        slides = _slides(3)
        slides[1]["images"] = [_png()]
        seen = {}

        class Both(_Extractor, _Vision):
            def __init__(self):
                _Extractor.__init__(self)
                _Vision.__init__(self, {"Mục 2": "Sơ đồ ba khối nối bằng mũi tên, đủ dài để hợp lệ."})

            async def _llm_completion_plain_text(self, messages, **kwargs):
                if isinstance(messages[0]["content"], list):
                    return await _Vision._llm_completion_plain_text(self, messages, **kwargs)
                if kwargs.get("call_purpose") == "lecture_script_slides":
                    seen["payload"] = json.loads(messages[1]["content"])
                return await _Extractor._llm_completion_plain_text(self, messages, **kwargs)

        script = asyncio.run(write_script(Both(), slides))
        self.assertEqual(script["figures_described"], 1)
        first = seen["payload"]["slides"][0]
        self.assertEqual(first["figure_description"], "Sơ đồ ba khối nối bằng mũi tên, đủ dài để hợp lệ.")
        self.assertNotIn("figure_description", seen["payload"]["slides"][1])
        self.assertEqual(slides[1]["figure"], first["figure_description"])      # kept on the slide, for rewriting later


class _Translator:
    """Answers a translation call: every paragraph comes back with the target language in front.

    `drop_once` makes the first answer for a multi-row batch lose a paragraph of row `drop_once`,
    the way a model merges two lines; `always_drop` keeps doing it."""

    def __init__(self, drop_once=None, always_drop=None):
        self.drop_once = drop_once
        self.always_drop = always_drop
        self.calls = []

    async def _llm_completion_plain_text(self, messages, **kwargs):
        system = messages[0]["content"]
        target = "EN" if system.startswith("You turn the spoken script") else "VI"
        payload = json.loads(messages[1]["content"])
        self.calls.append({"target": target, "rows": [row["i"] for row in payload["rows"]], "system": system, "title": payload["title"]})
        rows = []
        for row in payload["rows"]:
            paragraphs = [f"{target}:{text}" for text in row["paragraphs"]]
            if row["i"] == self.always_drop or (row["i"] == self.drop_once and len(payload["rows"]) > 1):
                paragraphs = paragraphs[:-1]
            rows.append({"i": row["i"], "paragraphs": paragraphs})
        return json.dumps({"rows": rows})


class SubtitleTranslationTests(unittest.TestCase):
    def test_every_row_is_translated_paragraph_for_paragraph(self):
        translator = _Translator()
        result = asyncio.run(translate_scripts(translator, ["Chào các em.\n\nHôm nay học bài mới.", "", "Một đoạn."], "en", title="Bài 1"))
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["target"], "en")
        self.assertEqual(result["items"], [
            {"i": 0, "text": "EN:Chào các em.\n\nEN:Hôm nay học bài mới."},
            {"i": 2, "text": "EN:Một đoạn."},
        ])
        self.assertEqual(translator.calls[0]["title"], "Bài 1")
        self.assertIn("Never translate word by word", translator.calls[0]["system"])

    def test_an_english_script_is_translated_into_vietnamese(self):
        translator = _Translator()
        result = asyncio.run(translate_scripts(translator, ["Hello everyone.\n\nLet's begin."], "vi", note="xưng cô"))
        self.assertEqual(result["items"][0]["text"], "VI:Hello everyone.\n\nVI:Let's begin.")
        self.assertIn("không dịch từng chữ", translator.calls[0]["system"])
        self.assertIn("xưng cô", translator.calls[0]["system"])

    def test_a_presentation_is_translated_in_the_presenters_voice(self):
        for target, expected, unwanted in (("en", "presenter", "lecturer"), ("vi", "người trình bày", "giảng viên")):
            translator = _Translator()
            asyncio.run(translate_scripts(translator, ["Một đoạn."], target, mode="presentation"))
            self.assertIn(expected, translator.calls[0]["system"])
            self.assertNotIn(unwanted, translator.calls[0]["system"])
            self.assertNotIn("{", translator.calls[0]["system"].split("JSON")[0].split("You get")[0])

    def test_a_row_that_comes_back_with_a_line_missing_is_asked_again_alone(self):
        translator = _Translator(drop_once=1)
        result = asyncio.run(translate_scripts(translator, ["a\n\nb", "c\n\nd\n\ne"], "en"))
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["items"][1]["text"], "EN:c\n\nEN:d\n\nEN:e")
        self.assertEqual([call["rows"] for call in translator.calls], [[0, 1], [1]])

    def test_a_row_that_keeps_failing_is_reported_not_half_translated(self):
        translator = _Translator(always_drop=0)
        result = asyncio.run(translate_scripts(translator, ["a\n\nb", "c"], "en"))
        self.assertEqual(result["failed"], [0])
        self.assertEqual([item["i"] for item in result["items"]], [1])

    def test_nothing_to_translate_gives_nothing(self):
        result = asyncio.run(translate_scripts(_Translator(), ["", "  "], "en"))
        self.assertEqual((result["items"], result["failed"]), ([], []))


class LectureScriptWorkbookTests(unittest.TestCase):
    def test_english_goes_in_a_fourth_column_only_when_there_is_some(self):
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")
        plain = load_workbook(io.BytesIO(build_workbook({"title": "T", "rows": [{"scene": "Slide 2", "script": "Một.", "note": ""}]}))).active
        self.assertIsNone(plain["D4"].value)
        self.assertEqual({str(c) for c in plain.merged_cells.ranges}, {"A1:C1", "A2:C2"})
        both = load_workbook(io.BytesIO(build_workbook({"title": "T", "rows": [
            {"scene": "Slide 2", "script": "Một.", "note": "", "alt": "One."},
            {"scene": "Slide 3", "script": "Hai.", "note": ""},
        ]}))).active
        self.assertEqual([both[f"{c}4"].value for c in "ABCD"], ["PHẦN", "LỜI THOẠI", "LỜI THOẠI (ENGLISH)", "GHI CHÚ"])
        self.assertEqual(both["B5"].value, "Một.")
        self.assertEqual(both["C5"].value, "One.")
        self.assertIsNone(both["C6"].value)
        self.assertEqual(both["D5"].value, None)
        self.assertEqual({str(c) for c in both.merged_cells.ranges}, {"A1:D1", "A2:D2"})
        # a set saved before the subtitles could be Vietnamese kept them under "en"
        legacy = load_workbook(io.BytesIO(build_workbook({"title": "T", "rows": [{"scene": "Slide 2", "script": "Một.", "note": "", "en": "One."}]}))).active
        self.assertEqual(legacy["C5"].value, "One.")
        # an English deck: the script is the English column, the subtitles are Vietnamese
        english = load_workbook(io.BytesIO(build_workbook({"title": "T", "language": "en", "rows": [
            {"scene": "Slide 2", "script": "One.", "note": "", "alt": "Một."},
        ]}))).active
        self.assertEqual([english[f"{c}4"].value for c in "ABCD"], ["PHẦN", "LỜI THOẠI (ENGLISH)", "LỜI THOẠI (TIẾNG VIỆT)", "GHI CHÚ"])
        self.assertEqual((english["B5"].value, english["C5"].value), ("One.", "Một."))

    def test_workbook_has_the_layout_of_a_production_script(self):
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")
        data = build_workbook({
            "title": "Video 4: Mối đe dọa / Lỗ hổng", "duration_minutes": 8,
            "rows": [
                {"scene": SCENE_INTRO, "script": "Chào các em.\n\nHôm nay…", "note": "Nhìn biểu đồ"},
                {"scene": "Slide 2", "script": "Nội dung.", "note": ""},
            ],
        })
        sheet = load_workbook(io.BytesIO(data)).active
        self.assertEqual(sheet["A1"].value, "Video 4: Mối đe dọa / Lỗ hổng")
        self.assertEqual(sheet["A2"].value, "Thời lượng dự kiến: 8 phút")
        self.assertEqual([sheet[f"{column}4"].value for column in "ABC"], ["PHẦN", "LỜI THOẠI", "GHI CHÚ"])
        self.assertEqual(sheet["A5"].value, SCENE_INTRO)
        self.assertEqual(sheet["B5"].value, "Chào các em.\n\nHôm nay…")
        self.assertEqual(sheet["C5"].value, "Nhìn biểu đồ")
        self.assertIsNone(sheet["C6"].value)
        self.assertEqual(sheet["B5"].font.name, "Times New Roman")
        self.assertTrue(sheet["B5"].alignment.wrap_text)
        self.assertEqual({str(cells) for cells in sheet.merged_cells.ranges}, {"A1:C1", "A2:C2"})

    def test_several_scripts_share_one_workbook_with_a_sheet_each(self):
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest("openpyxl is not installed")
        row = [{"scene": "Slide 2", "script": "Nội dung.", "note": ""}]
        data = build_workbook_of([
            {"title": "Video 4: A", "sheet": "Video 4", "duration_minutes": 8, "rows": row},
            {"title": "Video 5: B", "sheet": "Video 5", "duration_minutes": 7, "rows": row},
            {"title": "Trùng tên", "sheet": "video 4", "duration_minutes": 1, "rows": row},
        ])
        workbook = load_workbook(io.BytesIO(data))
        self.assertEqual(workbook.sheetnames, ["Video 4", "Video 5", "video 4 (2)"])
        self.assertEqual(workbook["Video 5"]["A1"].value, "Video 5: B")
        self.assertEqual(workbook["Video 5"]["A2"].value, "Thời lượng dự kiến: 7 phút")

    def test_sheet_name_is_legal_in_excel(self):
        self.assertEqual(sheet_name("Video 4: A/B [x]"), "Video 4  A B  x")
        self.assertLessEqual(len(sheet_name("a" * 80)), 31)


if __name__ == "__main__":
    unittest.main()


def test_slides_a_batch_reply_skips_are_written_one_by_one():
    """The model writes only the first slide of a group twice: the others are asked for alone, not left empty."""
    from services.lecture_script import writer

    text = "Các em hãy cùng nhìn vào nội dung của slide này, đây là phần quan trọng của bài học hôm nay nhé."

    class Model:
        def __init__(self):
            self.sizes = []

        async def _llm_completion_plain_text(self, messages, **kwargs):
            slides = json.loads(messages[-1]["content"])["slides"]
            self.sizes.append(len(slides))
            return json.dumps({"items": [{"slide": slides[0]["slide"], "script": text}]})

    model = Model()
    batch = [{"number": number, "title": f"Phần {number}", "text": "Nội dung"} for number in (7, 8, 9)]
    found = asyncio.run(writer._write_batch(model, "Khí hậu", "", batch, "", "", True))
    assert sorted(found) == [7, 8, 9]
    assert model.sizes[:2] == [3, 3] and sorted(model.sizes[2:]) == [1, 1]


class SplitTranslationTests(unittest.TestCase):
    def test_a_one_block_row_translated_into_several_paragraphs_is_kept(self):
        class Splitter(_Translator):
            async def _llm_completion_plain_text(self, messages, **kwargs):
                payload = json.loads(messages[1]["content"])
                return json.dumps({"rows": [{"i": row["i"], "paragraphs": ["EN:first half", "EN:second half"]}
                                            for row in payload["rows"]]})

        result = asyncio.run(translate_scripts(Splitter(), ["Một khối lời thoại dài không xuống dòng."], "en"))
        self.assertEqual(result["failed"], [])
        self.assertEqual(result["items"][0]["text"], "EN:first half\n\nEN:second half")
