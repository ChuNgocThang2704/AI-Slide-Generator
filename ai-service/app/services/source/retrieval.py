"""Tìm đoạn tài liệu liên quan cho từng slide trong tài liệu dài: kết hợp BM25 (từ khoá) với vector của mô hình
nhúng đa ngôn ngữ BGE-M3, gộp bằng RRF.

Phần này tách riêng khỏi quy trình sinh slide: nếu tìm kiếm lỗi (thiếu mô hình, hết bộ nhớ) thì bỏ qua và để các
cách dự phòng sẵn có (AI chọn trang, cắt theo từ khoá) làm tiếp.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, List, Optional, Sequence

from core.config import SOURCE_EMBEDDING_BATCH, SOURCE_EMBEDDING_CACHE_DIR


_PAGE_RE = re.compile(r"\[\[SOURCE_PAGE:\s*(\d+)\s*\]\]", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[\w]+", re.UNICODE)
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "of", "on", "or", "that", "the", "this", "to", "with",
    "cac", "cho", "cua", "duoc", "la", "mot", "nhung", "slide", "tao",
    "theo", "trinh", "tu", "va", "ve",
}


@dataclass(frozen=True)
class SourceChunk:
    """Một đoạn văn bản của tài liệu và trang chứa nó."""
    page: int
    text: str


@dataclass(frozen=True)
class RetrievalResult:
    """Kết quả tìm trang: danh sách trang, độ tin cậy và phương pháp đã dùng."""
    pages: List[int]
    confidence: float
    method: str


def _fold(text: str) -> str:
    """Bỏ dấu và viết thường để so khớp chữ."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).lower()


def _tokens(text: str) -> List[str]:
    """Tách chữ thành các từ có nghĩa (bỏ từ nối, số và từ một chữ cái)."""
    return [
        token
        for token in _TOKEN_RE.findall(_fold(text))
        if len(token) > 1 and token not in _STOPWORDS and not token.isdigit()
    ]


