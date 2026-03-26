"""
批量下载新视频
"""

import subprocess
import sys
import time
from loguru import logger

VIDEOS = [
    "https://www.bilibili.com/video/BV1csULBAEYW",
    "https://www.bilibili.com/video/BV1kXcgzDEhL",
    "https://www.bilibili.com/video/BV172fdBvEo9",
    "https://www.bilibili.com/video/BV1u3ZpB4ExC",
    "https://www.bilibili.com/video/BV1B6ZLBWE2V",
    "https://www.bilibili.com/video/BV1wg65B5EBe",
    "https://www.bilibili.com/video/BV1BKZ7BsEwS",
    "https://www.bilibili.com/video/BV1aQZVBMEPM",
    "https://www.bilibili.com/video/BV1koZxBpEMv",
    "https://www.bilibili.com/video/BV1GNFYzFECN",
    "https://www.bilibili.com/video/BV1Xs6YB1E8j",
    "https://www.bilibili.com/video/BV1j1421C7DA",
    "https://www.bilibili.com/video/BV12S421R7Uc",
    "https://www.bilibili.com/video/BV1dM4m127Wu",
    "https://www.bilibili.com/video/BV151421Q7s5",
    "https://www.bilibili.com/video/BV1LtHCeFErD",
    "https://www.bilibili.com/video/BV1Zu411T7ei",
    "https://www.bilibili.com/video/BV1F6azz3Egg",
    "https://www.bilibili.com/video/BV1Qg4y1S7RY",
    "https://www.bilibili.com/video/BV1dmFTzYER2",
    "https://www.bilibili.com/video/BV1uw4m1X7QV",
]

OUTPUT_DIR = "D:/素材"

logger.info("=" * 60)
logger.info(f"开始下载{len(VIDEOS)}个新视频")
logger.info("=" * 60)

success = 0
fail = 0

for i, url in enumerate(VIDEOS, 1):
    logger.info(f"\n[{i}/{len(VIDEOS)}] 下载: {url}")

    cmd = [sys.executable, "-m", "you_get", "-o", OUTPUT_DIR, url]

    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", timeout=180
        )
        if result.returncode == 0:
            logger.info(f"[{i}] ✅ 成功")
            success += 1
        else:
            logger.warning(f"[{i}] ⚠️ 失败")
            fail += 1
    except Exception as e:
        logger.error(f"[{i}] ❌ 错误: {e}")
        fail += 1

    time.sleep(1)

logger.info("\n" + "=" * 60)
logger.info(f"下载完成: 成功{success}个, 失败{fail}个")
logger.info("=" * 60)
