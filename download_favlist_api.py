"""
B站收藏夹视频批量下载器 - API版
通过B站API获取所有视频并下载
"""

import requests
import subprocess
import sys
from pathlib import Path
from loguru import logger
import time
import re


class BilibiliAPIDownloader:
    """使用B站API下载收藏夹视频"""

    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }
        )
        logger.info(f"下载器初始化，保存目录: {self.output_dir}")

    def extract_media_id(self, favlist_url: str) -> str:
        """
        从收藏夹URL中提取media_id

        Args:
            favlist_url: 收藏夹URL

        Returns:
            media_id
        """
        # URL格式: https://space.bilibili.com/377075316/favlist?fid=2348166316
        match = re.search(r"fid=(\d+)", favlist_url)
        if match:
            fid = match.group(1)
            # media_id = fid + mid后两位
            mid = "377075316"
            media_id = f"{fid}{mid[-2:]}"
            logger.info(f"提取到media_id: {media_id}")
            return media_id
        return None

    def get_favlist_videos(self, media_id: str, max_videos: int = 600) -> list:
        """
        获取收藏夹所有视频

        Args:
            media_id: 收藏夹media_id
            max_videos: 最多获取多少个

        Returns:
            视频信息列表
        """
        logger.info(f"正在获取收藏夹视频列表（最多{max_videos}个）...")

        videos = []
        page = 1

        while len(videos) < max_videos:
            try:
                # B站收藏夹API
                url = "https://api.bilibili.com/x/v3/fav/resource/list"
                params = {
                    "media_id": media_id,
                    "pn": page,
                    "ps": 20,  # 每页20个
                    "platform": "web",
                    "type": 0,
                }

                response = self.session.get(url, params=params, timeout=30)
                data = response.json()

                if data.get("code") != 0:
                    logger.error(f"API返回错误: {data.get('message')}")
                    break

                medias = data["data"].get("medias", [])
                if not medias:
                    logger.info("已获取所有视频")
                    break

                for media in medias:
                    if len(videos) >= max_videos:
                        break

                    video_info = {
                        "bvid": media.get("bvid"),
                        "title": media.get("title", "Unknown"),
                        "id": media.get("id"),
                    }

                    # 检查视频是否失效
                    if media.get("attr") == 1:
                        logger.warning(f"⚠️  视频已失效，跳过: {video_info['title']}")
                        continue

                    videos.append(video_info)

                logger.info(f"第{page}页: 获取{len(medias)}个视频，累计{len(videos)}个")

                # 检查是否还有下一页
                if not data["data"].get("has_more", False):
                    logger.info("已到达最后一页")
                    break

                page += 1
                time.sleep(0.5)  # 避免请求过快

            except Exception as e:
                logger.error(f"获取列表出错: {e}")
                break

        logger.info(f"✅ 共找到 {len(videos)} 个有效视频")
        return videos

    def download_video(self, bvid: str, title: str, index: int) -> bool:
        """
        下载单个视频

        Args:
            bvid: 视频BV号
            title: 视频标题
            index: 序号

        Returns:
            是否成功
        """
        video_url = f"https://www.bilibili.com/video/{bvid}"

        logger.info(f"\n[{index}] 开始下载: {title[:40]}...")
        logger.info(f"    URL: {video_url}")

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
                return True
            else:
                error_msg = result.stderr
                if any(
                    kw in error_msg
                    for kw in ["不存在", "失效", "删除", "404", "not available"]
                ):
                    logger.warning(f"[{index}] ⚠️  视频已失效")
                else:
                    logger.error(f"[{index}] ❌ 下载失败")
                return False

        except subprocess.TimeoutExpired:
            logger.error(f"[{index}] ⏱️  下载超时")
            return False
        except Exception as e:
            logger.error(f"[{index}] ❌ 错误: {e}")
            return False

    def download_videos(self, videos: list, max_download: int = 20):
        """
        批量下载视频

        Args:
            videos: 视频列表
            max_download: 最多下载多少个
        """
        logger.info(f"\n开始下载前{max_download}个视频...")

        success_count = 0
        fail_count = 0

        for i, video in enumerate(videos[:max_download], 1):
            if self.download_video(video["bvid"], video["title"], i):
                success_count += 1
            else:
                fail_count += 1

            # 短暂休息，避免请求过快
            time.sleep(1)

        logger.info(f"\n{'=' * 60}")
        logger.info(f"下载统计:")
        logger.info(f"  ✅ 成功: {success_count}")
        logger.info(f"  ❌ 失败: {fail_count}")
        logger.info(f"{'=' * 60}")

        return success_count

    def list_downloaded(self):
        """列出已下载的视频"""
        video_extensions = {".mp4", ".flv", ".mkv", ".avi"}
        videos = [
            f for f in self.output_dir.iterdir() if f.suffix.lower() in video_extensions
        ]
        return sorted(videos)


def download_bilibili_favlist_api(
    favlist_url: str = "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create",
    output_dir: str = "D:/素材",
    max_videos: int = 20,
):
    """
    通过API下载B站收藏夹视频

    Args:
        favlist_url: 收藏夹URL
        output_dir: 输出目录
        max_videos: 最多下载多少个
    """
    logger.info("=" * 70)
    logger.info("🎬 B站收藏夹视频下载工具 - API版")
    logger.info("✨ 通过B站API获取所有视频")
    logger.info("=" * 70)

    downloader = BilibiliAPIDownloader(output_dir)

    # 提取media_id
    media_id = downloader.extract_media_id(favlist_url)
    if not media_id:
        logger.error("无法解析收藏夹URL")
        return

    # 获取所有视频列表
    logger.info("\n正在获取收藏夹视频列表...")
    videos = downloader.get_favlist_videos(media_id, max_videos=600)

    if not videos:
        logger.error("没有找到有效视频")
        return

    logger.info(f"\n收藏夹中共有 {len(videos)} 个有效视频")

    # 显示前10个
    logger.info("\n前10个视频:")
    for i, v in enumerate(videos[:10], 1):
        logger.info(f"  {i}. {v['title'][:50]}")

    if len(videos) > 10:
        logger.info(f"  ... 还有 {len(videos) - 10} 个视频")

    # 下载视频
    logger.info(f"\n准备下载前{max_videos}个视频...")
    downloader.download_videos(videos, max_download=max_videos)

    # 显示结果
    downloaded = downloader.list_downloaded()

    logger.info("\n" + "=" * 70)
    logger.info("📊 下载完成！")
    logger.info(f"✅ 成功下载: {len(downloaded)} 个视频")
    logger.info(f"📁 保存位置: {output_dir}")

    if downloaded:
        logger.info("\n📋 视频列表:")
        total_size = 0
        for i, v in enumerate(downloaded, 1):
            size_mb = v.stat().st_size / (1024 * 1024)
            total_size += size_mb
            logger.info(f"  {i:2d}. {v.name[:50]:50s} ({size_mb:6.1f} MB)")

        logger.info(f"\n💾 总大小: {total_size:.1f} MB ({total_size / 1024:.2f} GB)")

    logger.info("=" * 70)
    logger.info("\n💡 下一步：运行视频帧提取脚本")
    logger.info("   python src/utils/video_extractor.py D:/素材")
    logger.info("=" * 70)


if __name__ == "__main__":
    # 默认配置
    FAVLIST_URL = (
        "https://space.bilibili.com/377075316/favlist?fid=2348166316&ftype=create"
    )
    OUTPUT_DIR = "D:/素材"

    # 下载20个视频（足够提取500张图片）
    download_bilibili_favlist_api(FAVLIST_URL, OUTPUT_DIR, max_videos=20)
