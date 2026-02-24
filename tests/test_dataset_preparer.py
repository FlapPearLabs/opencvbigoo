"""
数据集准备测试
"""

import pytest
import sys
import os
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from utils.dataset_preparer import DatasetValidator, DatasetSplitter, prepare_dataset


class TestDatasetValidator:
    """数据集验证器测试"""

    def setup_method(self):
        """每个测试方法前执行"""
        self.temp_dir = tempfile.mkdtemp()
        self.images_dir = Path(self.temp_dir) / "images"
        self.labels_dir = Path(self.temp_dir) / "labels"
        self.images_dir.mkdir()
        self.labels_dir.mkdir()

    def teardown_method(self):
        """每个测试方法后执行"""
        shutil.rmtree(self.temp_dir)

    def test_validate_empty_dataset(self):
        """测试空数据集"""
        validator = DatasetValidator(str(self.images_dir), str(self.labels_dir))
        report = validator.validate_dataset()

        assert report["total_images"] == 0
        assert report["total_labels"] == 0
        assert report["valid"] is False

    def test_validate_valid_dataset(self):
        """测试有效数据集"""
        # 创建测试图片
        (self.images_dir / "test1.jpg").touch()
        (self.images_dir / "test2.png").touch()

        # 创建测试标注（YOLO格式）
        with open(self.labels_dir / "test1.txt", "w") as f:
            f.write("0 0.5 0.5 0.3 0.4\n")
        with open(self.labels_dir / "test2.txt", "w") as f:
            f.write("0 0.6 0.4 0.2 0.3\n")

        validator = DatasetValidator(str(self.images_dir), str(self.labels_dir))
        report = validator.validate_dataset()

        assert report["total_images"] == 2
        assert report["total_labels"] == 2
        assert report["matched_pairs"] == 2
        assert report["valid"] is True

    def test_validate_corrupted_label(self):
        """测试损坏的标注文件"""
        # 创建测试图片
        (self.images_dir / "test1.jpg").touch()

        # 创建损坏的标注
        with open(self.labels_dir / "test1.txt", "w") as f:
            f.write("invalid format\n")

        validator = DatasetValidator(str(self.images_dir), str(self.labels_dir))
        report = validator.validate_dataset()

        assert len(report["corrupted_labels"]) == 1
        assert report["valid"] is False


class TestDatasetSplitter:
    """数据集划分器测试"""

    def setup_method(self):
        """每个测试方法前执行"""
        self.temp_dir = tempfile.mkdtemp()
        self.images_dir = Path(self.temp_dir) / "images"
        self.labels_dir = Path(self.temp_dir) / "labels"
        self.output_dir = Path(self.temp_dir) / "output"
        self.images_dir.mkdir()
        self.labels_dir.mkdir()

        # 创建10个测试样本
        for i in range(10):
            (self.images_dir / f"test{i}.jpg").touch()
            with open(self.labels_dir / f"test{i}.txt", "w") as f:
                f.write(f"0 0.{i} 0.{i} 0.1 0.1\n")

    def teardown_method(self):
        """每个测试方法后执行"""
        shutil.rmtree(self.temp_dir)

    def test_split_dataset(self):
        """测试数据集划分"""
        splitter = DatasetSplitter(
            str(self.images_dir), str(self.labels_dir), str(self.output_dir)
        )

        train_files, val_files = splitter.split_dataset(train_ratio=0.8, seed=42)

        # 验证划分比例
        assert len(train_files) == 8
        assert len(val_files) == 2

        # 验证文件是否复制
        assert (self.output_dir / "train" / "images").exists()
        assert (self.output_dir / "train" / "labels").exists()
        assert (self.output_dir / "val" / "images").exists()
        assert (self.output_dir / "val" / "labels").exists()

        # 验证yaml文件
        assert (self.output_dir / "data.yaml").exists()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
