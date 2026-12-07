"""Kiểm tra công cụ chạy bộ đề gửi đúng dữ liệu (lời nhắn dạng form, tài liệu tải lên dạng file DOCX)."""

import io

from docx import Document

from benchmarks.run_live_case import _submission_payload


def test_prompt_payload_is_form_encoded():
    payload, content_type = _submission_payload({
        "mode": "prompt", "target_slides": 8, "input": "Giới thiệu AI",
    })
    assert content_type == "application/x-www-form-urlencoded"
    assert b"slide_count=8" in payload
    assert b"generate_images=false" in payload


def test_document_payload_uploads_the_text_as_a_docx_file():
    payload, content_type = _submission_payload({
        "mode": "document", "target_slides": 7, "input": "Doanh thu 12,5 tỷ",
    })
    boundary = content_type.split("boundary=", 1)[1]
    assert content_type.startswith("multipart/form-data; boundary=")
    assert b'name="file"; filename="fixture.docx"' in payload
    assert b'name="text"' in payload
    upload = payload.split(b"fixture.docx", 1)[1]
    upload = upload[upload.index(b"PK"):upload.rindex(f"--{boundary}--".encode()) - 2]
    assert [p.text for p in Document(io.BytesIO(upload)).paragraphs] == ["Doanh thu 12,5 tỷ"]
    assert f"--{boundary}--\r\n".encode() in payload
