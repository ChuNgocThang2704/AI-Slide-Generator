"""Kiểm tra tìm đoạn tài liệu: chia phần cho DOCX, trích đều cả tài liệu, dùng chung một mô hình nhúng, BM25."""

import asyncio
import unittest
from unittest.mock import patch

from services.content.extractor import ContentExtractor
from services.source.retrieval import HybridSourceRetriever, RetrievalResult


def _source(*pages):
    return "\n".join(
        f"[[SOURCE_PAGE:{number}]]\n{text}"
        for number, text in pages
    )


class SourceRetrievalTests(unittest.TestCase):
    def test_bm25_finds_exact_technical_evidence(self):
        source = _source(
            (1, "Cloud infrastructure deployment and network operations."),
            (2, "Fruitful functions return a computed value to the caller."),
            (3, "Local variables exist only during a function call."),
        )
        result = HybridSourceRetriever(
            model_name="unused",
            semantic_enabled=False,
        ).retrieve(source, "fruitful functions return value", max_pages=2)

        self.assertEqual(result.pages[0], 2)
        self.assertEqual(result.method, "bm25")
        self.assertGreaterEqual(result.confidence, 0.6)

    def test_embedding_handles_cross_language_request(self):
        source = _source(
            (1, "Cloud infrastructure deployment."),
            (2, "A function can return a computed value."),
            (3, "Local variables and function parameters."),
        )

        vectors = {
            "Chi trinh bay ham tra ve ket qua.": [1.0, 0.0],
            "Cloud infrastructure deployment.": [0.0, 1.0],
            "A function can return a computed value.": [0.98, 0.02],
            "Local variables and function parameters.": [0.2, 0.8],
        }

        def fake_embedder(texts):
            return [vectors[text] for text in texts]

        result = HybridSourceRetriever(
            model_name="unused",
            semantic_enabled=True,
            embedder=fake_embedder,
        ).retrieve(source, "Chi trinh bay ham tra ve ket qua.", max_pages=2)

        self.assertEqual(result.pages[0], 2)
        self.assertEqual(result.method, "hybrid")
        self.assertGreaterEqual(result.confidence, 0.6)

    def test_empty_query_returns_no_selection(self):
        result = HybridSourceRetriever(
            model_name="unused",
            semantic_enabled=False,
        ).retrieve(_source((1, "Some content.")), "")
        self.assertEqual(result.pages, [])
        self.assertEqual(result.method, "none")

    def test_llm_reranks_hybrid_candidates_before_materializing_source(self):
        source = _source(
            (1, "Assignment statements and interactive mode. " * 80),
            (3, "Script mode and expression evaluation. " * 80),
            (7, "General function composition. " * 80),
            (15, "Parameters are local variables inside a function. " * 80),
            (16, "Fruitful functions return results; void functions do not. " * 80),
        )
        extractor = ContentExtractor()
        extractor.gemini_available = True  # a model to ask; the call itself is replaced below
        seen_prompt = {}

        async def fake_completion(messages, **kwargs):
            seen_prompt["text"] = messages[-1]["content"]
            return '{"pages":[15,16],"confidence":0.94,"reason":"both requested concepts"}'

        extractor._llm_completion_plain_text = fake_completion
        retrieval = RetrievalResult([3, 7, 15, 16], 0.81, "hybrid")
        with patch(
            "services.content.extractor.retrieve_source_pages",
            return_value=retrieval,
        ):
            excerpt = asyncio.run(
                extractor._focus_document_scope(
                    source,
                    "Explain fruitful functions and variable scope.",
                    max_chars=900,
                )
            )

        # The AI sees the whole document's overview (so a wrong search cannot hide the right pages) and the search's
        # pages as hints.
        self.assertIn("PAGE 1:", seen_prompt["text"])
        self.assertIn("PAGE 15:", seen_prompt["text"])
        self.assertIn("(hints only): 3, 7, 15, 16", seen_prompt["text"])
        self.assertIn("Parameters are local", excerpt)
        self.assertIn("Fruitful functions", excerpt)
        self.assertNotIn("Script mode", excerpt)


if __name__ == "__main__":
    unittest.main()


def test_a_document_without_pages_gets_sections_the_retriever_can_rank():
    from services.deck.lecture_mode import has_source_pages, with_section_markers, without_section_markers
    from services.source.retrieval import _chunk_pages

    paragraphs = [f"Đoạn {n}: " + ("mạng máy tính " * 60) for n in range(12)] + ["Bảo mật: mã hoá và phân quyền truy cập."]
    text = "\n\n".join(paragraphs)
    assert not has_source_pages(text) and _chunk_pages(text) == []  # before: nothing for the retriever to rank
    marked = with_section_markers(text, words_per_section=400)
    assert has_source_pages(marked)
    assert len(_chunk_pages(marked)) >= 4
    # sections end at paragraph boundaries and nothing is lost when the markers are taken out again
    assert without_section_markers(marked).split() == text.split()


def test_a_whole_document_excerpt_keeps_every_part_and_fits_the_budget():
    from services.deck.lecture_mode import excerpt_across_document, with_section_markers

    parts = [f"Phần {n}. " + ("Câu nội dung của phần này. " * 120) for n in range(1, 21)] + ["Kết luận: chiến tranh để lại hậu quả nặng nề."]
    source = with_section_markers("\n\n".join(parts), words_per_section=400)
    excerpt = excerpt_across_document(source, max_chars=12000)
    assert len(excerpt) <= 12000
    assert all(f"Phần {n}." in excerpt for n in range(1, 21))
    assert "hậu quả nặng nề" in excerpt  # the end of the document is not cut off


def test_decks_starting_together_share_one_loaded_embedding_model(monkeypatch):
    import threading
    import time
    import fastembed
    from services.source import retrieval

    loads = []

    class SlowModel:
        def __init__(self, model_name, cache_dir=None):
            loads.append(model_name)
            time.sleep(0.05)

    monkeypatch.setattr(fastembed, "TextEmbedding", SlowModel)
    monkeypatch.setattr(retrieval, "_LOADED_MODELS", {})
    threads = [threading.Thread(target=retrieval._load_fastembed_model, args=("some/model",)) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert loads == ["some/model"]
