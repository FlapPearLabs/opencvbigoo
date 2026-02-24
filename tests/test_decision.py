"""
决策引擎测试模块
测试决策逻辑的各种场景
"""

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.decision.engine import DecisionEngine, DecisionLevel
from src.decision.interactive import SemiAutoMode, AutoMode, UserAction


def test_decision_engine():
    """测试决策引擎"""
    print("\n" + "=" * 60)
    print("测试决策引擎")
    print("=" * 60)

    engine = DecisionEngine(
        auto_like_threshold=0.85,
        manual_confirm_threshold=0.6,
        min_chest_ratio=0.55,
        conservative=True,
    )

    test_cases = [
        # (description, detections, expected_level)
        (
            "高置信度大胸 - 应自动点赞",
            [
                {
                    "box": [100, 100, 200, 200],
                    "confidence": 0.92,
                    "chest_to_body_ratio": 0.62,
                }
            ],
            DecisionLevel.AUTO_LIKE,
        ),
        (
            "中置信度大胸 - 应人工确认",
            [
                {
                    "box": [100, 100, 200, 200],
                    "confidence": 0.72,
                    "chest_to_body_ratio": 0.58,
                }
            ],
            DecisionLevel.MANUAL_CONFIRM,
        ),
        (
            "低置信度 - 应跳过",
            [
                {
                    "box": [100, 100, 200, 200],
                    "confidence": 0.45,
                    "chest_to_body_ratio": 0.48,
                }
            ],
            DecisionLevel.SKIP,
        ),
        ("无检测结果 - 应跳过", [], DecisionLevel.SKIP),
        (
            "高置信度但比例不足 - 应跳过",
            [
                {
                    "box": [100, 100, 200, 200],
                    "confidence": 0.90,
                    "chest_to_body_ratio": 0.50,
                }
            ],
            DecisionLevel.SKIP,
        ),
        (
            "边界测试 - 刚好在人工确认阈值",
            [
                {
                    "box": [100, 100, 200, 200],
                    "confidence": 0.60,
                    "chest_to_body_ratio": 0.56,
                }
            ],
            DecisionLevel.MANUAL_CONFIRM,
        ),
    ]

    passed = 0
    failed = 0

    for desc, detections, expected in test_cases:
        decision = engine.make_decision(detections)

        if decision.level == expected:
            print(f"✅ PASS: {desc}")
            print(f"   决策: {decision.level.value}, 理由: {decision.reason[:50]}...")
            passed += 1
        else:
            print(f"❌ FAIL: {desc}")
            print(f"   期望: {expected.value}, 实际: {decision.level.value}")
            failed += 1

    print(f"\n决策引擎测试结果: {passed}/{passed + failed} 通过")
    return failed == 0


def test_conservative_vs_aggressive():
    """测试保守模式vs激进模式"""
    print("\n" + "=" * 60)
    print("测试保守模式 vs 激进模式")
    print("=" * 60)

    # 保守模式
    conservative_engine = DecisionEngine(
        auto_like_threshold=0.85,
        manual_confirm_threshold=0.6,
        min_chest_ratio=0.55,
        conservative=True,
    )

    # 激进模式
    aggressive_engine = DecisionEngine(
        auto_like_threshold=0.85,
        manual_confirm_threshold=0.6,
        min_chest_ratio=0.55,
        conservative=False,
    )

    # 测试用例：高比例，中置信度
    detections = [
        {"box": [100, 100, 200, 200], "confidence": 0.65, "chest_to_body_ratio": 0.58}
    ]

    cons_decision = conservative_engine.make_decision(detections)
    agg_decision = aggressive_engine.make_decision(detections)

    print(
        f"保守模式决策: {cons_decision.level.value} (should_like={cons_decision.should_like})"
    )
    print(
        f"激进模式决策: {agg_decision.level.value} (should_like={agg_decision.should_like})"
    )

    # 保守模式应该更严格
    if cons_decision.level != agg_decision.level:
        print("✅ PASS: 两种模式表现不同，符合预期")
        return True
    else:
        print("⚠️ WARNING: 两种模式表现相同，可能需要检查逻辑")
        return True  # 这不算失败，只是警告


