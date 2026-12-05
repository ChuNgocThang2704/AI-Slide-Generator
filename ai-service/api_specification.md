# AI Service API Specification

Tai lieu nay mo ta API noi bo ma Java Document Service dung de sinh va sua slide dang JSON. FE khong goi AI Service truc tiep; FE goi Document Service (`../back-end/document-service/README.md`).

Base URL vi du:

```txt
http://localhost:8000
```

Trong moi truong deploy, thay bang domain/IP cua AI Service.

## Khung Response Chung

Moi response JSON cua moi endpoint (thanh cong hay loi) co cung ba truong (`app/schemas/response.py`):

```json
{"code": "OK", "message": "Thành công.", "data": {"task_id": "..."}}
```

- `code`: `"OK"` khi thanh cong; khi loi la ten ma loi (bang o muc "HTTP Error Response").
- `message`: cau tieng Viet doc duoc, BE dua thang cho nguoi dung.
- `data`: ket qua cua endpoint, hoac so lieu kem theo khi loi.

Cac vi du "Submit Response", "Processing Response"... ben duoi chi ghi noi dung cua `data`. HTTP status la ma
that (200, 400, 410...). File tai ve (`/api/lecture-script/export`, `/export-pptx`) va `/outputs/...` tra thang noi dung file.

## Tong Quan Luong Tich Hop

Luong chinh:

1. Java BE gui prompt va file tuy chon den `POST /api/generate-slide-spec`.
2. AI Service tra ngay `task_id`.
3. Java BE poll `GET /api/status/{task_id}`.
4. Khi `status = completed`, doc deck JSON tai `result.deck`.
5. Neu nguoi dung yeu cau sua, goi `POST /api/revise-slide-spec`.
6. Poll task revise qua `GET /api/status/{task_id}` va render lai `result.deck`.

Trang thai task:

```txt
pending | processing | completed | failed | error | cancelled
```

## 1. Generate Slide Spec

Tao deck slide dang JSON de FE render/edit/export.

```txt
POST /api/generate-slide-spec
Content-Type: multipart/form-data
```

### Request Fields

Luon truyen `text`; `file` la tai lieu nguon tuy chon.

| Field | Type | Required | Description |
|---|---:|---:|---|
| `text` | string | Yes | Prompt hoac noi dung dau vao. Neu gui kem `file`, phai neu ro muc dich va pham vi can khai thac. |
| `file` | file | No | File nguon. Ho tro `.docx`, `.pdf`, `.txt`. |
| `plan` | string | No | Goi gioi han tai nguyen: `free`, `pro`, `ultra`. Mac dinh `pro`. |
| `slide_count` | integer | No | So slide mong muon. Neu khong truyen, AI Service tu uoc luong theo noi dung/prompt. |
| `generate_images` | string | No | Mac dinh la bat neu co image provider. Chi gui `"false"` khi chu dong tat anh. |
| `image_limit` | integer | No | So anh toi da muon sinh. Neu khong truyen, service tu tinh theo plan/so slide. |
| `fast` | string | No | `"true"` = ban nhap nhanh: bo buoc viet truoc tai lieu chi tiet tu prompt va buoc duyet ghi chu thuyet trinh. Mac dinh `"false"`. |

Yeu cau file chung chung nhu `Tao slide tu file` hoac prompt qua ngan se bi tu choi bang HTTP 400 truoc khi tao task.

### Request Example

```bash
curl -X POST "http://localhost:8000/api/generate-slide-spec" \
  -F "text=Tao 8 slide tieng Viet ve he thong bai do xe thong minh trong truong dai hoc. Hay co bieu do Q1 45%, Q2 58%, Q3 72%, Q4 81%. Hay co bang so sanh quan ly thu cong va he thong thong minh theo cac tieu chi: toc do xu ly, do chinh xac, chi phi van hanh, trai nghiem sinh vien." \
  -F "plan=pro"
```

### Submit Response

API xu ly bat dong bo, nen response ban dau chi co `task_id`.

```json
{
  "task_id": "95915ceb-eda2-4890-a954-efff6069c547",
  "status": "processing",
  "message": "Processing JSON Spec via Redis worker...",
  "check_status_url": "/api/status/95915ceb-eda2-4890-a954-efff6069c547"
}
```

