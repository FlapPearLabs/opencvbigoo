"""
智能帧采样工具
从视频中提取差异较大的帧，避免重复
"""

import cv2
import numpy as np
from pathlib import Path
from loguru import logger


def calculate_frame_difference(frame1, frame2):
    """计算两帧之间的差异"""
    gray1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY)
    gray2 = cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY)

    # 计算结构相似度的简化版本
    diff = cv2.absdiff(gray1, gray2)
    return np.mean(diff)


def sample_diverse_frames(
    video_path: str, output_dir: str, max_frames: int = 5, min_diff: float = 30.0
):
    """
    从视频中采样差异较大的帧

    Args:
        video_path: 视频路径
        output_dir: 输出目录
        max_frames: 最大提取帧数
        min_diff: 最小帧差异阈值
    """
    video_path = Path(video_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))

    if not cap.isOpened():
        logger.error(f"无法打开视频: {video_path}")
        return 0

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS)

    logger.info(f"处理视频: {video_path.name}")
    logger.info(f"  总帧数: {total_frames}, FPS: {fps:.1f}")

    selected_frames = []
    last_selected_frame = None

    # 每隔一定帧数检查一次
    step = max(1, total_frames // (max_frames * 10))

    for i in range(0, total_frames, step):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ret, frame = cap.read()

        if not ret:
            continue

        # 如果是第一帧或者与上一帧差异足够大
        if last_selected_frame is None:
            selected_frames.append((i, frame))
            last_selected_frame = frame
        else:
            diff = calculate_frame_difference(last_selected_frame, frame)
            if diff > min_diff and len(selected_frames) < max_frames:
                selected_frames.append((i, frame))
                last_selected_frame = frame

    cap.release()

    # 保存选中的帧
    for idx, (frame_num, frame) in enumerate(selected_frames):
        output_name = f"{video_path.stem}_sample{idx:02d}.jpg"
        output_path = output_dir / output_name
        cv2.imwrite(str(output_path), frame)
        logger.info(f"  保存: {output_name} (帧 {frame_num})")

    return len(selected_frames)


def process_video_folder(input_dir: str, output_dir: str, max_per_video: int = 3):
    """
    处理文件夹中的所有视频

    Args:
        input_dir: 输入视频目录
        output_dir: 输出目录
        max_per_video: 每个视频最多提取帧数
    """
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)

    video_extensions = [".mp4", ".avi", ".mov", ".mkv", ".flv"]
    videos = []
    for ext in video_extensions:
        videos.extend(input_dir.glob(f"*{ext}"))
        videos.extend(input_dir.glob(f"*{ext.upper()}"))

    logger.info(f"找到 {len(videos)} 个视频")

    total_extracted = 0
    for video_path in videos:
        try:
            count = sample_diverse_frames(
                str(video_path), str(output_dir), max_per_video
            )
            total_extracted += count
        except Exception as e:
            logger.error(f"处理失败 {video_path.name}: {e}")

    logger.info(f"\n总计提取 {total_extracted} 帧")
    return total_extracted


if __name__ == "__main__":
    import sys

    print("=" * 50)
    print("智能帧采样工具")
    print("=" * 50)
    print("\n功能：从视频中提取差异较大的帧")
    print("避免提取相似的帧，增加数据多样性\n")

    # 默认路径
    input_dir = "D:/素材"
    output_dir = "D:/opencvbigoo/data/diverse_frames"

    if len(sys.argv) > 1:
        input_dir = sys.argv[1]
    if len(sys.argv) > 2:
        output_dir = sys.argv[2]

    print(f"输入目录: {input_dir}")
    print(f"输出目录: {output_dir}")
    print("=" * 50)

    process_video_folder(input_dir, output_dir, max_per_video=3)
