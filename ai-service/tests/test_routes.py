"""Kiểm tra lớp HTTP: route nhận các đối tượng dùng chung qua dependency của FastAPI và chỉ giao việc cho service."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

import api.routes.generation as generation
from api.deps import get_queue
from main import create_app


class FakeQueue:
    redis_client = None

    def __init__(self):
        self.statuses = {}

    async def get_task_status(self, task_id):
        return self.statuses.get(task_id, {"status": "not_found"})

    async def update_task_status(self, task_id, status, progress=0, result=None):
        self.statuses[task_id] = {"status": status, "progress": progress, "result": result}

    async def cancel_task(self, task_id):
        return {"status": "cancelled"}


def client_with(queue):
    app = create_app()
    app.state.services = SimpleNamespace(queue=queue, file_processor=None)  # no Redis connection in tests
    app.dependency_overrides[get_queue] = lambda: queue
    return TestClient(app)


def test_status_and_cancel_read_the_injected_queue():
    queue = FakeQueue()
    queue.statuses["t1"] = {"status": "processing", "progress": 40}
    with client_with(queue) as client:
        assert client.get("/api/status/t1").json() == {"status": "processing", "progress": 40}
        assert client.post("/api/cancel/t1").json()["status"] == "cancelled"


def test_a_request_over_the_plan_limit_is_a_400_with_the_reason(monkeypatch):
    with client_with(FakeQueue()) as client:
        response = client.post("/api/generate-slide-spec", data={"text": "a", "plan": "free"})
    assert response.status_code == 400
    assert response.json()["detail"]


def test_generating_hands_one_task_to_the_runner(monkeypatch):
    submitted = []

    async def fake_submit(queue, task_id, task_data, run_in_background):
        submitted.append(task_data)
        return "in_process"

    monkeypatch.setattr(generation, "submit_task", fake_submit)
    with client_with(FakeQueue()) as client:
        response = client.post("/api/generate-slide-spec", data={
            "text": "Bài giảng về vòng lặp for và while trong Python cho sinh viên năm nhất, có ví dụ và bài tập",
            "plan": "pro", "generate_images": "false",
        })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "processing"
    assert len(submitted) == 1
    task = submitted[0]
    assert task["action"] == "generate_slide_spec" and task["generate_images"] == "false"
    assert "vòng lặp" in task["raw_content"]


def test_adopting_a_deck_registers_a_completed_task():
    queue = FakeQueue()
    spec = '{"slides": [{"title": "Bìa", "layout": "title", "bullets": []}, {"title": "Ý chính", "bullets": ["Một"]}]}'
    with client_with(queue) as client:
        response = client.post("/api/adopt-slide-spec", data={"spec": spec, "title": "Bài thử"})
    assert response.status_code == 200, response.text
    task_id = response.json()["task_id"]
    assert queue.statuses[task_id]["status"] == "completed"
    assert queue.statuses[task_id]["result"]["adopted"] is True


def test_an_invalid_current_spec_is_a_400_not_a_500():
    queue = FakeQueue()
    with client_with(queue) as client:
        response = client.post("/api/adopt-slide-spec", data={"spec": "{not json", "title": "x"})
    assert response.status_code == 400


def test_the_java_form_shapes_still_parse(monkeypatch):
    # Document Service sends image_limit as an empty part, sometimes a file, and mode/fast flags as text.
    submitted = []

    async def fake_submit(queue, task_id, task_data, run_in_background):
        submitted.append(task_data)
        return "worker"

    class Files:
        async def process_file(self, path):
            return "Nội dung tài liệu về hệ Mặt Trời. " * 40

    monkeypatch.setattr(generation, "submit_task", fake_submit)
    queue = FakeQueue()
    with client_with(queue) as client:
        client.app.state.services.file_processor = Files()
        from api.deps import get_file_processor
        client.app.dependency_overrides[get_file_processor] = lambda: Files()
        plain = client.post("/api/generate-slide-spec", data={
            "text": "Bài giảng về hệ Mặt Trời cho học sinh lớp 6, có hình minh họa và câu hỏi",
            "plan": "pro", "image_limit": "", "fast": "true", "mode": "lecture",
        })
        with_file = client.post(
            "/api/generate-slide-spec",
            data={"text": "Tóm tắt tài liệu cho lớp 6", "plan": "pro"},
            files={"file": ("bai.txt", "Hệ Mặt Trời".encode("utf-8"), "text/plain")},
        )
    assert plain.status_code == 200, plain.text
    assert set(plain.json()) == {"task_id", "status", "message", "check_status_url"}
    assert submitted[0]["mode"] == "lecture" and submitted[0]["fast"] is True
    assert with_file.status_code == 200, with_file.text
    assert submitted[1]["source_is_document"] is True


def test_status_keeps_every_field_the_queue_wrote():
    queue = FakeQueue()
    queue.statuses["t"] = {"status": "processing", "progress": 40, "result": {"preview": {"stage": "draft"}}, "extra": 1}
    with client_with(queue) as client:
        assert client.get("/api/status/t").json() == queue.statuses["t"]
        assert client.get("/api/status/none").json() == {"status": "not_found"}


def test_a_failed_theme_brief_is_ok_false_without_a_brief(monkeypatch):
    import api.routes.theme as theme

    async def no_brief(extractor, subject):
        return None

    monkeypatch.setattr(theme, "plan_theme_brief", no_brief)
    with client_with(FakeQueue()) as client:
        assert client.post("/api/theme-brief", data={"subject": "Lịch sử"}).json() == {"ok": False}


def test_the_revision_form_reaches_the_task(monkeypatch):
    import api.routes.revision as revision
    submitted = []

    async def fake_submit(queue, task_id, task_data, run_in_background):
        submitted.append(task_data)
        return "worker"

    monkeypatch.setattr(revision, "submit_task", fake_submit)
    queue = FakeQueue()
    queue.statuses["src"] = {"status": "completed", "result": {"mode": "json_spec", "deck": {"title": "T", "slides": [
        {"slide_id": "s1", "title": "Bìa", "layout": "intro", "bullets": ["x"]},
        {"slide_id": "s2", "title": "Ý chính", "layout": "text_only", "bullets": ["Một", "Hai"]},
    ]}}}
    with client_with(queue) as client:
        response = client.post("/api/revise-slide-spec", data={
            "source_task_id": "src", "revision_prompt": "Rút gọn slide 2", "plan": "pro",
            "revision_scope": "auto", "context_slide_number": "2", "image_limit": "",
        })
    assert response.status_code == 200, response.text
    body = response.json()
    assert {"task_id", "source_task_id", "revision_scope", "target_slide_indices", "status", "check_status_url"} <= set(body)
    assert submitted[0]["context_slide_number"] == 2 and submitted[0]["revision_prompt"] == "Rút gọn slide 2"


def test_the_api_docs_describe_what_each_endpoint_returns():
    with client_with(FakeQueue()) as client:
        paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/generate-slide-spec", "/api/revise-slide-spec", "/api/status/{task_id}", "/api/theme-brief"):
        method = "get" if "status" in path else "post"
        schema = paths[path][method]["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema.get("$ref"), path


def test_revising_an_outline_passes_the_request_and_the_plan_limit(monkeypatch):
    calls = []

    async def fake_revise(queue, extractor, task_id, outline, instruction, *, max_slides):
        calls.append((task_id, outline, instruction, max_slides))
        return {"outline": [{"source_index": 0, "title": "Bìa"}], "deck_title": "Bài"}

    monkeypatch.setattr(generation, "revise_outline_task", fake_revise)
    with client_with(FakeQueue()) as client:
        ok = client.post("/api/revise-outline", data={
            "outline_task_id": "t1", "instruction": "Thêm một slide bài tập", "outline": "[]", "plan": "free"})
        empty = client.post("/api/revise-outline", data={"outline_task_id": "t1", "instruction": " "})
    assert ok.status_code == 200 and ok.json()["deck_title"] == "Bài"
    assert calls[0][0] == "t1" and calls[0][2] == "Thêm một slide bài tập" and calls[0][3] > 0
    assert empty.status_code == 400


def test_revising_an_expired_outline_is_a_410(monkeypatch):
    async def expired(*args, **kwargs):
        raise LookupError("expired")

    monkeypatch.setattr(generation, "revise_outline_task", expired)
    with client_with(FakeQueue()) as client:
        response = client.post("/api/revise-outline", data={"outline_task_id": "gone", "instruction": "Thêm bài tập"})
    assert response.status_code == 410


def test_revising_too_often_or_past_the_slide_limit_has_its_own_status(monkeypatch):
    from services.deck.outline_revision import OutlineTooLong, RevisionLimitReached

    async def limited(*args, **kwargs):
        raise RevisionLimitReached()

    async def too_long(*args, **kwargs):
        raise OutlineTooLong(10)

    with client_with(FakeQueue()) as client:
        monkeypatch.setattr(generation, "revise_outline_task", limited)
        limit = client.post("/api/revise-outline", data={"outline_task_id": "t1", "instruction": "Thêm bài tập"})
        monkeypatch.setattr(generation, "revise_outline_task", too_long)
        long = client.post("/api/revise-outline", data={"outline_task_id": "t1", "instruction": "Thêm bài tập"})
    assert limit.status_code == 429
    assert long.status_code == 409 and long.json()["detail"]["max_slides"] == 10
