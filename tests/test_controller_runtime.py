"""
运行时控制器行为测试
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.controller import ShortVideoController
from src.decision.interactive import UserAction


def test_cleanup_temp_frames_keeps_latest_limit():
    controller = ShortVideoController.__new__(ShortVideoController)
    temp_dir = Path(tempfile.mkdtemp())

    controller.temp_dir = temp_dir
    controller.max_cache_files = 3

    for i in range(5):
        file_path = temp_dir / f"frame_{i}.png"
        file_path.write_bytes(b"x")

    controller.cleanup_temp_frames()

    left = list(temp_dir.glob("frame_*.png"))
    assert len(left) == 3


def test_wait_for_next_capture_respects_infer_time(monkeypatch):
    controller = ShortVideoController.__new__(ShortVideoController)
    controller.capture_interval_seconds = 1.0
    controller._last_infer_seconds = 0.7

    slept = {"value": 0.0}

    def fake_sleep(seconds):
        slept["value"] = seconds

    monkeypatch.setattr("src.controller.time.sleep", fake_sleep)

    controller._wait_for_next_capture()

    assert 0.29 <= slept["value"] <= 0.31


def test_process_single_video_timeout_skips_and_next():
    controller = ShortVideoController.__new__(ShortVideoController)
    controller.per_video_window_seconds = 0.0
    controller.stats = {
        "total_videos": 0,
        "liked": 0,
        "skipped": 0,
        "errors": 0,
        "captures": 0,
    }

    called = {"next": 0}

    def fake_next():
        called["next"] += 1
        return True

    controller.next_video = fake_next

    result = controller.process_single_video()

    assert result == UserAction.SKIP
    assert called["next"] == 1
    assert controller.stats["skipped"] == 1