Sau do poll:

```txt
GET /api/status/95915ceb-eda2-4890-a954-efff6069c547
```

## 2. Revise Slide Spec

Sua deck da sinh bang prompt tu nhien. API nay dung de user yeu cau sua noi dung, bang, chart, anh, hoac toan bo deck.

```txt
POST /api/revise-slide-spec
Content-Type: multipart/form-data
```

### Request Fields

| Field | Type | Required | Description |
|---|---:|---:|---|
| `source_task_id` | string | Yes | `task_id` cua deck da completed truoc do. |
| `revision_prompt` | string | Yes | Yeu cau sua bang ngon ngu tu nhien. |
| `plan` | string | No | `free`, `pro`, `ultra`. Mac dinh `pro`. |
| `generate_images` | string | No | Mac dinh bat. Chi gui `"false"` khi chu dong cam sinh/sua anh. |
| `revision_scope` | string | No | `auto`, `slide`, `deck`. Mac dinh nen de `auto`. |
| `slide_index` | integer | No | Slide can sua, 0-based. Thuong khong can truyen neu prompt da noi ro. |
| `slide_number` | integer | No | Slide can sua, 1-based. Thuong khong can truyen neu prompt da noi ro. |
| `context_slide_number` | integer | No | Slide dang mo, 1-based. Chi la context yeu; AI van tu quyet dinh target theo prompt. |
| `target_slide_indices` | string | No | Danh sach index 0-based, co the la JSON array hoac chuoi cach nhau boi dau phay. |
| `target_slide_numbers` | string | No | Danh sach so slide 1-based, co the la JSON array hoac chuoi cach nhau boi dau phay. |
| `image_limit` | integer | No | So anh toi da khi yeu cau sua/sinh anh. |

Khuyen nghi Java BE chi can gui:

```txt
source_task_id
revision_prompt
plan=pro
revision_scope=auto
context_slide_number=2
```

AI Service se tu hieu sua mot slide, nhieu slide hay full deck dua tren prompt.
`context_slide_number` chi cho planner biet slide dang mo va khong khoa target.
Chi gui `revision_scope=slide` cung `slide_number`/`slide_index` khi mot control
chuong trinh can bat buoc target, khong dung cach nay cho o prompt tu nhien.

Contract revise:

- Sua mot/vai slide: slide ngoai target duoc giu nguyen ca text, visual va layout.
- Chi doi title: cac field con lai cua slide duoc giu nguyen.
- Them slide: deck cu duoc giu nguyen va slide moi duoc append.
- Xoa slide: cac slide con lai duoc giu nguyen va danh lai `index` lien tuc.
- Sua table: response tra bang hoan chinh, khong chi tra delta; khong co cell rong.
- Sua chart: labels, values, unit va `chart_type` nam trong object `chart` cuoi.
- Sua anh: image generation duoc bat mac dinh; ket qua co image URL/path trong slide dich.

### Request Examples

Sua anh mot slide:

```bash
curl -X POST "http://localhost:8000/api/revise-slide-spec" \
  -F "source_task_id=95915ceb-eda2-4890-a954-efff6069c547" \
  -F "revision_prompt=Anh o slide 3 chua khop, hay doi thanh bai do xe dai hoc hien dai co cam bien IoT, camera giam sat va bang dien tu hien thi so cho trong." \
  -F "plan=pro" \
  -F "generate_images=true"
```

Sua bang:

```bash
curl -X POST "http://localhost:8000/api/revise-slide-spec" \
  -F "source_task_id=95915ceb-eda2-4890-a954-efff6069c547" \
  -F "revision_prompt=Chuyen slide so sanh phuong an thanh bang ro rang hon, gom cac cot: Tieu chi, Quan ly thu cong, He thong thong minh, Nhan xet." \
  -F "plan=pro" \
  -F "generate_images=true"
```

Sua chart:

```bash
curl -X POST "http://localhost:8000/api/revise-slide-spec" \
  -F "source_task_id=95915ceb-eda2-4890-a954-efff6069c547" \
  -F "revision_prompt=O slide co so lieu Q1-Q4, hay doi thanh bieu do duong de the hien xu huong tang theo thoi gian." \
  -F "plan=pro" \
  -F "generate_images=true"
```