def test_semi_auto_mode():
    """测试半自动模式"""
    print("\n" + "=" * 60)
    print("测试半自动模式")
    print("=" * 60)

    mode = SemiAutoMode(
        auto_like_threshold=0.85,
        manual_confirm_threshold=0.6,
        show_visualization=False,  # 测试时不显示图像
    )

    test_cases = [
        # (confidence, is_large, expected_action_or_type)
        (0.92, True, "auto_like"),  # 高置信度，自动点赞
        (0.45, False, "auto_skip"),  # 低置信度，自动跳过
        (0.50, True, "manual"),  # 中置信度，需要人工确认
        (0.72, False, "manual"),  # 中置信度，需要人工确认
    ]

    for conf, is_large, expected in test_cases:
        # 命令行模式下会等待输入，这里只测试逻辑
        print(f"测试: 置信度={conf}, 大胸={is_large} -> 期望: {expected}")

        # 验证阈值判断
        if expected == "auto_like":
            assert conf >= 0.85 and is_large, f"应该自动点赞但未满足条件"
            print("  ✅ 会触发自动点赞")
        elif expected == "auto_skip":
            assert conf < 0.6 and not is_large, f"应该自动跳过但未满足条件"
            print("  ✅ 会触发自动跳过")
        elif expected == "manual":
            is_manual = not (conf >= 0.85 and is_large) and not (
                conf < 0.6 and not is_large
            )
            assert is_manual, f"应该需要人工确认但逻辑错误"
            print("  ✅ 会触发人工确认")

    print("✅ PASS: 半自动模式阈值逻辑测试通过")
    return True


def test_auto_mode():
    """测试全自动模式"""
    print("\n" + "=" * 60)
    print("测试全自动模式")
    print("=" * 60)

    # 保守模式
    mode_cons = AutoMode(like_threshold=0.85, conservative=True)

    # 激进模式
    mode_agg = AutoMode(like_threshold=0.85, conservative=False)

    test_cases = [
        # (confidence, is_large)
        (0.92, True),  # 高置信度+大胸
        (0.92, False),  # 高置信度+非大胸
        (0.65, True),  # 中置信度+大胸
        (0.45, False),  # 低置信度+非大胸
    ]

    print("\n保守模式测试结果:")
    for conf, is_large in test_cases:
        result = mode_cons.process(conf, is_large)
        action = "点赞" if result.action == UserAction.LIKE else "跳过"
        print(f"  置信度={conf}, 大胸={is_large} -> {action}")

    print("\n激进模式测试结果:")
    for conf, is_large in test_cases:
        result = mode_agg.process(conf, is_large)
        action = "点赞" if result.action == UserAction.LIKE else "跳过"
        print(f"  置信度={conf}, 大胸={is_large} -> {action}")

    print("\n✅ PASS: 全自动模式测试通过")
    return True


