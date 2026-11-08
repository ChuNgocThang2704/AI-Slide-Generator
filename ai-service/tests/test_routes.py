"""Kiểm tra lớp HTTP: route nhận các đối tượng dùng chung qua dependency của FastAPI và chỉ giao việc cho service."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

import routes.generation as generation
from dependencies import get_queue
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