Sua full deck:

```bash
curl -X POST "http://localhost:8000/api/revise-slide-spec" \
  -F "source_task_id=95915ceb-eda2-4890-a954-efff6069c547" \
  -F "revision_prompt=Sua toan bo bai cho giong van chuyen nghiep hon, tieu de ngan gon hon, bullet cu the hon va giam cac cau chung chung." \
  -F "plan=pro" \
  -F "generate_images=true"
```

### Submit Response

```json
{
  "task_id": "64c7ea2d-2dcd-4768-991e-593736dbc600",
  "source_task_id": "95915ceb-eda2-4890-a954-efff6069c547",
  "revision_scope": "auto",
  "target_slide_indices": [5],
  "status": "processing",
  "message": "Revising JSON Spec via Redis worker...",
  "check_status_url": "/api/status/64c7ea2d-2dcd-4768-991e-593736dbc600"
}
```

Sau do poll `GET /api/status/{task_id}` giong generate.

## 3. Get Task Status

Dung de poll tien do va lay ket qua cuoi cung.

```txt
GET /api/status/{task_id}
```

### Processing Response

```json
{
  "status": "processing",
  "progress": 68,
  "result": {
    "images": {
      "done": 1,
      "total": 4
    }
  }
}
```

`result` trong luc processing co the rong hoac chua thong tin tam thoi nhu `chunks`, `images`.

### Completed Response

Khi `status = completed`, deck JSON nam tai `result.deck`.

```json
{
  "status": "completed",
  "progress": 100,
  "result": {
    "task_id": "95915ceb-eda2-4890-a954-efff6069c547",
    "status": "completed",
    "mode": "json_spec",
    "spec_version": "1.2",
    "slide_preset": "modern",
    "color_theme": "modern",
    "title_slide": {
      "title": "He thong bai do xe thong minh",
      "subtitle": "Tao boi PSlide"
    },
    "content_slide_footer": "PSlide",
    "deck": {
      "title": "He thong bai do xe thong minh",
      "slides": []
    }
  }
}
```

Voi task revise, `result` co them metadata:

```json
{
  "revision_scope": "slide",
  "target_slide_indices": [5],
  "changed_fields": ["text"],
  "post_review": {
    "kind": "revise_contract_qa",
    "issues": [],
    "fixes": [],
    "ok": true
  },
  "revision_prompt": "..."
}
```

`post_review.ok=true` chi khi JSON cuoi khong con contract issue. BE co the log
field nay de monitor/debug; FE khong bat buoc hien cho user.

### Error Response

```json
{
  "status": "error",
  "progress": 0,
  "result": {
    "error": "Error message"
  }
}
```

### HTTP Error Response

Moi loi HTTP (4xx, 5xx) cua moi endpoint dung cung khung ba truong (`app/api/errors.py`, ma loi o `app/core/errors.py`):

```json
{
  "code": "OUTLINE_TOO_LONG",
  "message": "Gói của bạn tạo tối đa 10 slide, dàn ý sau khi sửa vẫn vượt số đó.",
  "data": {"max_slides": 10}
}
```

- `code`: ten ma loi, on dinh, BE dung de phan nhanh.
- `message`: luon la chuoi tieng Viet doc duoc, BE dua thang cho nguoi dung.
- `data`: chi co khi loi kem so lieu (`max_slides`, `reason`, `errors` cua loi 422).

| HTTP | `code` |
|---|---|
| 400 | `INVALID_REQUEST`, `MISSING_INPUT`, `MISSING_FIELD`, `UNSUPPORTED_FILE`, `EMPTY_FILE`, `FILE_TOO_LARGE`, `UNREADABLE_FILE`, `INVALID_SPEC`, `SOURCE_NOT_READY`, `DECK_MISMATCH` |
| 404 / 405 | `NOT_FOUND` / `METHOD_NOT_ALLOWED` |
| 409 | `OUTLINE_TOO_LONG` (`data.max_slides`) |
| 410 | `OUTLINE_EXPIRED` |
| 422 | `VALIDATION_FAILED` (`data.errors`: `[{field, message}]`), `INVALID_OUTLINE`, `OUTLINE_REVISION_FAILED` |
| 429 | `REVISION_LIMIT_REACHED` |
| 500 | `INTERNAL_ERROR` (khong kem noi dung loi; chi tiet nam trong log) |

