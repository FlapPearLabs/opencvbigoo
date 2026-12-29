"""
基于训练好的 YOLO 模型进行胸部直接检测。
"""

from pathlib import Path
from typing import Dict, List

import numpy as np
from loguru import logger
from ultralytics import YOLO


class BreastYOLODetector:
    """
    胸部 YOLO 直接检测器。

    使用训练好的 `best.pt` 模型输出胸部边界框，
    并转换为项目统一的检测结果格式。
    """

    def __init__(self, model_path: str, conf_threshold: float = 0.25):
        """
        初始化检测器并加载模型。

        Args:
            model_path: 训练好的 YOLO 权重路径（best.pt）
            conf_threshold: 检测置信度阈值，默认 0.25
        """
        self.model_path = Path(model_path)
        self.conf_threshold = conf_threshold

        if not self.model_path.exists():
            logger.error(f"模型文件不存在: {self.model_path}")
            raise FileNotFoundError(f"模型文件不存在: {self.model_path}")

        try:
            self.model = YOLO(str(self.model_path))
            logger.info(f"✅ 胸部检测模型加载成功: {self.model_path}")
        except Exception as e:
            logger.error(f"❌ 模型加载失败: {e}")
            raise

    def detect(self, image_path: str) -> List[Dict]:
        """
        对图像文件执行检测。

        Args:
            image_path: 输入图片路径

        Returns:
            检测结果列表；失败时返回空列表
        """
        try:
            image_file = Path(image_path)
            if not image_file.exists():
                logger.error(f"图像文件不存在: {image_path}")
                return []

            results = self.model(
                str(image_file), conf=self.conf_threshold, verbose=False
            )
            return self._parse_results(results)
        except Exception as e:
            logger.error(f"图像检测失败: {e}")
            return []

    def detect_array(self, image: "np.ndarray") -> List[Dict]:
        """
        对 OpenCV BGR 数组执行检测。

        Args:
            image: numpy 图像数组，格式为 (H, W, C)

        Returns:
            无目标时返回空列表，推理失败时向调用方报告错误
        """
        try:
            if not isinstance(image, np.ndarray) or image.ndim < 2:
                logger.error("detect_array 输入不是有效的 numpy 图像")
                return []

            results = self.model(image, conf=self.conf_threshold, verbose=False)
            return self._parse_results(results)
        except Exception as e:
            logger.error(f"数组检测失败: {e}")
            raise

    def _parse_results(self, results) -> List[Dict]:
        """将 YOLO 返回结果转换为统一字典列表。"""
        detections: List[Dict] = []

        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue

            img_h, img_w = result.orig_shape
            for box in boxes:
                detection = self._to_dict(box, img_h, img_w)
                if detection:
                    detections.append(detection)

        return detections

    def _to_dict(self, result, img_h, img_w) -> Dict:
        """
        将单个 YOLO box 结果转换成项目标准输出。

        Args:
            result: 单个框结果（ultralytics box 对象）
            img_h: 原图高度
            img_w: 原图宽度

        Returns:
            标准化检测字典
        """
        try:
            xyxy = result.xyxy[0].tolist()
            confidence = float(result.conf[0].item())

            x1 = max(0, min(int(xyxy[0]), img_w - 1))
            y1 = max(0, min(int(xyxy[1]), img_h - 1))
            x2 = max(0, min(int(xyxy[2]), img_w - 1))
            y2 = max(0, min(int(xyxy[3]), img_h - 1))

            breast_w = max(0, x2 - x1)
            breast_h = max(0, y2 - y1)
            if breast_w == 0 or breast_h == 0:
                return {}

            chest_to_body_ratio = float(
                np.clip((breast_w / float(img_w)) * 2.5, 0.0, 1.0)
            )
            breast_area = float(breast_w * breast_h)

            return {
                "chest_roi": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
                "chest_to_body_ratio": chest_to_body_ratio,
                "confidence": confidence,
                "breast_area": breast_area,
                "breast_score": confidence,
            }
        except Exception as e:
            logger.error(f"结果转换失败: {e}")
            return {}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="胸部 YOLO 检测器测试")
    parser.add_argument(
        "--model",
        type=str,
        default="data/models/breast_detector/weights/best.pt",
        help="模型路径",
    )
    parser.add_argument("--image", type=str, default="", help="待检测图片路径")
    args = parser.parse_args()

    detector = BreastYOLODetector(model_path=args.model)

    if args.image:
        outputs = detector.detect(args.image)
        print(f"检测结果数量: {len(outputs)}")
        for i, item in enumerate(outputs, 1):
            print(f"[{i}] {item}")
    else:
        print("模型加载成功。可通过 --image 指定图片进行检测。")
