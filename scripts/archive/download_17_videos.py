"""
批量下载B站视频
"""

import subprocess
import sys
from pathlib import Path
from loguru import logger
import time

# 视频列表
VIDEOS = [
    "https://www.bilibili.com/video/BV1LstFz5Egp",
    "https://www.bilibili.com/video/BV1dctgz6EYH",
    "https://www.bilibili.com/video/BV1Lctgz6Eqa",
    "https://www.bilibili.com/video/BV1bYZCYpEKg",
    "https://www.bilibili.com/video/BV1fVf7YPEWz",
    "https://www.bilibili.com/video/BV1ui421C72X",
    "https://www.bilibili.com/video/BV1hw4m1i7xs",
    "https://www.bilibili.com/video/BV1TC411H7Ds",
    "https://www.bilibili.com/video/BV1tz421S7hD",
    "https://www.bilibili.com/video/BV1CP411r7b7",
    "https://www.bilibili.com/video/BV1Qm411R7Eh",
    "https://www.bilibili.com/video/BV1Vc41147mG",
    "https://www.bilibili.com/video/BV1msFDzMEMR",
    "https://www.bilibili.com/video/BV1Z6k7YoEZP",
    "https://www.bilibili.com/video/BV19BrBBKEhT",
    "https://www.bilibili.com/video/BV14M411W7WV",
    "https://www.bilibili.com/video/BV1g44y1Q7Vo",
    "https://www.bilibili.com/video/BV1H3411j7er",
]

OUTPUT_DIR = "D:/素材"


def download_video(url: str, index: int) -> bool:
    """下载单个视频"""
    logger.info(f"\n[{index}/{len(VIDEOS)}] 下载: {url}")

    cmd = [sys.executable, "-m", "you_get", "-o", OUTPUT_DIR, url]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", timeout=180
        )

        if result.returncode == 0:
            logger.info(f"[{index}] ✅ 成功")
            return True
        else:
            logger.warning(f"[{index}] ⚠️  失败或已失效")
            return False

    except Exception as e:
        logger.error(f"[{index}] ❌ 错误: {e}")
        return False


# 主程序
logger.info("=" * 60)
logger.info("开始批量下载17个视频")
logger.info(f"保存到: {OUTPUT_DIR}")
logger.info("=" * 60)

success = 0
fail = 0

for i, url in enumerate(VIDEOS, 1):
    if download_video(url, i):
        success += 1
    else:
        fail += 1
    time.sleep(1)  # 避免请求过快

logger.info("\n" + "=" * 60)
logger.info(f"下载完成: 成功{success}个, 失败{fail}个")
logger.info("=" * 60)