### Cancelled Response

```json
{
  "status": "cancelled",
  "progress": 0,
  "result": {
    "message": "Task cancelled by user"
  }
}
```

## 4. Output JSON Contract

FE nen render dua vao `result.deck.slides`.

### Deck Object

```json
{
  "title": "He thong bai do xe thong minh",
  "presentation_mode": "presentation",
  "learning_objectives": [],
  "slides": []
}
```

### Slide Object

```json
{
  "index": 0,
  "slide_id": "slide-001-a1b2c3d4e5f6",
  "title": "Toc do xu ly",
  "bullets": [
    "Toc do xu ly nhanh hon nho cam bien va xu ly tu dong."
  ],
  "notes": "Ghi chu thuyet trinh cho slide.",
  "pedagogical_role": null,
  "source_pages": [],
  "chart": null,
  "table": null,
  "image": null,
  "layout": "text_only",
  "primary_visual": null,
  "likely_multi_pptx_slides": false
}
```

| Field | Type | Description |
|---|---:|---|
| `index` | integer | Thu tu slide, bat dau tu `0`. |
| `slide_id` | string | Dinh danh on dinh cua slide. Khong doi khi chi sua text/visual; dung de gan table/chart/image dung slide. |
| `title` | string | Tieu de slide. |
| `bullets` | string[] | Noi dung chinh. |
| `notes` | string | Ghi chu/loi thuyet trinh. |
| `pedagogical_role` | string/null | Vai tro su pham khi `presentation_mode=lecture`: `learning_objectives`, `concept`, `worked_example`, `demonstration`, `practice`, `knowledge_check`, hoac `summary`. |
| `source_pages` | integer[] | Cac trang PDF ho tro noi dung slide; rong khi input khong co thong tin trang. |
| `chart` | object/null | Du lieu chart neu slide co chart. |
| `table` | object/null | Du lieu bang neu slide co table. |
| `image` | object/null | Thong tin anh neu slide co anh. |
| `layout` | string | Goi y layout: `text_only`, `text_image`, `text_chart`, `text_table`. |
| `primary_visual` | string/null | `image`, `chart`, `table`, hoac `null`. |
| `likely_multi_pptx_slides` | boolean | Goi y slide co the qua dai neu export PPTX. |

Quan trong:

- `layout = "text_table"` chi khi `table` co data that.
- `layout = "text_chart"` chi khi `chart` co data that.
- `layout = "text_image"` chi khi `image.url` hoac `image.path` ton tai.
- FE khong can tu doan bang/chart tu text.
- `slide_id` la khoa on dinh; `index` chi la thu tu hien tai va co the doi sau thao tac them/xoa/sap xep.
- `presentation_mode` va cac truong lecture la metadata tuy chon; FE cu co the bo qua ma khong anh huong render.

## 5. Table Object

```json
{
  "title": "So sanh phuong an quan ly bai do xe",
  "headers": ["Tieu chi", "Quan ly thu cong", "He thong thong minh"],
  "rows": [
    ["Toc do xu ly", "Cham, phu thuoc nhan vien", "Nhanh, tu dong"],
    ["Do chinh xac", "Thap, de sai sot", "Cao, du lieu thoi gian thuc"],
    ["Chi phi van hanh", "Cao", "Thap hon ve dai han"],
    ["Trai nghiem sinh vien", "Bat tien, cho doi", "Thuan tien, nhanh chong"]
  ]
}
```

FE render bang theo:

```txt
table.headers
table.rows
```

Neu `table = null`, slide khong co bang.

## 6. Chart Object

Chart co the la single-series hoac multi-series.

### Single-Series Example

```json
{
  "title": "Ty le su dung bai do xe theo quy",
  "chart_type": "line",
  "type": "line",
  "labels": ["Quy 1", "Quy 2", "Quy 3", "Quy 4"],
  "categories": ["Quy 1", "Quy 2", "Quy 3", "Quy 4"],
  "values": [0.45, 0.58, 0.72, 0.81],
  "unit": "percent",
  "is_percent": true
}
```

