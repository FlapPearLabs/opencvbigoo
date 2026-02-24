"""
B站收藏夹视频下载器 - 智能跳过失效视频
只下载前20个有效视频
"""

import subprocess
import sys
from pathlib import Path
from loguru import logger
import time
import re


class BilibiliDownloader:
    """B站视频下载器"""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.success_count = 0
        self.fail_count = 0
        self.failed_videos = []
        logger.info(f"下载器初始化，保存目录: {self.output_dir}")

    def is_video_valid(self, video_url: str) -> bool:
        """
        检查视频是否有效（未失效）

        Args:
            video_url: 视频URL

        Returns:
            是否有效
        """
        cmd = [sys.executable, "-m", "you_get", "--info", video_url]

        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", timeout=30
            )

            # 检查输出中是否包含失效关键词
            output = result.stdout + result.stderr
            invalid_keywords = [
                "视频不存在",
                "视频已失效",
                "稿件已删除",
                "404",
                "not available",
                "Video is not available",
            ]

            for keyword in invalid_keywords:
                if keyword in output:
                    logger.warning(f"⚠️  视频已失效: {video_url}")
                    return False

            # 如果能获取到标题等信息，说明视频有效
            if result.returncode == 0 and ("Title:" in output or "标题" in output):
                return True

            return False

        except Exception as e:
            logger.error(f"检查视频状态时出错: {e}")
            return False

    def download_single_video(self, video_url: str, index: int) -> bool:
        """
        下载单个视频

        Args:
            video_url: 视频URL
            index: 视频序号

        Returns:
            是否下载成功
        """
        logger.info(f"\n[{index}] 检查视频: {video_url}")

        # 先检查视频是否有效
        if not self.is_video_valid(video_url):
            logger.warning(f"[{index}] ❌ 视频已失效，跳过")
            self.fail_count += 1
            self.failed_videos.append(video_url)
            return False

        logger.info(f"[{index}] ✅ 视频有效，开始下载...")

        # 下载视频
        cmd = [sys.executable, "-m", "you_get", "-o", str(self.output_dir), video_url]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=180,  # 3分钟超时
            )

            if result.returncode == 0:
                logger.info(f"[{index}] ✅ 下载成功")
                self.success_count += 1
                return True
            else:
                # 检查是否是失效视频
                error_msg = result.stderr
                if any(
                    keyword in error_msg
                    for keyword in ["不存在", "失效", "删除", "404"]
                ):
                    logger.warning(f"[{index}] ⚠️  视频下载时发现已失效")
                else:
                    logger.error(f"[{index}] ❌ 下载失败: {error_msg[:100]}")

                self.fail_count += 1
                self.failed_videos.append(video_url)
                return False

        except subprocess.TimeoutExpired:
            logger.error(f"[{index}] ⏱️  下载超时，跳过")
            self.fail_count += 1
            self.failed_videos.append(video_url)
            return False
        except Exception as e:
            logger.error(f"[{index}] ❌ 错误: {e}")
            self.fail_count += 1
            self.failed_videos.append(video_url)
            return False

    def get_video_urls_from_favlist(self, favlist_url: str) -> list:
        """
        从收藏夹获取视频URL列表

        Args:
            favlist_url: 收藏夹URL

        Returns:
            视频URL列表
        """
        logger.info("正在获取收藏夹视频列表...")

        # 从收藏夹URL中提取fid
        match = re.search(r"fid=(\d+)", favlist_url)
        if not match:
            logger.error("无法解析收藏夹URL")
            return []

        fid = match.group(1)
        logger.info(f"收藏夹ID: {fid}")

        # 构造API URL获取视频列表
        # 这里我们使用简单的方法：直接下载，遇到失效的跳过
        # 实际使用时you-get会按顺序处理收藏夹中的视频

        # 返回收藏夹URL本身，让you-get处理遍历
        return [favlist_url]

    def download_from_favlist(self, favlist_url: str, target_count: int = 20):
        """
        从收藏夹下载视频，跳过失效的，直到凑够目标数量

        Args:
            favlist_url: 收藏夹URL
            target_count: 目标下载数量
        """
        logger.info(f"开始下载收藏夹视频，目标: {target_count}个有效视频")
        logger.info(f"保存到: {self.output_dir}")
        logger.info("注意：会自动跳过失效视频\n")

        # 使用you-get的playlist功能，但限制数量
        # 由于you-get不直接支持限制数量，我们采用监控方式

        cmd = [
            sys.executable,
            "-m",
            "you_get",
            "-o",
            str(self.output_dir),
            "--playlist",
            favlist_url,
        ]

        logger.info(f"执行命令: {' '.join(cmd[:5])}...")
        logger.info("开始下载，将自动跳过失效视频，下载够20个后停止...")

        try:
            # 启动下载进程
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                bufsize=1,
                universal_newlines=True,
            )

            # 实时读取输出
            while True:
                # 读取一行输出
                output = process.stdout.readline()
                if output:
                    print(output.strip())

                    # 检查是否下载完成一个视频
                    if "Downloading" in output or "下载" in output:
                        # 检查当前数量
                        video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
                        current_videos = [
                            f
                            for f in self.output_dir.iterdir()
                            if f.suffix.lower() in video_extensions
                        ]

                        if len(current_videos) >= target_count:
                            logger.info(
                                f"\n✅ 已下载{len(current_videos)}个视频，达到目标！"
                            )
                            process.terminate()
                            time.sleep(2)
                            break

                # 检查进程是否结束
                if process.poll() is not None:
                    break

            # 最终统计
            video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
            videos = [
                f
                for f in self.output_dir.iterdir()
                if f.suffix.lower() in video_extensions
            ]

            return sorted(videos)

        except Exception as e:
            logger.error(f"下载过程出错: {e}")
            return []


def download_bilibili_favlist(
    favlist_url: str = "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create",
    output_dir: str = "D:/素材",
    target_count: int = 20,
):
    """
    下载B站收藏夹视频（智能跳过失效视频）

    Args:
        favlist_url: 收藏夹URL
        output_dir: 输出目录
        target_count: 目标下载数量
    """
    logger.info("=" * 70)
    logger.info("🎬 B站收藏夹视频下载工具")
    logger.info("✨ 智能跳过失效视频")
    logger.info("=" * 70)

    downloader = BilibiliDownloader(output_dir)
    videos = downloader.download_from_favlist(favlist_url, target_count)

    # 打印结果
    logger.info("\n" + "=" * 70)
    logger.info(f"📊 下载完成统计")
    logger.info("=" * 70)
    logger.info(f"✅ 成功下载: {len(videos)} 个视频")
    logger.info(f"📁 保存位置: {output_dir}")

    if videos:
        logger.info("\n📋 视频列表:")
        total_size = 0
        for i, v in enumerate(videos, 1):
            size_mb = v.stat().st_size / (1024 * 1024)
            total_size += size_mb
            logger.info(f"  {i:2d}. {v.name[:50]:50s} ({size_mb:6.1f} MB)")

        logger.info(f"\n💾 总大小: {total_size:.1f} MB ({total_size / 1024:.2f} GB)")
        logger.info(f"📈 平均每个视频: {total_size / len(videos):.1f} MB")

    logger.info("=" * 70)

    return videos


if __name__ == "__main__":
    # 默认配置
    FAVLIST_URL = (
        "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create"
    )
    OUTPUT_DIR = "D:/素材"

    download_bilibili_favlist(FAVLIST_URL, OUTPUT_DIR, target_count=20)

    logger.info("\n💡 下一步：运行视频帧提取脚本")
    logger.info("   python src/utils/video_extractor.py D:/素材")
