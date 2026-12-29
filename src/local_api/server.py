"""启动本地推理服务"""

from __future__ import annotations

import importlib
import os
from typing import Any


def main():
    for key in ("OMP_THREAD_LIMIT", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(key, "1")
    import cv2

    cv2.setNumThreads(1)
    uvicorn = importlib.import_module("uvicorn")
    app_mod = importlib.import_module("src.local_api.app")
    build_default_deps = getattr(app_mod, "build_default_deps")
    create_app = getattr(app_mod, "create_app")

    holder: dict[str, Any] = {"server": None}

    def request_shutdown() -> None:
        server = holder.get("server")
        if server is not None:
            server.should_exit = True

    deps = build_default_deps(shutdown_handler=request_shutdown)
    # 在接收第一条视频前启动预测器，避免将模型初始化时间计入检测时长。
    import numpy as np
    warmup = np.zeros((480, 320, 3), dtype=np.uint8)
    deps.detector.detect_array(warmup)
    if deps.breast_detector is not None:
        deps.breast_detector.detect_array(warmup)
    deps.exposure_scorer.score(warmup, {})
    print("[BigO] 0.4.0 ready ·", deps.device, "·", deps.exposure_scorer.mode, flush=True)
    app = create_app(deps)

    config = uvicorn.Config(app, host="127.0.0.1", port=17860, log_level="info")
    server = uvicorn.Server(config)
    holder["server"] = server
    if os.environ.get("BIGO_OPEN_FEED") == "1":
        import threading
        import time
        import webbrowser

        def open_feed():
            for _ in range(100):
                if server.started:
                    webbrowser.open("https://www.douyin.com/?recommend=1")
                    return
                time.sleep(0.1)

        threading.Thread(target=open_feed, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()
