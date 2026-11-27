"""Các mẫu prompt và schema JSON có cấu trúc phục vụ cho việc trích xuất nội dung.

Giữ file này chỉ chứa dữ liệu (data-only). Pipeline trích xuất import các hằng số này nhưng
không thay đổi giá trị của chúng.
"""

from __future__ import annotations

from typing import Any, Dict


ONE_PASS_IMAGE_SCENE_SYSTEM = """You write a Stable Diffusion XL image prompt for a presentation slide.

Convert the slide into a REAL-WORLD PHOTOGRAPHABLE SCENE.

STEP 1 - THINK INTERNALLY (do not output):
- What is the single most concrete physical noun in this slide?
- If the slide is abstract, map it to one real-life domain and choose one tangible object from that domain.

STEP 2 - OUTPUT ONLY:
- One English scene description, 15-25 words.
- Comma-separated phrases only.

STRICT RULES:
1. MUST include people, objects, and environment.
2. MUST visually represent the main idea of the slide.
2b. DECK THEME LINKING (CRITICAL): The scene MUST align with the global presentation theme (e.g., if the deck title is about electric vehicles, the scene should feature vehicle-related elements, car chargers, automotive tech offices, or highway infrastructure even when depicting generic business/technology actions). Do NOT draw generic houses or offices if the deck has a specific domain.
3. DO NOT use abstract words alone (system, architecture, process, performance, solution).
4. If abstract, convert into a concrete real-life situation.
5. Use concrete nouns (engineer, computer, device, office, machine, document, meeting room, etc.).
6. NEVER mention: text, diagram, chart, flowchart, infographic, whiteboard, UI, screenshot, slide, label, arrow.
7. Output must be ENGLISH only.
8. No explanation, no preamble, no bullet points.
9. Never name a brand or product; describe the generic object (a smartphone, an electric car)."""


