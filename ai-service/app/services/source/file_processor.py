"""Xử lý file: docx, pdf"""
from pathlib import Path
from services.source.docx_reader import read_docx
from typing import Union
import re
import asyncio
import logging

try:
    import fitz  # PyMuPDF
    _FITZ_AVAILABLE = True
except ImportError:
    _FITZ_AVAILABLE = False

logger = logging.getLogger(__name__)

class FileProcessor:
    """Xử lý các loại file input"""

    def _clean_extracted_text(self, text: str) -> str:
        """
        Clean common DOCX/PDF extraction artifacts và normalize text.
        - Gộp các dòng ngắn thành paragraph
        - Chỉ giữ line break khi thực sự cần thiết (paragraph break)
        """
        if not text:
            return ""
        
        # Normalize line breaks
        t = text.replace("\u00a0", " ")  # NBSP
        t = t.replace("_x000D_", " ")
        t = t.replace("\\r", " ")
        t = t.replace("\r\n", "\n").replace("\r", "\n")
        # Pieces of tall brackets and braces (⎡ ⎢ ⎣ ⎤ ⎥ ⎦ ⎧ ⎨ ⎩ ...): a PDF draws a matrix's brackets from them, one
        # per line and apart from the numbers, so they carry nothing and were copied into a table as "⎡⎣⎢2 3 0⎤⎦⎥".
        t = re.sub(r"[\u239b-\u23ad]+", " ", t)
        
        # Split into lines (giữ cả dòng rỗng để nhận biết ngắt đoạn thật)
        lines = [ln.strip() for ln in t.split("\n")]

        def is_heading_line(line: str) -> bool:
            """Dòng trông như tiêu đề (ngắn, không kết thúc bằng dấu câu)."""
            if not line:
                return False
            words = line.split()
            return bool(
                re.match(r"^(CHƯƠNG|Chương|PHẦN|Phần|MỤC|Mục)\s+", line)
                or (
                    re.match(r"^(\d+(\.\d+)*[\.)]?\s+).+", line)
                    and len(line) <= 100
                    and len(words) <= 16
                )
                or re.match(r"^(Slide|Silde)\s+\d+\s*[:\-–]", line, re.IGNORECASE)
                or (line.isupper() and 4 <= len(line) <= 70)
                or (
                    line.endswith(":")
                    and len(line) <= 70
                    and len(words) <= 10
                    and line[:1].isupper()
                    and not re.search(r"[,\.!\?]", line[:-1])
                )
            )

        def is_bullet_line(line: str) -> bool:
            """Dòng bắt đầu bằng ký hiệu gạch đầu dòng hoặc số thứ tự."""
            return bool(re.match(r"^(\-|\*|•|\u2022|\+|\d+[\.)])\s+", line))

        paragraphs = []
        current_para = []
        current_kind = "text"  # text | bullet | heading

        def flush_current():
            """Chốt đoạn đang gom thành một đoạn văn."""
            nonlocal current_para, current_kind
            if current_para:
                paragraphs.append(" ".join(current_para).strip())
            current_para = []
            current_kind = "text"

        for line in lines:
            if not line:
                flush_current()
                continue

            if is_heading_line(line):
                flush_current()
                paragraphs.append(line)
                current_kind = "heading"
                continue

            if is_bullet_line(line):
                flush_current()
                current_para = [line]
                current_kind = "bullet"
                continue

            # Dòng thường: gộp với paragraph hiện tại để tránh vỡ câu do PDF wrap
            if not current_para:
                current_para = [line]
                current_kind = "text"
            else:
                # Nếu đang trong bullet thì coi đây là phần tiếp nối bullet
                current_para.append(line)

        flush_current()

        # Merge các đoạn mở đầu bằng liên từ/chữ thường với đoạn trước để tránh cụt ý
        merged = []
        continuation_prefix = ("và ", "hoặc ", "nhưng ", "tuy ", "sau đó", "đồng thời", "từ đó")
        for para in paragraphs:
            p = (para or "").strip()
            if not p:
                continue
            p_lower = p.lower()
            prev = merged[-1] if merged else ""
            prev_ends_sentence = bool(re.search(r"[\.!\?:]$", prev.strip()))
            is_structured_line = bool(is_heading_line(p) or is_bullet_line(p))
            should_merge = bool(merged) and (
                p[:1].islower()
                or any(p_lower.startswith(pref) for pref in continuation_prefix)
                or (not prev_ends_sentence and not is_structured_line)
            )
            if should_merge:
                merged[-1] = f"{merged[-1]} {p}".strip()
            else:
                merged.append(p)

        paragraphs = merged
        
        # Join paragraphs với double newline (paragraph break)
        result = "\n\n".join(paragraphs)
        
        # Clean up spaces
        result = re.sub(r" +", " ", result)  # Multiple spaces -> single space
        result = re.sub(r"\n{3,}", "\n\n", result)  # Multiple newlines -> double
        
        return result.strip()
    
    async def process_file(self, file_path: Union[str, Path]) -> str:
        """Đọc và trích xuất text từ file"""
        file_path = Path(file_path)
        
        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        
        extension = file_path.suffix.lower()
        
        if extension == ".docx":
            return await self._process_docx(file_path)
        elif extension == ".pdf":
            return await self._process_pdf(file_path)
        else:
            raise ValueError(f"Unsupported file type: {extension}")
    
    def _extract_docx_text(self, file_path: Path) -> str:
        """Đọc nội dung DOCX theo đúng thứ tự (đoạn, bảng, công thức thành LaTeX) — xem `docx_reader`."""
        return read_docx(file_path)

    async def _process_docx(self, file_path: Path) -> str:
        """Xử lý file DOCX. Đoạn văn của Word đã là đoạn thật nên không gộp dòng kiểu PDF (bước đó làm dính tiêu đề
        vào đoạn sau, dồn các mục danh sách và các hàng bảng thành một dòng)."""
        return await asyncio.to_thread(self._extract_docx_text, file_path)

    def _validate_extraction_quality(self, text: str) -> bool:
        """Phát hiện text bị nối liền do PDF extract lỗi (ví dụ: 'MỤCLỤC2LỜICẢMƠN3').

        Trả về False nếu tỷ lệ 'từ dài bất thường' vượt ngưỡng 15%.
        """
        words = text.split()
        if not words:
            return False
        # Từ > 25 ký tự và không phải URL → bất thường
        long_word_count = sum(
            1 for w in words
            if len(w) > 25 and not w.startswith(("http", "www", "ftp"))
        )
        ratio = long_word_count / max(1, len(words))
        if ratio > 0.15:
            logger.warning(
                "[pdf_extract] %.0f%% abnormal long words detected — "
                "PDF may have lost whitespace (e.g. pdfplumber layout bug). "
                "Consider a text-layer PDF or DOCX.",
                ratio * 100,
            )
            return False
        return True

    def _extract_pdf_text_fitz(self, file_path: Path) -> str:
        """Dùng PyMuPDF (fitz) — giữ đúng khoảng trắng và cấu trúc dòng."""
        doc = fitz.open(str(file_path))
        pages: list[str] = []
        for page_number, page in enumerate(doc, start=1):
            # "text" mode + preserve_whitespace giữ đúng layout
            text = page.get_text("text")  # type: ignore[arg-type]
            if text and text.strip():
                pages.append(f"[[SOURCE_PAGE:{page_number}]]\n{text}")
        doc.close()
        return "\n\n".join(pages)

    def _extract_pdf_text_plumber(self, file_path: Path) -> str:
        """Fallback: dùng pdfplumber khi fitz không available."""
        import pdfplumber  # lazy import
        text_content: list[str] = []
        with pdfplumber.open(file_path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                text = page.extract_text(x_tolerance=2, y_tolerance=3)
                if text:
                    text_content.append(f"[[SOURCE_PAGE:{page_number}]]\n{text}")
        return "\n\n".join(text_content)

    def _extract_pdf_text(self, file_path: Path) -> str:
        """Đọc text PDF theo luồng sync — ưu tiên fitz, fallback pdfplumber."""
        if _FITZ_AVAILABLE:
            return self._extract_pdf_text_fitz(file_path)
        return self._extract_pdf_text_plumber(file_path)

    async def _process_pdf(self, file_path: Path) -> str:
        """Xử lý file PDF với validate chất lượng extract."""
        raw_text = await asyncio.to_thread(self._extract_pdf_text, file_path)
        cleaned = self._clean_extracted_text(raw_text)
        if len(cleaned.strip()) < 100:
            raise ValueError(
                "PDF này có vẻ là file scan hoặc không có text layer nên không trích xuất được nội dung. "
                "Vui lòng dùng PDF có text layer hoặc DOCX."
            )
        # Validate chất lượng — cảnh báo nhưng không chặn (vẫn trả về để pipeline cố gắng xử lý)
        self._validate_extraction_quality(cleaned)
        return cleaned
