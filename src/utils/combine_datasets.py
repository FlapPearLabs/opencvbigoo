"""
整合标注数据
合并已有标注和新采样的差异帧
"""

import os
import shutil
from pathlib import Path

# 路径
annotated_dir = Path("D:/opencvbigoo/data/annotated")  # JSON标注文件
images_dir = Path("D:/opencvbigoo/data/annotation_images")  # 原始图片
diverse_dir = Path("D:/opencvbigoo/data/diverse_frames")  # 新采样的差异帧
output_dir = Path("D:/opencvbigoo/data/combined_dataset")

# 创建输出目录
output_dir.mkdir(parents=True, exist_ok=True)
(output_dir / "images").mkdir(exist_ok=True)
(output_dir / "labels").mkdir(exist_ok=True)

# 1. 复制已标注的数据
print("=" * 50)
print("步骤1: 复制已标注的数据")
print("=" * 50)

json_files = list(annotated_dir.glob("*.json"))
print(f"已标注: {len(json_files)} 个文件")

copied = 0
for json_file in json_files:
    # 复制JSON
    shutil.copy(json_file, output_dir / "labels" / json_file.name)

    # 查找对应的图片（在原始图片目录）
    img_name = json_file.stem + ".jpg"
    img_path = images_dir / img_name
    if img_path.exists():
        shutil.copy(img_path, output_dir / "images" / img_name)
        copied += 1
    else:
        # 也检查annotated目录
        img_path2 = annotated_dir / img_name
        if img_path2.exists():
            shutil.copy(img_path2, output_dir / "images" / img_name)
            copied += 1

print(f"复制了 {copied} 张已标注图片")

# 2. 找出新采样中还没标注的视频
print("\n" + "=" * 50)
print("步骤2: 分析新采样的差异帧")
print("=" * 50)

# 获取已标注的视频名
annotated_videos = set()
for json_file in json_files:
    # 提取视频名（去掉 _frame000xxx 部分）
    name = json_file.stem
    if "_frame" in name:
        video_name = name.rsplit("_frame", 1)[0]
        annotated_videos.add(video_name)

print(f"已标注的视频数: {len(annotated_videos)}")

# 找出新采样中未标注的视频的帧
diverse_files = list(diverse_dir.glob("*.jpg"))
new_frames = []

for frame in diverse_files:
    # 提取视频名（去掉 _sample00 部分）
    name = frame.stem
    if "_sample" in name:
        video_name = name.rsplit("_sample", 1)[0]
        if video_name not in annotated_videos:
            new_frames.append(frame)

print(f"新采样中未标注视频的帧: {len(new_frames)} 个")

# 3. 复制新帧到待标注目录
print("\n" + "=" * 50)
print("步骤3: 复制新帧到待标注目录")
print("=" * 50)

pending_dir = Path("D:/opencvbigoo/data/pending_annotation")
pending_dir.mkdir(exist_ok=True)

for frame in new_frames:
    shutil.copy(frame, pending_dir / frame.name)

print(f"复制了 {len(new_frames)} 张新帧到: {pending_dir}")

# 4. 统计
print("\n" + "=" * 50)
print("数据整合完成")
print("=" * 50)
print(f"已标注图片: {copied} 张")
print(f"待标注新帧: {len(new_frames)} 张")
print(f"总计可用: {copied + len(new_frames)} 张")
print("")
print("下一步:")
print(f"  1. 标注新帧: labelme {pending_dir}")
print(f"  2. 训练模型: python src/detection/train_yolo.py")