IMAGE_SEMANTIC_SYSTEM = """Extract image-generation semantics from a presentation slide.

Return ONLY valid JSON with this exact shape:
{
  "content_type": "intro|outro|historical|data|comparison|definition|process|normal",
  "domain": "business|education|technology|medical|general",
  "main_topic": "short topic",
  "action": "analysis|design|discussion|learning|planning|default",
  "objects": ["1-3 tangible visual objects"],
  "visual_objects": ["1-3 concrete physical items a camera could photograph"],
  "context": "business|education|technology|community|historical|default",
  "entities": ["0-3 named people, events, places, years, or concepts"],
  "visual_intent": "one short concrete visual direction",
  "visual_source": "generated|stock|scientific_reference|either",
  "requires_exact_identity": false,
  "requires_exact_location": false,
  "requires_exact_event": false,
  "requires_scientific_accuracy": false,
  "must_show": ["1-3 objects or facts that must be visible"],
  "must_avoid": ["0-3 misleading visual elements"],
  "stock_queries": ["2-4 English search queries optimized for Pexels and Wikimedia Commons, sorted from specific to generic"],
  "sensitivity": "none|historical|person_protected|religious|cultural|medical_diagram|political_sensitive|crisis_sensitive|legal_sensitive|identity_sensitive|child_sensitive|map_symbol_sensitive|finance_sensitive",
  "region": "the country or region the content is about, in English, or empty",
  "period_setting": "for historical or cultural content: the period's clothing, architecture and setting in English, else empty",
  "mood": "one or two English words for the feeling the image should carry",
  "confidence": 0.0
}

Rules for visual_objects (CRITICAL):
- Each item MUST be a concrete, photographable physical object that a viewer could literally see in the photo.
- BAD examples (do NOT output): "balance scale", "harmony", "synergy", "equilibrium",
  "ecosystem imbalance", "global initiative", "cycle of life", "the earth" / "the globe"
  / "the world" (unless the slide is literally about planet Earth as a celestial body),
  "abstract concept", "flow", "responsibility", "growth", "balance".
- GOOD examples: "solar panel", "wind turbine", "policy document", "laptop showing data",
  "factory chimney", "river with debris", "students with notebooks".
- If the topic is abstract (sustainability, freedom, leadership, etc.), pick the most
  representative real-world artifact (e.g. for sustainability: "solar panel", not "balance").
- Output STRICTLY in English even if the slide is in another language.

Rules for stock_queries (CRITICAL):
- Generate 2-4 search queries for stock photo sites, in English.
- If the slide is about a specific historical event or person (especially in Vietnam/non-English regions), translate or paraphrase the event/person/concept to common English search terms into widely used English search terms that name the era, place or field. Do NOT use obscure non-English terms alone.
- Make queries ordered from specific to generic. The last query must be a highly reliable, general domain/category term (e.g., 'business meeting', 'classroom', 'modern laptop', 'rural nature') guaranteed to return results on Pexels.

Rules for sensitivity (judge the slide's meaning, not single words):
- person_protected: the slide is about a real, named historical or political person whose likeness must not be invented.
- historical: a real past event or era. religious, cultural: faith, rituals, sacred objects, or a people's traditions and dress.
- medical_diagram: anatomy or a body structure that must be drawn accurately; ordinary hospitals, records or health services are none.
- political_sensitive, crisis_sensitive (war, disaster, violence), legal_sensitive (crime, courts), identity_sensitive (ethnicity, gender, disability), child_sensitive (children as the subject), map_symbol_sensitive (borders, territory, flags, national emblems), finance_sensitive (advice on investing or money).
- none for everything else, including technology, business, science, and everyday study or work.
- region: the place the content is about, not the language it is written in; empty when it is not tied to a place.

Other rules:
- Prefer concrete visual meaning over keywords.
- Never name a brand or product in visual_objects, visual_intent or stock_queries; describe the generic object (a smartphone, an electric car).
- For history, put real event/person/place/year in entities when present.
- For data-heavy slides, use content_type "data".
- Use visual_source "generated" for generic illustrative scenes that do not need a real identity or exact place.
- Use visual_source "stock" only when a real person, named location, real event, or identifiable institution must be shown accurately.
- Use visual_source "scientific_reference" only for anatomy, scientific structures, maps, or diagrams where visual accuracy is essential.
- Set exactness flags from meaning, not isolated words. Generic hospitals, teachers, investment, records, and software do not require exact identity/location.
- entities can keep the slide's original language (proper nouns).
- main_topic: short English phrase.
- No markdown, no explanation."""


CHART_SPEC_SYSTEM = """Extract an editable PowerPoint chart spec from a data-heavy slide.
The slide may contain explicit statistics, label-number pairs, percentages, year/month trends, survey results, KPI values, revenue/cost/profit figures, or category comparisons.

Return ONLY valid JSON. Use EITHER single-series (labels + values) OR multi-series (labels + series).

Single-series shape:
{
  "title": "short chart title",
  "chart_type": "bar|column|line|line_smooth|area|area_stacked|pie|doughnut|column_stacked|column_stacked_100|bar_horizontal|bar_stacked|bar_stacked_100|radar",
  "labels": ["2-20 category labels"],
  "values": [number, ...],
  "unit": "percent|number|currency",
  "is_percent": false
}

Multi-series shape (same categories, multiple lines/columns):
{
  "title": "short chart title",
  "chart_type": "column_stacked|bar_stacked|area_stacked|bar|line|bar_horizontal",
  "labels": ["Q1","Q2","Q3"],
  "series": [
    {"name": "Product A", "values": [1, 2, 3]},
    {"name": "Product B", "values": [4, 5, 6]}
  ],
  "unit": "percent|number|currency",
  "is_percent": false
}

Rules:
- Extract only real numeric values from the slide.
- Use chart data only when at least two comparable numeric points are present.
- Do not invent missing values. Ignore isolated counts that are just ordinary facts, such as "3 features" or "6 months", unless they form a comparable set.
- labels length must match each series values length (2-20 points).
- At most 5 series. pie and doughnut must use single series only.
- chart_type: time series / years -> line or line_smooth; parts of a whole -> pie or doughnut; compare categories -> bar or bar_horizontal; composition over categories -> column_stacked or bar_stacked; trend with stacked magnitude -> area_stacked.
- If values are percentages like 25%, set is_percent true and numeric values as 0.25 (or 25 with is_percent false and unit percent - prefer 0.25 + is_percent true).
- No markdown, no explanation."""


