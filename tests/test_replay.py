from __future__ import annotations

import threading
import time

import pandas as pd
import pytest

from iot_system.config import METRICS
from iot_system.data_source import load_wide, select_window
from iot_system.replay import ReplayRunner


def test_replay_emits_sorted_messages_and_skips_missing() -> None:
    wide = select_window(load_wide(), "2014-02-14", "2014-02-15")
    received = []
    done = threading.Event()

    def sink(message):
        received.append(message)
        if len(received) == expected:
            done.set()

    runner = ReplayRunner(sink, site="demo", device="sim01")
    metrics = ["pressure", "temperature", "humidity"]
    expected = int(wide[metrics].notna().sum().sum())
    runner.start(wide, metrics, interval=0.0)
    assert done.wait(5)
    runner.join(timeout=3)
    snapshot = runner.snapshot()
    assert snapshot.state == "finished"
    assert snapshot.sent_messages == expected == snapshot.planned_messages
    assert snapshot.failed_messages == 0
    assert [message.seq for message in received] == list(range(1, expected + 1))
    timestamps = [message.ts for message in received]
    assert timestamps == sorted(timestamps)
    # 固定按 温度→湿度→气压 顺序，原始缺失的那一项没有被发布。
    first_ts = [m.metric for m in received if m.ts == min(timestamps)]
    assert first_ts == ["temperature", "humidity", "pressure"]
    assert all(m.unit == METRICS[m.metric].unit for m in received)
    assert all(m.topic.startswith("iot/demo/sim01/") for m in received)
    sent_at = received[0].sent_at
    assert sent_at is not None and "T" in sent_at


def test_pause_resume_and_stop() -> None:
    wide = select_window(load_wide(), "2014-02-13", "2014-02-13").iloc[:40]
    first = threading.Event()
    received = []

    def sink(message):
        received.append(message)
        first.set()

    runner = ReplayRunner(sink)
    runner.start(wide, ["temperature"], interval=0.015)
    assert first.wait(2)
    runner.pause()
    time.sleep(0.06)
    frozen = runner.snapshot()
    assert frozen.state == "paused"
    count_paused = frozen.sent_messages
    time.sleep(0.08)
    assert runner.snapshot().sent_messages == count_paused
    runner.resume()
    runner.stop()
    runner.join(timeout=2)
    stopped = runner.snapshot()
    assert stopped.state == "stopped"
    assert stopped.sent_messages < stopped.planned_messages
    assert not runner.is_active


def test_replay_rejects_empty_selection() -> None:
    wide = load_wide().iloc[:0]
    runner = ReplayRunner(lambda message: None)
    with pytest.raises(ValueError, match="没有可发布"):
        runner.start(wide, ["temperature"])
    with pytest.raises(ValueError, match="至少选择"):
        runner.start(load_wide(), [])
