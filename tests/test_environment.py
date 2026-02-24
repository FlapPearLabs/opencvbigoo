"""
基础测试 - 验证环境安装
"""

import sys


def test_python_version():
    """测试Python版本"""
    print(f"Python版本: {sys.version}")
    assert sys.version_info >= (3, 8), "需要Python 3.8或更高版本"
    print("✅ Python版本检查通过")


def test_opencv_install():
    """测试OpenCV安装"""
    try:
        import cv2

        print(f"OpenCV版本: {cv2.__version__}")
        print("✅ OpenCV安装成功")
    except ImportError:
        print("❌ OpenCV安装失败")
        raise


def test_numpy_install():
    """测试NumPy安装"""
    try:
        import numpy as np

        print(f"NumPy版本: {np.__version__}")
        print("✅ NumPy安装成功")
    except ImportError:
        print("❌ NumPy安装失败")
        raise


def test_pytorch_install():
    """测试PyTorch安装"""
    try:
        import torch

        print(f"PyTorch版本: {torch.__version__}")
        print(f"CUDA可用: {torch.cuda.is_available()}")
        if torch.cuda.is_available():
            print(f"CUDA版本: {torch.version.cuda}")
        print("✅ PyTorch安装成功")
    except ImportError:
        print("❌ PyTorch安装失败")
        raise


def test_playwright_install():
    """测试Playwright安装"""
    try:
        from playwright.sync_api import sync_playwright

        print("✅ Playwright安装成功")
    except ImportError:
        print("❌ Playwright安装失败")
        raise


def test_ultralytics_install():
    """测试Ultralytics(YOLOv8)安装"""
    try:
        import ultralytics
        from ultralytics import YOLO

        print(f"Ultralytics版本: {ultralytics.__version__}")
        print("✅ Ultralytics安装成功")
    except ImportError:
        print("❌ Ultralytics安装失败")
        raise


def test_project_imports():
    """测试项目内部模块导入"""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

    try:
        from utils.logger import setup_logger
        from utils.config import load_config

        print("✅ 项目内部模块导入成功")
    except ImportError as e:
        print(f"❌ 项目内部模块导入失败: {e}")
        raise


if __name__ == "__main__":
    print("=" * 50)
    print("BigO项目环境测试")
    print("=" * 50)

    test_python_version()
    test_opencv_install()
    test_numpy_install()
    test_pytorch_install()
    test_playwright_install()
    test_ultralytics_install()
    test_project_imports()

    print("=" * 50)
    print("🎉 所有测试通过！环境配置正确。")
    print("=" * 50)