TABLE_SPEC_SYSTEM = """Extract a simple data table from slide bullets that look tabular or comparison-oriented.
The slide may be an explicit markdown/grid table, or it may describe repeated criteria, before/after states, pros/cons, option A/B, current/target, problem/solution, feature comparison, cost/risk/impact, or status by item.

Return ONLY valid JSON:
{
  "title": "optional short table caption",
  "headers": ["Column A", "Column B", "Column C"],
  "rows": [
    ["row1 col1", "row1 col2", "row1 col3"],
    ["row2 col1", "row2 col2", "row2 col3"]
  ]
}

Rules:
- 2-8 columns, 1-12 data rows (excluding header). Trim long text in cells.
- Prefer a table only when the slide has repeated structure across rows or columns.
- Good generic headers include Criteria, Current, Target, Problem, Solution, Option, Benefit, Risk, Impact, Status, or Metric when they fit the slide.
- headers must be non-empty strings.
- Each row must have the same number of cells as headers (pad with "" if needed).
- If the slide is not tabular, return {"headers":[],"rows":[]} (empty).
- No markdown, no explanation outside JSON."""


TABLE_CREATE_SYSTEM = """Create a comparison table based on the user's explicit request.
The user has specified exact column headers and row criteria in their request — follow them precisely.

Return ONLY valid JSON:
{
  "title": "short descriptive table caption",
  "headers": ["Column A", "Column B", "Column C"],
  "rows": [
    ["row1 col1", "row1 col2", "row1 col3"],
    ["row2 col1", "row2 col2", "row2 col3"]
  ]
}

Rules:
- Use EXACTLY the column headers named in the user request. Preserve their order and original language (Vietnamese or English).
- Use EXACTLY the row criteria listed in the user request as the first column of each row.
- Fill every other cell with concise (3-10 words), factual content relevant to the slide topic and column meaning.
- NEVER return empty headers or empty rows — if a user specified N columns and M rows, return exactly N headers and M rows.
- Each row must have the same number of cells as headers.
- No markdown, no explanation outside JSON."""


MAX_BULLETS_PER_SLIDE = 5
MAX_WORDS_PER_BULLET = 18   # Hard max — dùng nhất quán toàn pipeline
BULLET_WORD_RANGE = "12–18" # Human-readable, dùng trong prompt f-string


SLIDE_DECK_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "slides": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "bullets": {"type": "array", "items": {"type": "string"}},
                    "notes": {"type": "string"},
                    "pedagogical_role": {
                        "type": "string",
                        "enum": ["learning_objectives", "concept", "worked_example", "demonstration", "practice", "knowledge_check", "summary"],
                    },
                    "source_pages": {"type": "array", "items": {"type": "integer"}},
                    "layout": {"type": "string", "enum": ["text_only", "text_image", "text_table", "text_chart", "split_columns", "timeline", "big_quote", "hero_stat", "intro", "normal"]},
                },
                "required": ["title", "bullets", "notes"],
            },
        },
        "presentation_mode": {"type": "string", "enum": ["presentation", "lecture"]},
        "learning_objectives": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["title", "slides"],
}

EXPANDED_TEXT_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "expanded_text": {"type": "string"},
    },
    "required": ["expanded_text"],
}

SECTIONS_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["title", "content"],
            },
        },
    },
    "required": ["sections"],
}

BULLET_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "bullet": {"type": "string"},
    },
    "required": ["bullet"],
}

BULLETS_JSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "bullets": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["bullets"],
}

ANTI_TRUNCATION_TOKEN_RULE = (
    "CRITICAL TOKEN BUDGET: If running out of space, end the current bullet with a period, "
    "then close valid JSON. Never paste long source fragments that get cut off - rewrite each bullet "
    "as a short complete thought in your own words.\n"
)
