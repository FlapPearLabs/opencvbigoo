"""
训练流程验证脚本
用少量数据测试训练流程是否正常
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


def test_labelme_to_yolo_conversion():
    """测试标注转换"""
    print("\n" + "=" * 50)
    print("测试: Labelme -> YOLO 格式转换")
    print("=" * 50)

    from src.utils.labelme_to_yolo import labelme_to_yolo

    json_dir = Path("D:/opencvbigoo/data/annotated")

    if not json_dir.exists():
        pytest.skip("标注目录不存在")

    json_files = list(json_dir.glob("*.json"))

    if len(json_files) == 0:
        pytest.skip("没有标注文件")

    print(f"找到 {len(json_files)} 个标注文件")

    # 转换
    output_dir = Path("D:/opencvbigoo/data/yolo_dataset")
    converted, skipped = labelme_to_yolo(str(json_dir), str(output_dir))

    print(f"转换结果: {converted} 成功, {skipped} 跳过")
    assert converted > 0


def test_data_yaml_creation():
    """测试数据配置文件创建"""
    print("\n" + "=" * 50)
    print("测试: 数据配置文件创建")
    print("=" * 50)

    from src.detection.train_yolo import prepare_data_yaml

    dataset_path = "D:/opencvbigoo/data/yolo_dataset"

    if not Path(dataset_path).exists():
        pytest.skip("数据集目录不存在")

    yaml_path = prepare_data_yaml(dataset_path)

    if yaml_path:
        print(f"✅ 数据配置文件创建成功: {yaml_path}")
        assert True
    else:
        print("❌ 数据配置文件创建失败")
        assert False, "数据配置文件创建失败"


def test_model_loading():
    """测试模型加载"""
    print("\n" + "=" * 50)
    print("测试: YOLO模型加载")
    print("=" * 50)

    try:
        import importlib

        ultralytics = importlib.import_module("ultralytics")
        YOLO = getattr(ultralytics, "YOLO")

        # 加载预训练模型
        model = YOLO("yolov8n.pt")
        print("✅ YOLOv8n 模型加载成功")

        # 检查GPU
        import torch

        if torch.cuda.is_available():
            print(f"✅ GPU可用: {torch.cuda.get_device_name(0)}")
        else:
            print("⚠️ GPU不可用，将使用CPU训练（较慢）")

        assert True
    except Exception as e:
        print(f"❌ 模型加载失败: {e}")
        assert False, f"模型加载失败: {e}"


def test_training_dry_run():
    """测试训练流程（1轮）"""
    print("\n" + "=" * 50)
    print("测试: 训练流程验证（1轮）")
    print("=" * 50)

    dataset_path = Path("D:/opencvbigoo/data/yolo_dataset")
    yaml_path = dataset_path / "data.yaml"
    train_images = dataset_path / "images" / "train"
    val_images = dataset_path / "images" / "val"

    if not yaml_path.exists():
        pytest.skip("数据配置文件不存在，跳过训练测试")
    if not train_images.exists() or not val_images.exists():
        pytest.skip("训练/验证图像目录不完整，跳过训练测试")

    try:
        import importlib

        ultralytics = importlib.import_module("ultralytics")
        YOLO = getattr(ultralytics, "YOLO")

        model = YOLO("yolov8n.pt")

        # 只训练1轮验证流程
        print("开始验证训练流程（1轮）...")
        results = model.train(
            data=str(yaml_path),
            epochs=1,
            batch=4,
            imgsz=640,
            project="data/models",
            name="test_run",
            exist_ok=True,
            device=0 if __import__("torch").cuda.is_available() else "cpu",
        )

        print("✅ 训练流程验证成功")
        assert True

    except Exception as e:
        print(f"❌ 训练流程验证失败: {e}")
        assert False, f"训练流程验证失败: {e}"


def run_validation():
    """运行所有验证"""
    print("\n" + "=" * 60)
    print(" " * 15 + "训练流程验证")
    print("=" * 60)

    tests = [
        ("模型加载", test_model_loading),
        ("标注转换", test_labelme_to_yolo_conversion),
        ("数据配置", test_data_yaml_creation),
        ("训练流程", test_training_dry_run),
    ]

    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"❌ {name} 测试异常: {e}")
            results.append((name, False))

    # 汇总
    print("\n" + "=" * 60)
    print("验证结果汇总")
    print("=" * 60)

    for name, result in results:
        status = "✅" if result else "❌"
        print(f"{status} {name}")

    passed = sum(1 for _, r in results if r)
    print(f"\n总计: {passed}/{len(results)} 通过")

    return passed == len(results)


if __name__ == "__main__":
    success = run_validation()
    sys.exit(0 if success else 1)
