"""
YOLOv8 训练脚本
使用标注好的数据训练胸部检测模型
"""

import sys

sys.path.insert(0, "src")

from ultralytics import YOLO
from pathlib import Path
from loguru import logger
import yaml


def prepare_data_yaml(dataset_path: str = "data/yolo_dataset"):
    """
    准备数据配置文件

    Args:
        dataset_path: 数据集根目录路径（默认 "data/yolo_dataset"）
    """
    # dataset_path 下应有 images/train 和 images/val 子目录
    data_config = {
        "path": str(Path(dataset_path).absolute()),
        "train": "images/train",
        "val": "images/val",
        "nc": 1,  # 只有一个类别：breast
        "names": ["breast"],
    }

    yaml_path = Path(dataset_path) / "data.yaml"
    yaml_path.parent.mkdir(parents=True, exist_ok=True)

    with open(yaml_path, "w") as f:
        yaml.dump(data_config, f, default_flow_style=False)

    logger.info(f"数据配置已保存: {yaml_path}")
    return str(yaml_path)


def train_model(
    data_yaml: str = None,
    epochs: int = 100,
    batch_size: int = 16,
    img_size: int = 640,
    model_size: str = "n",  # n, s, m, l, x
):
    """
    训练YOLOv8模型

    Args:
        data_yaml: 数据配置文件路径
        epochs: 训练轮数
        batch_size: 批次大小
        img_size: 输入图像尺寸
        model_size: 模型大小 (n= nano, s=small, m=medium, l=large, x=xlarge)
    """
    logger.info("=" * 70)
    logger.info("🚀 开始训练YOLOv8胸部检测模型")
    logger.info("=" * 70)

    # 准备数据配置
    if data_yaml is None:
        data_yaml = prepare_data_yaml()

    # 加载预训练模型
    model_name = f"yolov8{model_size}.pt"
    logger.info(f"加载预训练模型: {model_name}")
    model = YOLO(model_name)

    # 开始训练
    logger.info(f"训练参数:")
    logger.info(f"  数据: {data_yaml}")
    logger.info(f"  轮数: {epochs}")
    logger.info(f"  批次: {batch_size}")
    logger.info(f"  图像尺寸: {img_size}")
    logger.info(f"  模型: {model_name}")
    logger.info("")

    try:
        results = model.train(
            data=data_yaml,
            epochs=epochs,
            batch=batch_size,
            imgsz=img_size,
            project="data/models",
            name="breast_detector",
            exist_ok=True,
            patience=20,  # 早停耐心值
            save=True,  # 保存最佳模型
            device=0,  # 使用GPU (如果有)
        )

        logger.info("=" * 70)
        logger.info("✅ 训练完成！")
        logger.info("=" * 70)

        # 输出最佳模型路径
        best_model = Path("data/models/breast_detector/weights/best.pt")
        if best_model.exists():
            logger.info(f"最佳模型: {best_model}")
            logger.info(f"模型大小: {best_model.stat().st_size / 1024 / 1024:.2f} MB")

        return results

    except Exception as e:
        logger.error(f"训练失败: {e}")
        raise


def validate_model(model_path: str = "data/models/breast_detector/weights/best.pt"):
    """
    验证模型效果
    """
    logger.info(f"验证模型: {model_path}")

    model = YOLO(model_path)

    # 在验证集上测试
    results = model.val()

    logger.info("验证结果:")
    logger.info(f"  mAP50: {results.box.map50:.3f}")
    logger.info(f"  mAP50-95: {results.box.map:.3f}")
    logger.info(f"  精确率: {results.box.precision:.3f}")
    logger.info(f"  召回率: {results.box.recall:.3f}")

    return results


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="训练YOLOv8胸部检测模型")
    parser.add_argument("--epochs", type=int, default=100, help="训练轮数")
    parser.add_argument("--batch", type=int, default=16, help="批次大小")
    parser.add_argument("--imgsz", type=int, default=640, help="图像尺寸")
    parser.add_argument(
        "--model",
        type=str,
        default="n",
        choices=["n", "s", "m", "l", "x"],
        help="模型大小",
    )
    parser.add_argument("--val", action="store_true", help="只验证不训练")

    args = parser.parse_args()

    if args.val:
        validate_model()
    else:
        train_model(
            epochs=args.epochs,
            batch_size=args.batch,
            img_size=args.imgsz,
            model_size=args.model,
        )
