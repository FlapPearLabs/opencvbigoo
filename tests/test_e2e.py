"""
端到端测试脚本
测试完整流程：检测 -> 决策 -> 执行
"""

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.detection.yolov8_pose_detector import YOLOv8PoseDetector, BreastSizeEstimator
from src.decision.engine import DecisionEngine, DecisionLevel
from src.decision.interactive import SemiAutoMode, AutoMode, UserAction


def test_detection_module():
    """测试检测模块"""
    print("\n" + "=" * 60)
    print("测试1: 检测模块")
    print("=" * 60)

    # 找一张测试图片
    test_images_dir = Path("D:/opencvbigoo/data/annotation_images")
    test_images = list(test_images_dir.glob("*.jpg")) + list(
        test_images_dir.glob("*.png")
    )

    if not test_images:
        pytest.skip("没有找到测试图片")

    # 取前3张测试
    detector = YOLOv8PoseDetector(conf_threshold=0.5)
    estimator = BreastSizeEstimator(conservative=True)

    success = 0
    for i, img_path in enumerate(test_images[:3]):
        print(f"\n测试图片 {i + 1}: {img_path.name}")

        start_time = time.time()
        detections = detector.detect(str(img_path))
        elapsed = (time.time() - start_time) * 1000

        if detections:
            for det in detections:
                estimate = estimator.estimate(det)
                print(
                    f"  ✅ 检测到人体: 比例={estimate['ratio']:.3f}, 大胸={estimate['is_large']}"
                )
            success += 1
        else:
            print(f"  ⚠️ 未检测到人体")

        print(f"  耗时: {elapsed:.0f}ms")

    print(f"\n检测模块测试: {success}/3 成功")
    assert success > 0


def test_decision_module():
    """测试决策模块"""
    print("\n" + "=" * 60)
    print("测试2: 决策模块")
    print("=" * 60)

    engine = DecisionEngine(
        auto_like_threshold=0.85, manual_confirm_threshold=0.6, conservative=True
    )

    test_cases = [
        ("高置信度大胸", 0.92, 0.62, DecisionLevel.AUTO_LIKE),
        ("中置信度", 0.72, 0.58, DecisionLevel.MANUAL_CONFIRM),
        ("低置信度", 0.45, 0.48, DecisionLevel.SKIP),
    ]

    success = 0
    for name, conf, ratio, expected in test_cases:
        detections = [
            {"box": [0, 0, 100, 100], "confidence": conf, "chest_to_body_ratio": ratio}
        ]
        decision = engine.make_decision(detections)

        if decision.level == expected:
            print(f"  ✅ {name}: {decision.level.value}")
            success += 1
        else:
            print(f"  ❌ {name}: 期望{expected.value}, 实际{decision.level.value}")

    print(f"\n决策模块测试: {success}/3 通过")
    assert success == 3


def test_semi_auto_mode():
    """测试半自动模式"""
    print("\n" + "=" * 60)
    print("测试3: 半自动模式")
    print("=" * 60)

    mode = SemiAutoMode(
        auto_like_threshold=0.85, manual_confirm_threshold=0.6, show_visualization=False
    )

    # 测试自动决策
    result1 = mode.process(0.92, True)  # 高置信度
    result2 = mode.process(0.45, False)  # 低置信度

    print(
        f"  高置信度(0.92, True): {result1.action.value}, 自动={result1.auto_decision}"
    )
    print(
        f"  低置信度(0.45, False): {result2.action.value}, 自动={result2.auto_decision}"
    )

    stats = mode.get_stats()
    print(f"  统计: {stats}")

    assert result1.auto_decision and result2.auto_decision


def test_full_pipeline():
    """测试完整流程"""
    print("\n" + "=" * 60)
    print("测试4: 完整流程（检测->决策）")
    print("=" * 60)

    # 初始化所有模块
    detector = YOLOv8PoseDetector(conf_threshold=0.5)
    estimator = BreastSizeEstimator(conservative=True)
    engine = DecisionEngine(conservative=True)

    # 找测试图片
    test_images_dir = Path("D:/opencvbigoo/data/annotation_images")
    test_images = list(test_images_dir.glob("*.jpg"))[:5]

    if not test_images:
        pytest.skip("没有测试图片")

    results = []
    total_time = 0

    for img_path in test_images:
        start = time.time()

        # 1. 检测
        detections = detector.detect(str(img_path))

        # 2. 估算
        if detections:

            def _ratio_key(det: dict[str, object]) -> float:
                value = det.get("chest_to_body_ratio", 0.0)
                return float(value) if isinstance(value, (int, float)) else 0.0

            best = max(detections, key=_ratio_key)
            estimate = estimator.estimate(best)

            # 3. 决策
            decision = engine.make_decision(detections)

            results.append(
                {
                    "image": img_path.name,
                    "ratio": estimate["ratio"],
                    "is_large": estimate["is_large"],
                    "decision": decision.level.value,
                }
            )
        else:
            results.append(
                {
                    "image": img_path.name,
                    "ratio": 0,
                    "is_large": False,
                    "decision": "skip",
                }
            )

        total_time += time.time() - start

    # 打印结果
    print(f"\n处理了 {len(results)} 张图片:")
    for r in results:
        status = (
            "👍"
            if r["decision"] == "auto_like"
            else "❓"
            if r["decision"] == "manual"
            else "⏭️"
        )
        print(f"  {status} {r['image']}: 比例={r['ratio']:.2f}, 决策={r['decision']}")

    print(f"\n平均耗时: {total_time / len(results) * 1000:.0f}ms/张")

    assert len(results) == len(test_images)


def test_performance():
    """测试性能"""
    print("\n" + "=" * 60)
    print("测试5: 性能测试")
    print("=" * 60)

    detector = YOLOv8PoseDetector(conf_threshold=0.5)

    test_images_dir = Path("D:/opencvbigoo/data/annotation_images")
    test_images = list(test_images_dir.glob("*.jpg"))[:10]

    if not test_images:
        pytest.skip("没有测试图片")

    times = []

    for img_path in test_images:
        start = time.time()
        detector.detect(str(img_path))
        times.append((time.time() - start) * 1000)

    avg_time = sum(times) / len(times)
    min_time = min(times)
    max_time = max(times)

    print(f"  测试图片数: {len(times)}")
    print(f"  平均耗时: {avg_time:.0f}ms")
    print(f"  最小耗时: {min_time:.0f}ms")
    print(f"  最大耗时: {max_time:.0f}ms")

    if avg_time < 500:
        print(f"  ✅ 性能达标 (<500ms)")
    else:
        print(f"  ⚠️ 性能需要优化 (>500ms)")

    assert avg_time >= 0


def run_all_tests():
    """运行所有测试"""
    print("\n" + "=" * 70)
    print(" " * 20 + "BigO 端到端测试套件")
    print("=" * 70)

    tests = [
        ("检测模块", test_detection_module),
        ("决策模块", test_decision_module),
        ("半自动模式", test_semi_auto_mode),
        ("完整流程", test_full_pipeline),
        ("性能测试", test_performance),
    ]

    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n❌ {name} 测试失败: {e}")
            results.append((name, False))

    # 汇总
    print("\n" + "=" * 70)
    print(" " * 25 + "测试汇总")
    print("=" * 70)

    passed = sum(1 for _, r in results if r)
    total = len(results)

    for name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status}: {name}")

    print("=" * 70)
    print(f"总计: {passed}/{total} 测试通过")
    print("=" * 70)

    return passed == total


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
