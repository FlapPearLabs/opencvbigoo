"""
数据集准备和验证模块
处理标注数据，生成训练集/验证集划分
"""

import os
import shutil
import random
from pathlib import Path
from typing import List, Tuple, Dict
from collections import defaultdict
from loguru import logger
import yaml


class DatasetValidator:
    """数据集验证器"""

    def __init__(self, images_dir: str, labels_dir: str):
        """
        初始化验证器

        Args:
            images_dir: 图片目录
            labels_dir: 标注文件目录
        """
        self.images_dir = Path(images_dir)
        self.labels_dir = Path(labels_dir)

    def validate_dataset(self) -> Dict:
        """
        验证数据集完整性

        Returns:
            验证报告字典
        """
        report = {
            "total_images": 0,
            "total_labels": 0,
            "matched_pairs": 0,
            "unmatched_images": [],
            "unmatched_labels": [],
            "corrupted_labels": [],
            "valid": False,
        }

        # 支持的图片格式
        image_extensions = {".jpg", ".jpeg", ".png", ".bmp"}

        # 收集所有图片
        images = []
        for ext in image_extensions:
            images.extend(self.images_dir.glob(f"*{ext}"))

        report["total_images"] = len(images)

        # 收集所有标注文件
        labels = list(self.labels_dir.glob("*.txt"))
        report["total_labels"] = len(labels)

        # 创建文件名集合（不含扩展名）
        image_names = {img.stem for img in images}
        label_names = {label.stem for label in labels}

        # 检查匹配
        matched = image_names & label_names
        report["matched_pairs"] = len(matched)
        report["unmatched_images"] = list(image_names - label_names)
        report["unmatched_labels"] = list(label_names - image_names)

        # 验证标注文件格式
        for label_file in labels:
            if not self._validate_label_format(label_file):
                report["corrupted_labels"].append(label_file.name)

        # 判断是否有效
        report["valid"] = (
            report["matched_pairs"] > 0 and len(report["corrupted_labels"]) == 0
        )

        return report

    def _validate_label_format(self, label_file: Path) -> bool:
        """
        验证单个标注文件格式

        Args:
            label_file: 标注文件路径

        Returns:
            是否格式正确
        """
        try:
            with open(label_file, "r") as f:
                lines = f.readlines()

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                parts = line.split()
                if len(parts) != 5:
                    logger.warning(f"标注文件格式错误 {label_file}: {line}")
                    return False

                # 检查是否为数字
                try:
                    values = [float(p) for p in parts]
                    # 检查值范围
                    if values[0] < 0:  # class_id
                        return False
                    if not all(0 <= v <= 1 for v in values[1:]):  # 坐标和尺寸
                        return False
                except ValueError:
                    return False

            return True

        except Exception as e:
            logger.error(f"读取标注文件失败 {label_file}: {e}")
            return False