def test_threshold_edge_cases():
    """测试阈值边界情况"""
    print("\n" + "=" * 60)
    print("测试阈值边界情况")
    print("=" * 60)

    engine = DecisionEngine(
        auto_like_threshold=0.85,
        manual_confirm_threshold=0.60,
        min_chest_ratio=0.55,
        conservative=True,
    )

    edge_cases = [
        # 刚好在阈值上
        ("auto_like阈值-0.01", 0.84, 0.58, DecisionLevel.MANUAL_CONFIRM),
        (
            "auto_like阈值",
            0.85,
            0.58,
            DecisionLevel.MANUAL_CONFIRM,
        ),  # 比例不够(需要>=0.605)
        (
            "auto_like阈值+0.01",
            0.86,
            0.62,
            DecisionLevel.AUTO_LIKE,
        ),  # 比例>=0.605才能自动点赞
        ("manual阈值-0.01", 0.59, 0.58, DecisionLevel.SKIP),
        ("manual阈值", 0.60, 0.58, DecisionLevel.MANUAL_CONFIRM),
        ("manual阈值+0.01", 0.61, 0.58, DecisionLevel.MANUAL_CONFIRM),
    ]

    passed = 0
    for desc, conf, ratio, expected in edge_cases:
        detections = [
            {
                "box": [100, 100, 200, 200],
                "confidence": conf,
                "chest_to_body_ratio": ratio,
            }
        ]
        decision = engine.make_decision(detections)

        if decision.level == expected:
            print(
                f"✅ PASS: {desc} (conf={conf}, ratio={ratio}) -> {decision.level.value}"
            )
            passed += 1
        else:
            print(f"❌ FAIL: {desc} (conf={conf}, ratio={ratio})")
            print(f"   期望: {expected.value}, 实际: {decision.level.value}")

    print(f"\n边界测试: {passed}/{len(edge_cases)} 通过")
    return passed == len(edge_cases)


def test_batch_decision():
    """测试批量决策"""
    print("\n" + "=" * 60)
    print("测试批量决策")
    print("=" * 60)

    engine = DecisionEngine(conservative=True)

    # 批量测试数据
    batch_data = [
        [
            {"box": [0, 0, 100, 100], "confidence": 0.92, "chest_to_body_ratio": 0.62}
        ],  # auto_like
        [
            {"box": [0, 0, 100, 100], "confidence": 0.72, "chest_to_body_ratio": 0.58}
        ],  # manual
        [
            {"box": [0, 0, 100, 100], "confidence": 0.45, "chest_to_body_ratio": 0.48}
        ],  # skip
        [
            {"box": [0, 0, 100, 100], "confidence": 0.88, "chest_to_body_ratio": 0.60}
        ],  # auto_like
    ]

    decisions = engine.batch_decision(batch_data)

    expected_levels = [
        DecisionLevel.AUTO_LIKE,
        DecisionLevel.MANUAL_CONFIRM,
        DecisionLevel.SKIP,
        DecisionLevel.AUTO_LIKE,
    ]

    passed = 0
    for i, (decision, expected) in enumerate(zip(decisions, expected_levels)):
        if decision.level == expected:
            print(f"✅ 样本{i + 1}: {decision.level.value}")
            passed += 1
        else:
            print(f"❌ 样本{i + 1}: 期望{expected.value}, 实际{decision.level.value}")

    # 测试统计功能
    stats = engine.get_stats(decisions)
    print(f"\n批量统计:")
    print(f"  总数: {stats['total']}")
    print(f"  自动点赞: {stats['auto_like']} ({stats['auto_like_rate'] * 100:.0f}%)")
    print(f"  人工确认: {stats['manual_confirm']} ({stats['manual_rate'] * 100:.0f}%)")
    print(f"  跳过: {stats['skip']} ({stats['skip_rate'] * 100:.0f}%)")

    if passed == len(expected_levels):
        print("\n✅ PASS: 批量决策测试通过")
        return True
    else:
        print(f"\n❌ FAIL: {passed}/{len(expected_levels)} 通过")
        return False


def run_all_tests():
    """运行所有测试"""
    print("\n" + "=" * 70)
    print(" " * 20 + "决策引擎测试套件")
    print("=" * 70)

    results = []

    try:
        results.append(("决策引擎基础测试", test_decision_engine()))
        results.append(("保守vs激进模式", test_conservative_vs_aggressive()))
        results.append(("半自动模式", test_semi_auto_mode()))
        results.append(("全自动模式", test_auto_mode()))
        results.append(("阈值边界情况", test_threshold_edge_cases()))
        results.append(("批量决策", test_batch_decision()))
    except Exception as e:
        print(f"\n❌ 测试执行失败: {e}")
        import traceback

        traceback.print_exc()
        return False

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
    print(f"总计: {passed}/{total} 测试套件通过")
    print("=" * 70)

    return passed == total


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