### Multi-Series Example

```json
{
  "title": "So sanh hieu suat",
  "chart_type": "bar",
  "type": "bar",
  "labels": ["A", "B", "C"],
  "categories": ["A", "B", "C"],
  "series": [
    {
      "name": "Nam 2025",
      "values": [10, 20, 30]
    },
    {
      "name": "Nam 2026",
      "values": [12, 24, 36]
    }
  ],
  "unit": "number",
  "is_percent": false
}
```

FE render chart theo thu tu uu tien:

1. Neu co `chart.series`, dung `chart.labels`/`chart.categories` + `series`.
2. Neu khong co `series`, dung `chart.labels`/`chart.categories` + `values`.
3. Loai chart lay tu `chart.chart_type` hoac `chart.type`.

## 7. Image Object

```json
{
  "path": "/app/outputs/images/task_2_external.jpg",
  "url": "/outputs/images/task_2_external.jpg",
  "mime": "image/jpeg"
}
```

FE nen dung:

```txt
image.url
```

Neu FE khac domain voi AI Service, ghep full URL:

```txt
{AI_SERVICE_BASE_URL}{image.url}
```

Vi du:

```txt
http://localhost:8000/outputs/images/task_2_external.jpg
```

## 8. Cancel Task

Huy task dang chay.

```txt
POST /api/cancel/{task_id}
```

Response:

```json
{
  "task_id": "95915ceb-eda2-4890-a954-efff6069c547",
  "status": "cancelled",
  "message": "Task cancellation requested"
}
```

Luu y: cancel la best-effort. Neu task dang goi model/image server ben ngoai, viec huy co the khong dung ngay lap tuc.

## 9. Integration Notes For Java BE

- Java BE chi can tich hop async task flow; FE khong goi cac endpoint nay.
- Khong goi truc tiep model/LLM/image server.
- Khong can tu tach table/chart/image tu text.
- Render theo `primary_visual` va object tuong ung:
  - `primary_visual = "table"`: render `table.headers` + `table.rows`.
  - `primary_visual = "chart"`: render `chart.labels/categories` + `chart.values/series`.
  - `primary_visual = "image"`: render `image.url`.
  - `primary_visual = null`: render text-only.
- `chart`, `table`, `image` co the la `null`; FE phai render tolerant.
- BE nen luu lai `task_id`, prompt goc, va `result.deck` sau khi completed.
- De sua deck, FE/BE gui `source_task_id` cua task completed gan nhat.
- Sau revise, nen dung `task_id` moi lam source cho lan revise tiep theo.
- Khi UI da biet slide dich, gui target field thay vi chi dua vao prompt:
  - Prompt tu nhien: `revision_scope=auto`, tuy chon `context_slide_number`.
  - Control khoa cung mot slide: `revision_scope=slide`, `slide_number=3`.
  - Control khoa cung nhieu slide: `revision_scope=slide`, `target_slide_numbers=1,4`.
  - Control khoa cung toan deck: `revision_scope=deck`.
- Sau completed, thay toan bo deck tren FE bang `result.deck`; khong merge delta o client.

## 10. Minimal FE Render Rule

Pseudo-code:

```ts
for (const slide of deck.slides) {
  renderTitle(slide.title)
  renderBullets(slide.bullets)

  if (slide.primary_visual === "table" && slide.table) {
    renderTable(slide.table.headers, slide.table.rows)
  } else if (slide.primary_visual === "chart" && slide.chart) {
    renderChart(slide.chart)
  } else if (slide.primary_visual === "image" && slide.image?.url) {
    renderImage(API_BASE_URL + slide.image.url)
  }

  renderNotes(slide.notes)
}
```

## 11. Adopt Slide Spec

Dang ky mot deck co san (mo tu file PPTX, hoac deck da sinh nhung task goc da het han trong Redis) thanh mot task `completed`, de co the goi revise tren deck do. Khong goi AI, slide duoc giu nguyen nhu gui len.

```txt
POST /api/adopt-slide-spec
Content-Type: multipart/form-data
```

