"""Code tính toán do AI viết chỉ được chạy khi an toàn, và kết quả là những gì nó thật sự in ra."""

from services.quality.compute_runner import run_python, unsafe_reason


def test_a_computation_runs_and_prints_the_real_result():
    code = "waits = [0, 24, 27]\nprint('FCFS average wait =', sum(waits) / len(waits))"
    assert run_python(code) == "FCFS average wait = 17.0"


def test_math_modules_are_allowed():
    assert run_python("from fractions import Fraction\nprint(Fraction(35, 12))") == "35/12"
    assert run_python("print(pow(13, 27, 55))") == "7"
    assert run_python("print(format((45 + (-25)) & 0xFF, '08b'))") == "00010100"


def test_unsafe_code_is_refused_without_running():
    assert unsafe_reason("import os\nos.remove('x')")
    assert unsafe_reason("open('secret.txt').read()")
    assert unsafe_reason("print(().__class__.__bases__)")
    assert unsafe_reason("__import__('subprocess')")
    assert run_python("import socket") is None


def test_broken_or_endless_code_gives_no_result():
    assert run_python("print(1/0)") is None
    assert run_python("while True:\n    pass") is None
    assert run_python("print(") is None
