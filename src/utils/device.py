"""设备选择工具（优先GPU，否则CPU）"""

from __future__ import annotations


def get_best_torch_device() -> str:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda:0"
    except Exception:
        pass

    return "cpu"
