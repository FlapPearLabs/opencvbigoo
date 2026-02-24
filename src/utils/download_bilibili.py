"""
下载B站视频并提取差异帧
"""

import subprocess
import os
from pathlib import Path
from loguru import logger

# B站视频链接列表
VIDEO_URLS = [
    "https://www.bilibili.com/video/BV1wbFvznExV/",
    "https://www.bilibili.com/video/BV1Qk1kBXER2/",
    "https://www.bilibili.com/video/BV1csULBAEYW/",
    "https://www.bilibili.com/video/BV1X1421b7wv/",
    "https://www.bilibili.com/video/BV1pTW9e3E9z/",
    "https://www.bilibili.com/video/BV1z7huzDEb9/",
    "https://www.bilibili.com/video/BV1kXcgzDEhL/",
    "https://www.bilibili.com/video/BV1pRvSBaEcC/",
    "https://www.bilibili.com/video/BV1gu4y1k74z/",
    "https://www.bilibili.com/video/BV1PE421T7Cs/",
    "https://www.bilibili.com/video/BV1KszCBYEBP/",
    "https://www.bilibili.com/video/BV1HfF6zNE8V/",
    "https://www.bilibili.com/video/BV1EaCXBWESd/",
    "https://www.bilibili.com/video/BV1w9yEBNE8W/",
    "https://www.bilibili.com/video/BV1N8CiBDEK9/",
    "https://www.bilibili.com/video/BV1FP4Hz5EH7/",
    "https://www.bilibili.com/video/BV15y6wBaET9/",
    "https://www.bilibili.com/video/BV1d8foBNECU/",
    "https://www.bilibili.com/video/BV1BV4y1C7ua/",
    "https://www.bilibili.com/video/BV1bzWRzmEgx/",
]

# 输出目录
OUTPUT_DIR = Path("D:/opencvbigoo/data/new_videos")
FRAMES_DIR = Path("D:/opencvbigoo/data/new_frames")


def download_video(url: str, output_dir: Path) -> str:
    """使用you-get下载B站视频"""
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 使用you-get下载
        cmd = f'you-get -o "{output_dir}" "{url}"'
        logger.info(f"下载: {url}")
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, timeout=300
        )

        if result.returncode == 0:
            logger.info(f"✅ 下载成功")
            return "success"
        else:
            logger.warning(f"下载失败: {result.stderr[:100]}")
            return "failed"
    except Exception as e:
        logger.error(f"下载异常: {e}")
        return "error"


def main():
    print("=" * 60)
    print("B站视频下载工具")
    print("=" * 60)
    print(f"视频数量: {len(VIDEO_URLS)}")
    print(f"输出目录: {OUTPUT_DIR}")
    print("=" * 60)

    # 检查you-get是否安装
    try:
        result = subprocess.run(
            "you-get --version", shell=True, capture_output=True, text=True
        )
        if result.returncode != 0:
            print("❌ you-get未安装，正在安装...")
            subprocess.run("pip install you-get -q", shell=True)
    except:
        print("❌ 请先安装: pip install you-get")
        return

    # 下载视频
    success = 0
    for i, url in enumerate(VIDEO_URLS):
        print(f"\n[{i + 1}/{len(VIDEO_URLS)}] {url}")
        result = download_video(url, OUTPUT_DIR)
        if result == "success":
            success += 1

    print("\n" + "=" * 60)
    print(f"下载完成: {success}/{len(VIDEO_URLS)} 成功")
    print("=" * 60)


if __name__ == "__main__":
    main()
