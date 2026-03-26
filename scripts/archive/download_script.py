"""
B站收藏夹视频下载器 - 限制数量版
只下载前20个视频
"""

import subprocess
import sys
from pathlib import Path
from loguru import logger
import time


class BilibiliDownloader:
    """B站视频下载器"""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"下载器初始化，保存目录: {self.output_dir}")

    def download_limited(self, favlist_url: str, max_videos: int = 20):
        """
        下载收藏夹前N个视频

        Args:
            favlist_url: 收藏夹URL
            max_videos: 最多下载多少个
        """
        logger.info(f"开始下载收藏夹前{max_videos}个视频")
        logger.info(f"保存到: {self.output_dir}")
        logger.info(
            "注意：you-get会自动遍历收藏夹，当下载够{max_videos}个后会自动停止\n"
        )

        downloaded_count = 0

        # 使用you-get的--playlist下载，但我们要限制数量
        # 策略：逐个下载，达到数量就停止

        # 先尝试直接下载，you-get会按顺序下载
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
        logger.info("开始下载，已设置最多下载20个后自动停止...")

        try:
            # 启动下载进程
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
            )

            # 监控下载进度，当达到20个视频时终止
            while True:
                # 检查当前下载的视频数量
                video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
                current_videos = [
                    f
                    for f in self.output_dir.iterdir()
                    if f.suffix.lower() in video_extensions
                ]

                if len(current_videos) >= max_videos:
                    logger.info(
                        f"\n✅ 已下载{len(current_videos)}个视频，达到目标数量！"
                    )
                    process.terminate()
                    break

                # 检查进程是否已结束
                if process.poll() is not None:
                    logger.info("\n下载进程已结束")
                    break

                # 每秒检查一次
                time.sleep(1)

            # 最终统计
            video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
            videos = [
                f
                for f in self.output_dir.iterdir()
                if f.suffix.lower() in video_extensions
            ]

            logger.info(f"\n下载完成！共 {len(videos)} 个视频")
            for i, v in enumerate(sorted(videos), 1):
                size_mb = v.stat().st_size / (1024 * 1024)
                logger.info(f"  {i}. {v.name} ({size_mb:.1f} MB)")

            return videos

        except Exception as e:
            logger.error(f"下载出错: {e}")
            return []


def download_bilibili_favlist(
    favlist_url: str = "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create",
    output_dir: str = "D:/素材",
    max_videos: int = 20,
):
    """
    下载B站收藏夹视频（限制数量）

    Args:
        favlist_url: 收藏夹URL
        output_dir: 输出目录
        max_videos: 最多下载数量
    """
    logger.info("=" * 60)
    logger.info("B站收藏夹视频下载工具")
    logger.info("=" * 60)

    downloader = BilibiliDownloader(output_dir)
    videos = downloader.download_limited(favlist_url, max_videos)

    logger.info("\n" + "=" * 60)
    logger.info(f"✅ 全部完成！")
    logger.info(f"📁 视频保存: {output_dir}")
    logger.info(f"📊 共下载: {len(videos)} 个视频")
    logger.info("=" * 60)

    return videos


if __name__ == "__main__":
    # 默认配置
    FAVLIST_URL = (
        "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create"
    )
    OUTPUT_DIR = "D:/素材"

    download_bilibili_favlist(FAVLIST_URL, OUTPUT_DIR, max_videos=20)
