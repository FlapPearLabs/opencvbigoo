"""
B站收藏夹视频批量下载器
使用you-get下载B站视频
"""

import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from loguru import logger
import re
import json


class BilibiliDownloader:
    """B站视频下载器"""

    def __init__(self, output_dir: str):
        """
        初始化下载器

        Args:
            output_dir: 视频保存目录
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"B站下载器初始化，保存目录: {self.output_dir}")

    def download_favlist(self, favlist_url: str, max_videos: int = 25):
        """
        下载收藏夹所有视频

        Args:
            favlist_url: 收藏夹URL
            max_videos: 最多下载多少个视频

        Returns:
            下载的视频路径列表
        """
        logger.info(f"开始下载收藏夹: {favlist_url}")
        logger.info(f"保存到: {self.output_dir}")

        # 构建you-get命令
        cmd = [
            sys.executable,
            "-m",
            "you_get",
            "-o",
            str(self.output_dir),
            "--playlist",
            favlist_url,
        ]

        logger.info(f"执行命令: {' '.join(cmd)}")

        try:
            # 执行下载
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=3600,  # 1小时超时
            )

            if result.returncode == 0:
                logger.info("收藏夹下载完成！")
            else:
                logger.error(f"下载出错: {result.stderr}")

            # 查找下载的视频文件
            video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
            downloaded_videos = [
                f
                for f in self.output_dir.iterdir()
                if f.suffix.lower() in video_extensions
            ]

            logger.info(f"共下载 {len(downloaded_videos)} 个视频")

            return downloaded_videos

        except subprocess.TimeoutExpired:
            logger.error("下载超时（超过1小时）")
            return []
        except Exception as e:
            logger.error(f"下载失败: {e}")
            return []

    def download_single(self, video_url: str) -> Path:
        """
        下载单个视频

        Args:
            video_url: 视频URL

        Returns:
            下载的视频路径
        """
        logger.info(f"开始下载视频: {video_url}")

        cmd = [sys.executable, "-m", "you_get", "-o", str(self.output_dir), video_url]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=600,  # 10分钟超时
            )

            if result.returncode == 0:
                logger.info(f"视频下载完成: {video_url}")
                # 返回最新下载的文件
                video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
                videos = [
                    f
                    for f in self.output_dir.iterdir()
                    if f.suffix.lower() in video_extensions
                ]
                if videos:
                    return max(videos, key=lambda p: p.stat().st_mtime)
            else:
                logger.error(f"下载出错: {result.stderr}")

        except Exception as e:
            logger.error(f"下载失败: {e}")

        return None


def download_and_extract(
    favlist_url: str,
    video_output_dir: str = "D:\\素材",
    frames_output_dir: str = "data/raw/frames",
):
    """
    一键下载收藏夹并提取帧

    Args:
        favlist_url: B站收藏夹URL
        video_output_dir: 视频保存目录
        frames_output_dir: 帧保存目录
    """
    logger.info("=" * 60)
    logger.info("开始批量下载和提取")
    logger.info("=" * 60)

    # 步骤1：下载视频
    downloader = BilibiliDownloader(video_output_dir)
    videos = downloader.download_favlist(favlist_url)

    if not videos:
        logger.error("没有成功下载任何视频")
        return

    logger.info(f"\n成功下载 {len(videos)} 个视频:")
    for v in videos:
        logger.info(f"  - {v.name}")

    # 步骤2：提取帧
    logger.info("\n开始提取视频帧...")

    from video_extractor import VideoFrameExtractor

    extractor = VideoFrameExtractor(frames_output_dir)
    total_frames = 0

    for video_path in videos:
        logger.info(f"\n处理视频: {video_path.name}")
        frames = extractor.extract_frames(
            str(video_path),
            interval=30,  # 每秒提取1帧
            max_frames=100,  # 每个视频最多100帧
            min_quality=0.7,  # 质量阈值
            remove_similar=True,  # 去除相似帧
        )
        total_frames += len(frames)
        logger.info(f"提取了 {len(frames)} 帧")

    logger.info("\n" + "=" * 60)
    logger.info("全部完成！")
    logger.info(f"视频保存: {video_output_dir}")
    logger.info(f"帧保存: {frames_output_dir}")
    logger.info(f"总共提取: {total_frames} 帧")
    logger.info("=" * 60)

    return total_frames


if __name__ == "__main__":
    # 收藏夹URL
    FAVLIST_URL = (
        "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create"
    )

    # 执行下载和提取
    download_and_extract(FAVLIST_URL)
