"""Chạy một đoạn Python ngắn do AI viết để tính kết quả của một bài toán, trong môi trường cách ly.

Mô hình ngôn ngữ đoán chữ chứ không tính: phép tính nhiều bước (trung bình, lũy thừa rồi lấy dư, cộng nhị phân) nó có
thể sai hoặc bỏ trống kết quả. Nên kết quả tin cậy là kết quả chạy code: AI chỉ viết chương trình tính từ các giá trị
đã cho, máy chạy chương trình và in ra kết quả.

Code do AI viết có thể chịu ảnh hưởng của tài liệu người dùng tải lên, nên chỉ được chạy khi qua kiểm tra:
- chỉ import các module toán học trong `_ALLOWED_MODULES`;
- không dùng các hàm có thể đọc ghi file, chạy code khác hay đào vào nội bộ Python (`_BANNED_NAMES`, thuộc tính "_...");
- chạy trong tiến trình con riêng (`python -I`), thư mục tạm trống, không biến môi trường, giới hạn thời gian; trên
  Linux (container) còn giới hạn bộ nhớ, CPU và cấm ghi file.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
from typing import Optional

_ALLOWED_MODULES = {"math", "cmath", "fractions", "decimal", "statistics", "itertools", "functools", "operator"}
_BANNED_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "input", "globals", "locals", "vars", "dir", "getattr",
    "setattr", "delattr", "breakpoint", "exit", "quit", "help", "memoryview", "type", "object", "super",
}
_TIMEOUT_SEC = 5
_MAX_OUTPUT = 2000


def unsafe_reason(code: str) -> Optional[str]:
    """Lý do không được chạy đoạn code này, hoặc None nếu chạy được."""
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return f"syntax error: {error.msg}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad = [alias.name for alias in node.names if alias.name.split(".")[0] not in _ALLOWED_MODULES]
            if bad:
                return f"import of {bad}"
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in _ALLOWED_MODULES or node.level:
                return f"import from {node.module}"
        elif isinstance(node, ast.Name) and node.id in _BANNED_NAMES:
            return f"use of {node.id}"
        elif isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return f"access to {node.attr}"
    return None


def _limit_resources() -> None:  # pragma: no cover - runs in the child process on Linux only
    """Giới hạn bộ nhớ, thời gian CPU và cấm ghi file cho tiến trình con."""
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (_TIMEOUT_SEC, _TIMEOUT_SEC))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))


def run_python(code: str) -> Optional[str]:
    """Chạy `code` nếu an toàn và trả về những gì nó in ra; code không an toàn, lỗi hay chạy quá lâu thì trả None."""
    code = str(code or "").strip()
    if not code or unsafe_reason(code):
        return None
    with tempfile.TemporaryDirectory() as workdir:
        try:
            done = subprocess.run(
                # -B: no .pyc writes, which the no-file-writes limit would otherwise kill at start-up (SIGXFSZ).
                [sys.executable, "-I", "-B", "-c", code],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_TIMEOUT_SEC,
                cwd=workdir,
                env={"PYTHONIOENCODING": "utf-8"},
                preexec_fn=_limit_resources if os.name == "posix" else None,
            )
        except (subprocess.TimeoutExpired, OSError):
            return None
    output = (done.stdout or "").strip()
    if done.returncode != 0 or not output:
        return None
    return output[:_MAX_OUTPUT]
