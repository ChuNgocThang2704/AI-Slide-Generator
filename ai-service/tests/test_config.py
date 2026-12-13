"""Kiểm tra cấu hình nằm ở một nơi: chỉ core/config.py đọc biến môi trường, và chỉ những khoá đã liệt kê."""
import ast
import importlib
import pkgutil
from pathlib import Path

import core.config as config

APP = Path(config.__file__).resolve().parents[1]

# Mọi biến môi trường mà AI service đọc. Thêm một khoá ở đây là một quyết định có chủ ý, kèm cập nhật app/.env.example.
ENV_KEYS = {
    "REDIS_URL",
    "LLM_PRIMARY_BASE_URL", "LLM_PRIMARY_MODEL", "LLM_PRIMARY_API_KEY",
    "GEMINI_API_KEY", "GEMINI_MODEL",
    "GCP_VERTEX_AI_ENABLE", "GCP_PROJECT_ID", "GCP_REGION", "GCP_SERVICE_ACCOUNT_JSON_PATH",
    "IMAGE_GEN_API_BASE_URL", "IMAGE_GEN_API_KEY", "IMAGE_FALLBACK_MODEL", "DISABLED_QUALITY_PASSES", "REFERENCE_LOOKUP_ENABLE",
    "PEXELS_API_KEY",
    "SOURCE_EMBEDDING_CACHE_DIR",
    "SUBSCRIPTION_SERVICE_URL",
}


def _python_files():
    return [path for path in APP.rglob("*.py") if "__pycache__" not in path.parts]


def test_only_the_config_file_reads_the_environment():
    offenders = []
    for path in _python_files():
        if path == Path(config.__file__).resolve():
            continue
        source = path.read_text(encoding="utf-8")
        if "os.getenv" in source or "os.environ" in source:
            offenders.append(str(path.relative_to(APP)))
    assert not offenders, f"read os.environ outside core/config.py: {offenders}"


def test_the_config_reads_only_the_listed_keys():
    tree = ast.parse(Path(config.__file__).read_text(encoding="utf-8"))
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_env":
            keys.add(node.args[0].value)
    assert keys == ENV_KEYS


def test_every_module_still_imports():
    """Một hằng số bị xoá khỏi config mà nơi khác còn import sẽ hỏng ở đây, không phải lúc chạy thật."""
    import services

    failed = []
    for module in pkgutil.walk_packages(services.__path__, "services."):
        try:
            importlib.import_module(module.name)
        except Exception as error:   # noqa: BLE001 - report every broken module at once
            failed.append(f"{module.name}: {error!r}")
    assert not failed, failed