def _split_pages(source_text: str) -> List[tuple[int, str]]:
    """Tách văn bản nguồn thành các trang theo dấu [[SOURCE_PAGE:n]]."""
    source = str(source_text or "")
    matches = list(_PAGE_RE.finditer(source))
    pages: List[tuple[int, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
        text = source[start:end].strip()
        if text:
            pages.append((int(match.group(1)), text))
    return pages


def _chunk_pages(
    source_text: str,
    *,
    target_words: int = 360,
    overlap_words: int = 60,
) -> List[SourceChunk]:
    """Cắt mỗi trang thành các đoạn có chung một phần với đoạn trước, để không mất ý nằm ở chỗ nối."""
    chunks: List[SourceChunk] = []
    step = max(1, target_words - overlap_words)
    for page, page_text in _split_pages(source_text):
        words = re.findall(r"\S+", page_text)
        if not words:
            continue
        for start in range(0, len(words), step):
            part = words[start:start + target_words]
            if not part:
                break
            chunks.append(SourceChunk(page=page, text=" ".join(part)))
            if start + target_words >= len(words):
                break
    return chunks


def _bm25_scores(query: str, chunks: Sequence[SourceChunk]) -> List[float]:
    """Chấm độ khớp từ khoá (BM25) giữa câu hỏi và từng đoạn."""
    documents = [_tokens(chunk.text) for chunk in chunks]
    query_tokens = _tokens(query)
    if not documents or not query_tokens:
        return [0.0] * len(chunks)
    lengths = [len(document) for document in documents]
    avg_length = sum(lengths) / max(1, len(lengths))
    frequencies = Counter(token for document in documents for token in set(document))
    scores: List[float] = []
    k1, b = 1.5, 0.75
    for document, length in zip(documents, lengths):
        counts = Counter(document)
        score = 0.0
        for token in query_tokens:
            frequency = counts.get(token, 0)
            if not frequency:
                continue
            doc_frequency = frequencies.get(token, 0)
            idf = math.log(1.0 + (len(documents) - doc_frequency + 0.5) / (doc_frequency + 0.5))
            denominator = frequency + k1 * (1.0 - b + b * length / max(1.0, avg_length))
            score += idf * frequency * (k1 + 1.0) / denominator
        scores.append(score)
    return scores


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    """Độ giống nhau (cosine) giữa hai vector."""
    dot = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    return dot / (left_norm * right_norm) if left_norm and right_norm else 0.0


_MODEL_LOCK = threading.Lock()

# Models fastembed does not ship, loaded from an ONNX export: name -> (Hugging Face repo, ONNX file, vector size).
# BGE-M3 reads up to 8192 tokens, so a whole 360-word chunk counts, where MiniLM stopped at 128 tokens. The int8 export
# is about 570 MB, runs about 1.5 times faster on CPU than the full-precision one and scores pairs almost the same.
_ONNX_MODELS = {
    "BAAI/bge-m3": ("Xenova/bge-m3", "onnx/model_int8.onnx", 1024),
}
# Texts per inference batch. A large model on long chunks takes a lot of memory per batch; fastembed's default of 256
# ran a 4 GB container out of memory on one long document.
_EMBED_BATCH = SOURCE_EMBEDDING_BATCH


def _register_onnx_model(model_name: str) -> str:
    """Tên để nạp mô hình: mô hình ngoài danh sách của fastembed được đăng ký từ bản ONNX trước."""
    if model_name not in _ONNX_MODELS:
        return model_name
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    repo, model_file, dim = _ONNX_MODELS[model_name]
    if not any(getattr(item, "model", None) == repo or (isinstance(item, dict) and item.get("model") == repo)
               for item in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(
            model=repo, pooling=PoolingType.CLS, normalization=True,
            sources=ModelSource(hf=repo), dim=dim, model_file=model_file,
        )
    return repo


_LOADED_MODELS: dict = {}
# One embedding run at a time: the worker writes up to three decks at once, and several long documents embedded
# together by a large model can pass the container's memory limit. ONNX already uses every CPU core for one run.
_EMBED_LOCK = threading.Lock()


def _load_fastembed_model(model_name: str) -> Any:
    """Nạp mô hình nhúng chữ (chạy trên máy, chỉ suy luận) đúng một lần cho cả tiến trình.

    Kiểm tra và nạp nằm trong cùng một khoá: với lru_cache, ba bài bắt đầu cùng lúc từng nạp ba bản BGE-M3 (mỗi bản
    khoảng 1,5 GB) và làm worker hết bộ nhớ.
    """
    from fastembed import TextEmbedding

    with _MODEL_LOCK:
        if model_name not in _LOADED_MODELS:
            _LOADED_MODELS[model_name] = TextEmbedding(
                model_name=_register_onnx_model(model_name), cache_dir=SOURCE_EMBEDDING_CACHE_DIR,
            )
        return _LOADED_MODELS[model_name]


def _default_embedder(model_name: str) -> Callable[[Sequence[str]], List[Sequence[float]]]:
    """Hàm nhúng chữ mặc định dùng mô hình đã nạp."""
    model = _load_fastembed_model(model_name)

    def embed(texts: Sequence[str]) -> List[Sequence[float]]:
        """Nhúng một danh sách đoạn chữ thành các vector."""
        with _EMBED_LOCK:
            return list(model.embed(list(texts), batch_size=_EMBED_BATCH))

    return embed


def embed_texts(
    texts: Sequence[str],
    *,
    model_name: str,
    embedder: Optional[Callable[[Sequence[str]], Sequence[Sequence[float]]]] = None,
) -> List[Sequence[float]]:
    """Cửa chung để nhúng chữ, dùng cho cả tìm trang liên quan lẫn kiểm tra trùng nội dung."""
    values = [str(text or "") for text in texts]
    if not values:
        return []
    provider = embedder or _default_embedder(model_name)
    inputs = [f"passage: {value}" for value in values] if "e5" in model_name.lower() and embedder is None else values
    return list(provider(inputs))


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Độ giống nhau (cosine) giữa hai vector."""
    return _cosine(left, right)


def same_content_similarity(model_name: str) -> float:
    """Độ giống từ đó hai slide coi như cùng nội dung mà không cần hỏi AI.

    Mỗi mô hình có thang điểm riêng. Ngưỡng được chọn trên các bài đã chấm sao cho gần như không cặp slide khác nội
    dung nào vượt qua: MiniLM 0,92, BGE-M3 0,88 (0/2610 cặp khác nội dung vượt).
    """
    return 0.88 if "bge-m3" in str(model_name or "").lower() else 0.92


# Most chunks given to the embedding model per search. The model runs on the worker's CPU at roughly one chunk per
# second or slower, so embedding a whole textbook (621 chunks for the 406-page physics book) took more than 15 minutes and
# held the CPU every other deck needed. The candidates are the best keyword matches plus an even sample of the rest,
# so a page that matches the request only in meaning, not in words, can still be found.
_SEMANTIC_CANDIDATES = 96
_KEYWORD_SHARE = 2 / 3


def _semantic_candidates(bm25: Sequence[float], limit: int = _SEMANTIC_CANDIDATES) -> List[int]:
    """Chỉ số các đoạn đưa vào mô hình nhúng: tất cả khi tài liệu ngắn; còn lại là các đoạn khớp từ khoá nhất cộng
    một mẫu rải đều toàn tài liệu, theo thứ tự trong tài liệu."""
    total = len(bm25)
    if total <= limit:
        return list(range(total))
    keyword = [index for index in sorted(range(total), key=lambda i: bm25[i], reverse=True) if bm25[index] > 0]
    chosen = set(keyword[: int(limit * _KEYWORD_SHARE)])
    rest = [index for index in range(total) if index not in chosen]
    room = limit - len(chosen)
    if room > 0 and rest:
        step = len(rest) / room
        chosen.update(rest[int(position * step)] for position in range(min(room, len(rest))))
    return sorted(chosen)


class HybridSourceRetriever:
    """Tìm các trang tài liệu liên quan tới yêu cầu bằng BM25 kết hợp vector nhúng (gộp thứ hạng bằng RRF)."""
    def __init__(
        self,
        *,
        model_name: str,
        semantic_enabled: bool = True,
        embedder: Optional[Callable[[Sequence[str]], Sequence[Sequence[float]]]] = None,
    ) -> None:
        """Tạo bộ tìm trang kết hợp từ khoá và nghĩa; có thể tắt phần nghĩa."""
        self.model_name = model_name
        self.semantic_enabled = semantic_enabled
        self.embedder = embedder

    def retrieve(
        self,
        source_text: str,
        query: str,
        *,
        max_pages: int = 8,
    ) -> RetrievalResult:
        """Tìm các trang liên quan nhất tới câu hỏi bằng cách kết hợp điểm từ khoá và điểm nghĩa. Trả về các trang, độ tin cậy và cách tìm."""
        chunks = _chunk_pages(source_text)
        if not chunks or not str(query or "").strip():
            return RetrievalResult([], 0.0, "none")

        bm25 = _bm25_scores(query, chunks)
        semantic: Optional[List[float]] = None
        if self.semantic_enabled:
            try:
                embed = self.embedder or _default_embedder(self.model_name)
                candidates = _semantic_candidates(bm25)
                if "e5" in self.model_name.lower() and self.embedder is None:
                    embedding_inputs = [f"query: {query}"] + [
                        f"passage: {chunks[index].text}" for index in candidates
                    ]
                else:
                    embedding_inputs = [query] + [chunks[index].text for index in candidates]
                vectors = list(embed(embedding_inputs))
                if len(vectors) == len(candidates) + 1:
                    # Chunks outside the candidates get no semantic score (0): they still rank by BM25.
                    semantic = [0.0] * len(chunks)
                    for index, vector in zip(candidates, vectors[1:]):
                        semantic[index] = _cosine(vectors[0], vector)
                    if len(candidates) < len(chunks):
                        print(f"[source_retrieval] embedded {len(candidates)} of {len(chunks)} chunks")
            except Exception as exc:
                print(f"[source_retrieval] embedding unavailable; BM25 only: {exc}")

        ranks: defaultdict[int, float] = defaultdict(float)
        for position, index in enumerate(sorted(range(len(chunks)), key=lambda i: bm25[i], reverse=True)):
            if bm25[index] <= 0:
                break
            ranks[index] += 0.45 / (60 + position)
        if semantic is not None:
            for position, index in enumerate(
                sorted(range(len(chunks)), key=lambda i: semantic[i], reverse=True)
            ):
                if semantic[index] <= 0:
                    break
                ranks[index] += 0.55 / (60 + position)

        if not ranks:
            return RetrievalResult([], 0.0, "none")

        ordered = sorted(ranks, key=lambda index: ranks[index], reverse=True)
        page_scores: defaultdict[int, float] = defaultdict(float)
        for index in ordered[: max(12, max_pages * 3)]:
            page_scores[chunks[index].page] = max(page_scores[chunks[index].page], ranks[index])
        pages = [
            page
            for page, _score in sorted(page_scores.items(), key=lambda item: (-item[1], item[0]))[:max_pages]
        ]

        top = ranks[ordered[0]]
        runner_up = ranks[ordered[1]] if len(ordered) > 1 else 0.0
        separation = max(0.0, min(1.0, (top - runner_up) / max(top, 1e-9)))
        lexical_signal = min(1.0, max(bm25) / 4.0)
        semantic_signal = 0.0
        if semantic is not None and len(semantic) > 1:
            # E5 cosine values are often all high. Relevance is trustworthy only
            # when the query separates the best chunks from the rest.
            ordered_semantic = sorted((value for value in semantic if value), reverse=True) or [0.0]
            baseline = ordered_semantic[min(len(ordered_semantic) - 1, max(1, len(ordered_semantic) // 2))]
            semantic_spread = ordered_semantic[0] - baseline
            semantic_signal = max(0.0, min(1.0, (semantic_spread - 0.015) / 0.08))
        evidence = max(lexical_signal, semantic_signal)
        confidence = min(0.98, 0.35 + 0.25 * separation + 0.40 * evidence)
        method = "hybrid" if semantic is not None else "bm25"
        return RetrievalResult(pages, round(confidence, 4), method)


@lru_cache(maxsize=32)
def _cached_retrieve(
    source_digest: str,
    source_text: str,
    query: str,
    model_name: str,
    semantic_enabled: bool,
    max_pages: int,
) -> RetrievalResult:
    """Tìm trang có nhớ kết quả theo nội dung nguồn, để cùng tài liệu không phải làm lại."""
    del source_digest
    return HybridSourceRetriever(
        model_name=model_name,
        semantic_enabled=semantic_enabled,
    ).retrieve(source_text, query, max_pages=max_pages)


def retrieve_source_pages(
    source_text: str,
    query: str,
    *,
    model_name: str,
    semantic_enabled: bool = True,
    max_pages: int = 8,
) -> RetrievalResult:
    """Tìm các trang nguồn liên quan tới một câu hỏi (có nhớ kết quả)."""
    digest = hashlib.sha256(str(source_text or "").encode("utf-8", errors="ignore")).hexdigest()
    return _cached_retrieve(
        digest,
        str(source_text or ""),
        str(query or ""),
        model_name,
        semantic_enabled,
        max_pages,
    )
