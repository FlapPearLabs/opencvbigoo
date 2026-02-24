"""
方案A：YOLOv8 Pose 人体姿态检测
通过人体关键点估算胸部区域和尺寸
无需训练数据，直接使用预训练模型
"""

import cv2
import numpy as np
from pathlib import Path
from typing import List, Tuple, Dict
from loguru import logger


class YOLOv8PoseDetector:
    """
    YOLOv8 Pose检测器
    检测人体关键点，估算胸部区域
    """

    # 关键点索引（COCO格式）
    KEYPOINTS = {
        "nose": 0,
        "left_eye": 1,
        "right_eye": 2,
        "left_ear": 3,
        "right_ear": 4,
        "left_shoulder": 5,  # 左肩 - 重要！
        "right_shoulder": 6,  # 右肩 - 重要！
        "left_elbow": 7,
        "right_elbow": 8,
        "left_wrist": 9,
        "right_wrist": 10,
        "left_hip": 11,
        "right_hip": 12,
        "left_knee": 13,
        "right_knee": 14,
        "left_ankle": 15,
        "right_ankle": 16,
    }

    def __init__(
        self, model_path: str = "yolov8n-pose.pt", conf_threshold: float = 0.5
    ):
        """
        初始化检测器

        Args:
            model_path: 模型路径，默认自动下载
            conf_threshold: 置信度阈值
        """
        self.conf_threshold = conf_threshold

        try:
            from ultralytics import YOLO

            self.model = YOLO(model_path)
            logger.info(f"✅ 模型加载成功: {model_path}")
        except Exception as e:
            logger.error(f"❌ 模型加载失败: {e}")
            raise

    def detect(self, image_path: str) -> List[Dict]:
        """
        检测图像中的人体

        Args:
            image_path: 图像路径

        Returns:
            检测结果列表，每个结果包含关键点和胸部估算信息
        """
        try:
            results = self.model(image_path, conf=self.conf_threshold)

            detections = []
            for result in results:
                if result.keypoints is None:
                    continue

                keypoints = result.keypoints.xy.cpu().numpy()
                scores = result.keypoints.conf.cpu().numpy()
                boxes = result.boxes.xyxy.cpu().numpy()

                for i, (kpts, box) in enumerate(zip(keypoints, boxes)):
                    detection = self._analyze_pose(kpts, scores[i], box)
                    if detection:
                        detections.append(detection)

            return detections

        except Exception as e:
            logger.error(f"检测失败: {e}")
            return []

    def _analyze_pose(
        self, keypoints: np.ndarray, scores: np.ndarray, box: np.ndarray
    ) -> Dict:
        """
        分析姿态，估算胸部区域

        Args:
            keypoints: 关键点坐标 [17, 2]
            scores: 关键点置信度 [17]
            box: 边界框 [4]

        Returns:
            分析结果
        """
        # 获取肩膀关键点
        left_shoulder = keypoints[self.KEYPOINTS["left_shoulder"]]
        right_shoulder = keypoints[self.KEYPOINTS["right_shoulder"]]
        left_shoulder_score = scores[self.KEYPOINTS["left_shoulder"]]
        right_shoulder_score = scores[self.KEYPOINTS["right_shoulder"]]

        # 获取臀部关键点
        left_hip = keypoints[self.KEYPOINTS["left_hip"]]
        right_hip = keypoints[self.KEYPOINTS["right_hip"]]
        left_hip_score = scores[self.KEYPOINTS["left_hip"]]
        right_hip_score = scores[self.KEYPOINTS["right_hip"]]

        # 检查关键点质量
        if left_shoulder_score < 0.5 or right_shoulder_score < 0.5:
            return None

        # 计算肩膀宽度和位置
        shoulder_width = np.linalg.norm(right_shoulder - left_shoulder)
        shoulder_center = (left_shoulder + right_shoulder) / 2

        # 计算身体高度（肩膀到臀部）
        hip_center = (left_hip + right_hip) / 2
        body_height = np.linalg.norm(shoulder_center - hip_center)

        # 估算胸部区域（肩膀下方1/4处）
        chest_center = shoulder_center + np.array([0, shoulder_width * 0.3])
        chest_width = shoulder_width * 0.8  # 胸部宽度约为肩膀的80%
        chest_height = shoulder_width * 0.5  # 胸部高度

        # 计算胸部与身体比例
        if body_height > 0:
            chest_to_body_ratio = shoulder_width / body_height
        else:
            chest_to_body_ratio = 0

        # 估算置信度（基于关键点质量）
        avg_score = (left_shoulder_score + right_shoulder_score) / 2

        return {
            "box": box.tolist(),
            "shoulder_width": float(shoulder_width),
            "body_height": float(body_height),
            "chest_to_body_ratio": float(chest_to_body_ratio),
            "chest_center": chest_center.tolist(),
            "chest_width": float(chest_width),
            "chest_height": float(chest_height),
            "confidence": float(avg_score),
            "keypoints": keypoints.tolist(),
        }

    def visualize(self, image_path: str, output_path: str = None) -> np.ndarray:
        """
        可视化检测结果

        Args:
            image_path: 输入图像路径
            output_path: 输出路径（可选）

        Returns:
            可视化后的图像
        """
        image = cv2.imread(image_path)
        detections = self.detect(image_path)

        for i, det in enumerate(detections):
            # 绘制边界框
            box = det["box"]
            cv2.rectangle(
                image,
                (int(box[0]), int(box[1])),
                (int(box[2]), int(box[3])),
                (0, 255, 0),
                2,
            )

            # 绘制胸部估算区域
            chest_center = det["chest_center"]
            chest_w = det["chest_width"]
            chest_h = det["chest_height"]

            pt1 = (
                int(chest_center[0] - chest_w / 2),
                int(chest_center[1] - chest_h / 2),
            )
            pt2 = (
                int(chest_center[0] + chest_w / 2),
                int(chest_center[1] + chest_h / 2),
            )
            cv2.rectangle(image, pt1, pt2, (0, 0, 255), 2)

            # 添加文字信息
            ratio = det["chest_to_body_ratio"]
            conf = det["confidence"]
            text = f"Ratio: {ratio:.2f}, Conf: {conf:.2f}"
            cv2.putText(
                image,
                text,
                (int(box[0]), int(box[1]) - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
            )

        if output_path:
            cv2.imwrite(output_path, image)
            logger.info(f"可视化结果保存: {output_path}")

        return image


class BreastSizeEstimator:
    """
    胸部尺寸估算器
    基于人体比例进行保守估算
    """

    def __init__(self, conservative: bool = True):
        """
        初始化估算器

        Args:
            conservative: 是否使用保守策略（宁可漏过不要误点）
        """
        self.conservative = conservative

        # 阈值设置（保守策略）
        if conservative:
            self.ratio_threshold = 0.55  # 胸部比例阈值
            self.min_confidence = 0.7  # 最小置信度
        else:
            self.ratio_threshold = 0.50
            self.min_confidence = 0.6

    def estimate(self, detection: Dict) -> Dict:
        """
        估算胸部尺寸

        Args:
            detection: YOLO检测输出

        Returns:
            估算结果
        """
        ratio = detection["chest_to_body_ratio"]
        confidence = detection["confidence"]

        # 基础判断
        is_large = ratio > self.ratio_threshold
        is_confident = confidence > self.min_confidence

        # 保守策略：必须同时满足比例和置信度
        if self.conservative:
            result = is_large and is_confident
        else:
            result = is_large or is_confident

        # 分级
        if ratio > 0.65:
            level = "very_large"  # 非常大
        elif ratio > 0.55:
            level = "large"  # 大
        elif ratio > 0.45:
            level = "medium"  # 中等
        else:
            level = "small"  # 小

        return {
            "is_large": result,
            "size_level": level,
            "ratio": ratio,
            "confidence": confidence,
            "pass_threshold": is_large,
            "pass_confidence": is_confident,
        }


if __name__ == "__main__":
    # 测试代码
    import sys

    if len(sys.argv) < 2:
        print("用法: python yolov8_pose_detector.py <图片路径>")
        sys.exit(1)

    image_path = sys.argv[1]

    print("正在加载模型...")
    detector = YOLOv8PoseDetector()

    print(f"正在检测: {image_path}")
    detections = detector.detect(image_path)

    estimator = BreastSizeEstimator(conservative=True)

    print(f"\n检测到 {len(detections)} 个人体:")
    for i, det in enumerate(detections):
        result = estimator.estimate(det)
        print(f"\n人体 {i + 1}:")
        print(f"  胸部比例: {result['ratio']:.3f}")
        print(f"  置信度: {result['confidence']:.3f}")
        print(f"  是否大胸: {'是' if result['is_large'] else '否'}")
        print(f"  尺寸等级: {result['size_level']}")