class DatasetSplitter:
    """数据集划分器"""

    def __init__(self, images_dir: str, labels_dir: str, output_dir: str):
        """
        初始化划分器

        Args:
            images_dir: 图片目录
            labels_dir: 标注目录
            output_dir: 输出目录
        """
        self.images_dir = Path(images_dir)
        self.labels_dir = Path(labels_dir)
        self.output_dir = Path(output_dir)

    def split_dataset(
        self, train_ratio: float = 0.8, val_ratio: float = 0.2, seed: int = 42
    ) -> Tuple[List[str], List[str]]:
        """
        划分训练集和验证集

        Args:
            train_ratio: 训练集比例
            val_ratio: 验证集比例
            seed: 随机种子

        Returns:
            (训练集文件列表, 验证集文件列表)
        """
        assert abs(train_ratio + val_ratio - 1.0) < 1e-6, "比例之和必须等于1"

        random.seed(seed)

        # 收集所有匹配的图片-标注对
        pairs = []
        for img_path in self.images_dir.glob("*"):
            if img_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"}:
                label_path = self.labels_dir / f"{img_path.stem}.txt"
                if label_path.exists():
                    pairs.append((img_path, label_path))

        if not pairs:
            logger.error("没有找到匹配的图片-标注对")
            return [], []

        # 随机打乱
        random.shuffle(pairs)

        # 划分
        n_train = int(len(pairs) * train_ratio)
        train_pairs = pairs[:n_train]
        val_pairs = pairs[n_train:]

        logger.info(f"数据集划分: 训练集{len(train_pairs)}, 验证集{len(val_pairs)}")

        # 复制到输出目录
        self._copy_pairs(train_pairs, "train")
        self._copy_pairs(val_pairs, "val")

        # 生成data.yaml
        self._generate_yaml(len(train_pairs), len(val_pairs))

        return ([p[0].name for p in train_pairs], [p[0].name for p in val_pairs])

    def _copy_pairs(self, pairs: List[Tuple[Path, Path]], split_name: str):
        """
        复制文件到划分目录

        Args:
            pairs: 图片-标注对列表
            split_name: 划分名称（train/val）
        """
        split_dir = self.output_dir / split_name
        images_split_dir = split_dir / "images"
        labels_split_dir = split_dir / "labels"

        images_split_dir.mkdir(parents=True, exist_ok=True)
        labels_split_dir.mkdir(parents=True, exist_ok=True)

        for img_path, label_path in pairs:
            # 复制图片
            shutil.copy2(img_path, images_split_dir / img_path.name)
            # 复制标注
            shutil.copy2(label_path, labels_split_dir / label_path.name)

        logger.info(f"已复制{len(pairs)}对到{split_name}目录")

    def _generate_yaml(self, n_train: int, n_val: int):
        """
        生成YOLOv8训练所需的data.yaml文件

        Args:
            n_train: 训练集数量
            n_val: 验证集数量
        """
        yaml_content = {
            "path": str(self.output_dir.absolute()),
            "train": "train/images",
            "val": "val/images",
            "nc": 1,  # 类别数
            "names": ["breast"],  # 类别名称
        }

        yaml_path = self.output_dir / "data.yaml"
        with open(yaml_path, "w", encoding="utf-8") as f:
            yaml.dump(yaml_content, f, default_flow_style=False, allow_unicode=True)

        logger.info(f"已生成配置文件: {yaml_path}")


def prepare_dataset(
    images_dir: str = "data/annotated/images",
    labels_dir: str = "data/annotated/labels",
    output_dir: str = "data/dataset",
    train_ratio: float = 0.8,
) -> bool:
    """
    一键准备数据集

    Args:
        images_dir: 图片目录
        labels_dir: 标注目录
        output_dir: 输出目录
        train_ratio: 训练集比例

    Returns:
        是否成功
    """
    logger.info("=" * 50)
    logger.info("开始准备数据集")
    logger.info("=" * 50)

    # 验证
    validator = DatasetValidator(images_dir, labels_dir)
    report = validator.validate_dataset()

    logger.info(f"数据集验证报告:")
    logger.info(f"  图片总数: {report['total_images']}")
    logger.info(f"  标注总数: {report['total_labels']}")
    logger.info(f"  匹配对数: {report['matched_pairs']}")

    if report["unmatched_images"]:
        logger.warning(f"  未匹配图片: {len(report['unmatched_images'])}个")
    if report["unmatched_labels"]:
        logger.warning(f"  未匹配标注: {len(report['unmatched_labels'])}个")
    if report["corrupted_labels"]:
        logger.error(f"  损坏标注: {len(report['corrupted_labels'])}个")
        return False

    if not report["valid"]:
        logger.error("数据集验证失败")
        return False

    # 划分
    splitter = DatasetSplitter(images_dir, labels_dir, output_dir)
    train_files, val_files = splitter.split_dataset(train_ratio=train_ratio)

    logger.info("=" * 50)
    logger.info("数据集准备完成!")
    logger.info(f"  训练集: {len(train_files)}张")
    logger.info(f"  验证集: {len(val_files)}张")
    logger.info(f"  输出目录: {output_dir}")
    logger.info("=" * 50)

    return True


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "validate":
        # 仅验证模式
        validator = DatasetValidator("data/annotated/images", "data/annotated/labels")
        report = validator.validate_dataset()
        print(f"\n验证结果:")
        print(f"  有效: {report['valid']}")
        print(f"  图片: {report['total_images']}")
        print(f"  标注: {report['total_labels']}")
        print(f"  匹配: {report['matched_pairs']}")
    else:
        # 完整准备模式
        prepare_dataset()
