"""
方案A测试脚本
使用YOLOv8 Pose检测人体并估算胸部大小
"""

import sys

sys.path.insert(0, "src")

from detection.yolov8_pose_detector import YOLOv8PoseDetector, BreastSizeEstimator
from pathlib import Path
import random

print("=" * 70)
print("🎯 方案A测试：YOLOv8 Pose 胸部大小估算")
print("=" * 70)
print("\n正在加载模型...")

# 加载模型
detector = YOLOv8PoseDetector(model_path="yolov8n-pose.pt", conf_threshold=0.5)
estimator = BreastSizeEstimator(conservative=True)

print("✅ 模型加载完成！")

# 查找测试图片
frames_dir = Path("data/raw/frames")
if not frames_dir.exists():
    print(f"❌ 目录不存在: {frames_dir}")
    sys.exit(1)

images = list(frames_dir.glob("*.jpg"))
if not images:
    print("❌ 没有找到图片，请先提取帧")
    sys.exit(1)

print(f"\n找到 {len(images)} 张图片")
print(f"随机选择5张进行测试...\n")

# 随机选5张测试
test_images = random.sample(images, min(5, len(images)))

results_summary = {"total": 0, "large_breast": 0, "medium": 0, "small": 0}

for i, img_path in enumerate(test_images, 1):
    print(f"\n[{i}/5] 检测: {img_path.name}")
    print("-" * 70)

    # 检测
    detections = detector.detect(str(img_path))

    if not detections:
        print("  ⚠️  未检测到人体")
        continue

    print(f"  检测到 {len(detections)} 个人体")

    for j, det in enumerate(detections):
        # 估算
        result = estimator.estimate(det)

        print(f"\n  人体 {j + 1}:")
        print(f"    肩宽比例: {result['ratio']:.3f}")
        print(f"    置信度: {result['confidence']:.3f}")
        print(f"    尺寸等级: {result['size_level']}")
        print(f"    是否大胸: {'✅ 是' if result['is_large'] else '❌ 否'}")

        results_summary["total"] += 1
        if result["size_level"] == "very_large":
            results_summary["large_breast"] += 1
        elif result["size_level"] == "large":
            results_summary["large_breast"] += 1
        elif result["size_level"] == "medium":
            results_summary["medium"] += 1
        else:
            results_summary["small"] += 1

print("\n" + "=" * 70)
print("📊 测试结果统计")
print("=" * 70)
print(f"总检测人数: {results_summary['total']}")
print(f"大胸 (>C杯): {results_summary['large_breast']} 人")
print(f"中等 (B-C杯): {results_summary['medium']} 人")
print(f"小胸 (<B杯): {results_summary['small']} 人")
print("=" * 70)

print("\n💡 说明：")
print("  - 基于肩膀宽度与身体比例估算")
print("  - 保守策略：宁可漏过，不要误点")
print("  - 阈值：比例 > 0.55 判定为大胸")
print("=" * 70)
