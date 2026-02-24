"""
视频帧提取模块
从视频中提取帧用于标注
"""

import cv2
import hashlib
from pathlib import Path
from typing import Optional, List
from loguru import logger
import numpy as np


class VideoFrameExtractor:
    """
    视频帧提取器
    从视频中提取帧保存为图片
    """

    def __init__(self, output_dir: str = "data/raw/frames"):
        """
        初始化提取器

        Args:
            output_dir: 输出目录
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"视频帧提取器初始化，输出目录: {output_dir}")

    def extract_frames(
        self,
        video_path: str,
        interval: int = 30,
        max_frames: Optional[int] = None,
        min_quality: float = 0.8,
        remove_similar: bool = True,
    ) -> List[str]:
        """
        从视频提取帧

        Args:
            video_path: 视频文件路径
            interval: 每隔多少帧提取一张（默认30帧=1秒@30fps）
            max_frames: 最大提取帧数，None表示不限制
            min_quality: 最小质量阈值（0-1，基于清晰度）
            remove_similar: 是否去除相似帧

        Returns:
            提取的帧文件路径列表
        """
        video_path = Path(video_path)
        if not video_path.exists():
            logger.error(f"视频文件不存在: {video_path}")
            return []

        # 打开视频
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            logger.error(f"无法打开视频: {video_path}")
            return []

        # 获取视频信息
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        logger.info(
            f"视频信息: {total_frames}帧, {fps:.2f}fps, 时长{total_frames / fps:.1f}秒"
        )

        extracted_frames = []
        frame_count = 0
        saved_count = 0
        last_hash = None

        logger.info(f"开始提取帧，间隔: {interval}帧")

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_count += 1

            # 按间隔提取
            if frame_count % interval != 0:
                continue

            # 检查质量（清晰度）
            if not self._check_quality(frame, min_quality):
                logger.debug(f"帧{frame_count}质量过低，跳过")
                continue

            # 检查是否相似
            if remove_similar and last_hash:
                current_hash = self._compute_hash(frame)
                if self._is_similar(current_hash, last_hash):
                    logger.debug(f"帧{frame_count}与上一帧相似，跳过")
                    continue
                last_hash = current_hash
            elif remove_similar:
                last_hash = self._compute_hash(frame)

            # 保存帧
            output_filename = f"{video_path.stem}_frame{frame_count:06d}.jpg"
            output_path = self.output_dir / output_filename

            cv2.imwrite(str(output_path), frame)
            extracted_frames.append(str(output_path))
            saved_count += 1

            logger.info(f"已提取: {output_filename}")

            # 检查是否达到最大帧数
            if max_frames and saved_count >= max_frames:
                logger.info(f"已达到最大帧数限制: {max_frames}")
                break

        cap.release()
        logger.info(f"提取完成: 共{saved_count}帧，保存到{self.output_dir}")

        return extracted_frames

    def _check_quality(self, frame: np.ndarray, threshold: float) -> bool:
        """
        检查帧质量（清晰度）

        Args:
            frame: 帧图像
            threshold: 质量阈值

        Returns:
            是否通过质量检查
        """
        # 使用拉普拉斯算子计算清晰度
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()

        # 归一化到0-1（经验值：1000认为是清晰）
        quality = min(laplacian_var / 1000, 1.0)

        return quality >= threshold

    def _compute_hash(self, frame: np.ndarray) -> str:
        """
        计算帧的哈希值（用于去重）

        Args:
            frame: 帧图像

        Returns:
            哈希字符串
        """
        # 缩小尺寸并转灰度
        resized = cv2.resize(frame, (64, 64))
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

        # 计算平均哈希
        avg = gray.mean()
        hash_str = "".join(["1" if pixel > avg else "0" for pixel in gray.flatten()])

        return hash_str

    def _is_similar(self, hash1: str, hash2: str, threshold: int = 10) -> bool:
        """
        判断两个哈希是否相似

        Args:
            hash1: 哈希1
            hash2: 哈希2
            threshold: 汉明距离阈值

        Returns:
            是否相似
        """
        # 计算汉明距离
        distance = sum(c1 != c2 for c1, c2 in zip(hash1, hash2))
        return distance < threshold

    def batch_extract(
        self, video_dir: str, interval: int = 30, max_frames_per_video: int = 100
    ) -> int:
        """
        批量提取目录下所有视频的帧

        Args:
            video_dir: 视频目录
            interval: 提取间隔
            max_frames_per_video: 每个视频最大帧数

        Returns:
            总共提取的帧数
        """
        video_dir = Path(video_dir)
        if not video_dir.exists():
            logger.error(f"视频目录不存在: {video_dir}")
            return 0

        # 支持的格式
        video_extensions = {".mp4", ".avi", ".mov", ".mkv", ".flv", ".wmv"}

        # 查找所有视频文件
        video_files = [
            f for f in video_dir.iterdir() if f.suffix.lower() in video_extensions
        ]

        if not video_files:
            logger.warning(f"在{video_dir}中没有找到视频文件")
            return 0

        logger.info(f"找到{len(video_files)}个视频文件")

        total_frames = 0
        for video_file in video_files:
            logger.info(f"处理视频: {video_file.name}")
            frames = self.extract_frames(
                str(video_file), interval=interval, max_frames=max_frames_per_video
            )
            total_frames += len(frames)

        logger.info(f"批量提取完成: 共{total_frames}帧")
        return total_frames


def extract_video_frames(
    video_path: str,
    output_dir: str = "data/raw/frames",
    interval: int = 30,
    max_frames: int = 100,
) -> List[str]:
    """
    便捷函数：从单个视频提取帧

    Args:
        video_path: 视频路径
        output_dir: 输出目录
        interval: 提取间隔
        max_frames: 最大帧数

    Returns:
        提取的帧文件路径列表
    """
    extractor = VideoFrameExtractor(output_dir)
    return extractor.extract_frames(
        video_path, interval=interval, max_frames=max_frames
    )


if __name__ == "__main__":
    # 测试代码
    import sys

    if len(sys.argv) < 2:
        print("用法: python video_extractor.py <视频路径>")
        sys.exit(1)

    video_path = sys.argv[1]
    frames = extract_video_frames(video_path)
    print(f"提取了{len(frames)}帧")