| Field | Type | Required | Description |
|---|---:|---:|---|
| `spec` | string (JSON) | Yes | Deck hien tai, cung dang `result.deck`. |
| `title` | string | No | Tieu de deck. |
| `slide_theme` | string | No | Theme cua deck. |

Response:

```json
{ "task_id": "uuid", "status": "completed", "slide_count": 12 }
```

Dung `task_id` nay lam task nguon khi goi `POST /api/revise-slide-spec`.

## 12. Theme Brief

Cho AI de xuat phong cach template tu chu de bai trinh chieu. Ket qua la mot bo gia tri gioi han (khong phai CSS tu do) de phia goi dung thanh template. Goi dong bo, toi da khoang 30 giay.

```txt
POST /api/theme-brief
Content-Type: multipart/form-data
```

| Field | Type | Required | Description |
|---|---:|---:|---|
| `subject` | string | Yes | Chu de bai trinh chieu (it nhat 3 ky tu, toi da 1500). |

Response thanh cong:

```json
{
  "ok": true,
  "brief": { "hue": 215, "mood": "light", "saturation": "...", "typeface": "...", "decor": "...", "cover": "...", "accent": "...", "label": "..." }
}
```

Khi AI khong tra loi duoc: `{ "ok": false }` (phia goi dung template mac dinh).

## 13. Speaking Script

Kich ban thuyet trinh cho mot bo slide co san (khong lien quan sinh slide). AI doc yeu cau va noi dung slide de nhan ra bai giang (`lecture`) hay bai thuyet trinh (`presentation`) va chon giong phu hop. Cac buoc cham (generate, revise, translate) tra `task_id` va poll qua `GET /api/status/{task_id}` nhu tren.

| Method | Path | Body | Ket qua khi `completed` |
|---|---|---|---|
| `POST` | `/api/lecture-script/generate` | multipart: `file` (.pptx/.pdf, toi da 80MB), `prompt`, `first_video` (`"true"` neu file mo dau ca bo), `figures` (`"false"` de khong doc hinh) | `{ "script": {title, language, slide_count, duration_minutes, word_count, rows, missing, mode}, "slides": [...] }` |
| `POST` | `/api/lecture-script/revise` | JSON: `{ "slides": [...], "rows": [...], "prompt": "...", "filename": "...", "mode": "lecture" hoac "presentation" }` | Giong `generate` |
| `POST` | `/api/lecture-script/translate` | JSON: `{ "scripts": ["..."], "target": "en" hoac "vi", "title": "...", "note": "...", "mode": "lecture" hoac "presentation" }` | `{ "items": [{ "i": so thu tu, "text": "..." }], "failed": [...], "target": "en" }` |
| `POST` | `/api/lecture-script/export` | JSON: `{ "sheets": [{ "title", "sheet", "language", "duration_minutes", "rows" }] }` | Tra thang file `.xlsx` (khong qua task) |

Moi `row`: `{ "scene": "Slide 3", "slide": 3, "script": "loi thoai", "note": "ghi chu", "alt": "loi thoai ngon ngu con lai" }`.

## 14. API Summary

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/generate-slide-spec` | Tao deck JSON moi. |
| `POST` | `/api/revise-slide-spec` | Sua deck JSON da sinh. |
| `POST` | `/api/adopt-slide-spec` | Dang ky deck co san de sua bang AI. |
| `POST` | `/api/theme-brief` | De xuat phong cach template tu chu de. |
| `GET` | `/api/status/{task_id}` | Poll tien do va lay result. |
| `POST` | `/api/cancel/{task_id}` | Huy task dang chay. |
| `POST` | `/api/lecture-script/generate` | Viet kich ban thuyet trinh cho bo slide. |
| `POST` | `/api/lecture-script/revise` | Viet lai kich ban theo yeu cau. |
| `POST` | `/api/lecture-script/translate` | Dich loi thoai sang ngon ngu con lai. |
| `POST` | `/api/lecture-script/export` | Xuat kich ban ra Excel. |
| `GET` | `/outputs/images/...` | Lay file anh da sinh. |

`GET /` tra ve thong tin dich vu, dung de kiem tra tien trinh con song.
