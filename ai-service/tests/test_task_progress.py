"""Kiểm tra thanh tiến độ theo chặng: tăng theo từng lời gọi AI, không lùi, không vượt quá cuối chặng."""

import asyncio

from services.tasks.progress import StageProgress


def run(steps):
    written = []

    async def write(value, result=None):
        written.append((value, result))

    async def go():
        progress = StageProgress(write)
        await steps(progress)

    asyncio.run(go())
    return written


def test_ai_calls_move_the_bar_within_the_stage_and_never_past_its_end():
    async def steps(progress):
        await progress.stage(15, 60, 10)
        for _ in range(200):
            await progress.call_done()

    values = [value for value, _ in run(steps)]
    assert values[0] == 15
    assert values == sorted(values) and len(set(values)) == len(values)
    assert values[-1] == 59


def test_the_bar_never_goes_back_and_stops_counting_after_stop():
    async def steps(progress):
        await progress.stage(15, 60, 3)
        await progress.floor(52)
        await progress.call_done()  # 15 + 45 * (1 - e^-1/3) is below 52: nothing new to show
        await progress.set(20, result={"chunks": {"done": 1, "total": 18}})  # result still reaches the UI
        progress.stop()
        await progress.call_done()
        await progress.set(92)

    assert run(steps) == [(15, None), (52, None), (52, {"chunks": {"done": 1, "total": 18}}), (92, None)]


def test_an_early_milestone_stays_inside_the_current_stage():
    async def steps(progress):
        await progress.stage(15, 40, 3)
        await progress.floor(52)

    assert run(steps)[-1] == (39, None)
