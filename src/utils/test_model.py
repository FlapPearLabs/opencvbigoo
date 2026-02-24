"""模型效果测试脚本（命令行工具，不参与pytest）。"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import cv2
import numpy as np


def run_model_test(
    model_path: str,
    test_images_dir: str,
    output_dir: str | None = None,
) -> None:
    ultra = importlib.import_module("ultralytics")
    yolo_cls = getattr(ultra, "YOLO")
    model: Any = yolo_cls(model_path)

    test_dir = Path(test_images_dir)
    images = list(test_dir.glob("*.jpg")) + list(test_dir.glob("*.png"))
    if not images:
        print(f"❌ 没有找到测试图片: {test_images_dir}")
        return

    print(f"找到 {len(images)} 张测试图片")

    output_path: Path | None = None
    if output_dir is not None:
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

    total = 0
    detected = 0
    confidences: list[float] = []

    for img_path in images[:20]:
        total += 1
        results = model.predict(str(img_path), conf=0.5, verbose=False)
        first = results[0] if results else None
        boxes: Any = getattr(first, "boxes", None)
        has_box = bool(boxes is not None and len(boxes) > 0)

        if not has_box:
            print(f"❌ {img_path.name}: 未检测到目标")
            continue

        detected += 1
        confs = getattr(boxes, "conf", None)
        first_conf_obj = confs[0] if confs is not None else 0.0
        first_conf = float(first_conf_obj)
        confidences.append(first_conf)

        image_obj = cv2.imread(str(img_path))
        if image_obj is None:
            print(f"⚠️ {img_path.name}: 读取图片失败")
            continue

        for box in list(boxes):
            xyxy = box.xyxy[0]
            x1, y1, x2, y2 = map(int, xyxy)
            conf_obj = box.conf[0] if getattr(box, "conf", None) is not None else 0.0
            conf = float(conf_obj)

            cv2.rectangle(image_obj, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(
                image_obj,
                f"breast {conf:.2f}",
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

        if output_path is not None:
            cv2.imwrite(str(output_path / f"result_{img_path.name}"), image_obj)

        print(f"✅ {img_path.name}: 检测到目标, 置信度={first_conf:.2f}")

    print("\n" + "=" * 50)
    print("测试结果统计")
    print("=" * 50)
    print(f"测试图片: {total}")
    print(f"检测成功: {detected}")
    detect_rate = (detected / total * 100) if total > 0 else 0.0
    print(f"检测率: {detect_rate:.1f}%")
    if confidences:
        conf_array = np.array(confidences, dtype=float)
        print(f"平均置信度: {float(np.mean(conf_array)):.2f}")
        print(f"最低置信度: {float(np.min(conf_array)):.2f}")
        print(f"最高置信度: {float(np.max(conf_array)):.2f}")
    print("=" * 50)


if __name__ == "__main__":
    import sys

    model_path = "D:/opencvbigoo/data/models/breast_detector/weights/best.pt"
    test_dir = "D:/opencvbigoo/data/annotation_images"
    output_dir = "D:/opencvbigoo/data/test_results"

    if len(sys.argv) > 1:
        model_path = sys.argv[1]
    if len(sys.argv) > 2:
        test_dir = sys.argv[2]

    print("=" * 50)
    print("模型效果测试")
    print("=" * 50)
    print(f"模型: {model_path}")
    print(f"测试目录: {test_dir}")
    print(f"输出目录: {output_dir}")
    print("=" * 50)

    run_model_test(model_path, test_dir, output_dir)
