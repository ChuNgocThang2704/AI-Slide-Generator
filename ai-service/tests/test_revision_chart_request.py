"""Lời nhắn sửa bài xin thêm biểu đồ (hay bảng): slide đó nhận biểu đồ, không bị thao tác "làm lại ảnh" đi kèm ghi đè."""


from services.revision.revise_deck import RevisionJob


def _job(prompt):
    slides = [
        {"title": "Bìa", "layout": "intro", "bullets": []},
        {"title": "Điểm trung bình các lớp", "layout": "text_only", "bullets": ["10A1: 7,8", "10A2: 7,1", "10A3: 6,4"]},
        {"title": "Nhận xét", "layout": "text_image", "bullets": ["10A1 cao nhất"], "image_url": "x.png"},
        {"title": "Kết luận", "layout": "thankyou", "bullets": []},
    ]
    job = RevisionJob(task_id="t", previous={"slides": slides}, prompt=prompt, slide_theme=None, want_images=True,
                      image_limit=4, plan="pro", should_stop=None, selected=[], context_slide_number=None,
                      extractor=None, user_authored=False)
    job.revised = {"slides": [dict(s) for s in slides]}
    return job


def test_a_requested_chart_is_not_replaced_by_an_image():
    job = _job("Thêm biểu đồ cột so sánh điểm trung bình các lớp vào slide có số liệu điểm.")
    # What the planner returns for this request: a chart for slide 2 and, alongside it, "regenerate_image".
    job.visual_requests = {1: "chart"}
    job.targets = [1]
    job.wants_image = True
    job.mark_image_targets()
    assert job.image_targets == []
    assert job.wants_image is False


def test_other_slides_asked_for_new_images_still_get_them():
    job = _job("Thêm biểu đồ cho slide 2 và làm lại ảnh slide 3.")
    job.visual_requests = {1: "chart", 2: "image"}
    job.targets = [1, 2]
    job.wants_image = True
    job.mark_image_targets()
    assert job.image_targets == [2]
    assert job.wants_image is True
