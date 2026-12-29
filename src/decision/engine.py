"""
决策引擎模块
整合检测结果，做出是否点赞的决策
"""

from typing import List, Dict, Tuple
from dataclasses import dataclass
from enum import Enum
from loguru import logger


class DecisionLevel(Enum):
    """决策等级"""

    AUTO_LIKE = "auto_like"  # 自动点赞（高置信度）
    MANUAL_CONFIRM = "manual"  # 人工确认（中置信度）
    SKIP = "skip"  # 跳过（低置信度）


@dataclass
class DetectionResult:
    """检测结果"""

    box: List[float]  # 边界框 [x1, y1, x2, y2]
    confidence: float  # 置信度 0-1
    chest_ratio: float  # 胸部比例
    is_large: bool  # 是否大胸


@dataclass
class Decision:
    """决策结果"""

    level: DecisionLevel  # 决策等级
    should_like: bool  # 是否应该点赞
    confidence: float  # 总体置信度
    reason: str  # 决策理由
    detections: List[DetectionResult]  # 检测详情


class DecisionEngine:
    """
    决策引擎
    根据检测结果和策略做出决策
    """

    def __init__(
        self,
        auto_like_threshold: float = 0.85,  # 自动点赞阈值
        manual_confirm_threshold: float = 0.6,  # 人工确认阈值
        min_chest_ratio: float = 0.55,  # 最小胸部比例
        conservative: bool = True,  # 保守模式
    ):
        """
        初始化决策引擎

        Args:
            auto_like_threshold: 自动点赞置信度阈值
            manual_confirm_threshold: 人工确认置信度阈值
            min_chest_ratio: 判定大胸的最小比例
            conservative: 是否使用保守策略（宁可漏过不误点）
        """
        self.auto_like_threshold = auto_like_threshold
        self.manual_confirm_threshold = manual_confirm_threshold
        self.min_chest_ratio = min_chest_ratio
        self.conservative = conservative

        logger.info(f"决策引擎初始化:")
        logger.info(f"  自动点赞阈值: {auto_like_threshold}")
        logger.info(f"  人工确认阈值: {manual_confirm_threshold}")
        logger.info(f"  最小胸部比例: {min_chest_ratio}")
        logger.info(f"  保守模式: {conservative}")

    def make_decision(self, detections: List[Dict], *, min_ratio: float | None = None) -> Decision:
        """
        根据检测结果做出决策

        Args:
            detections: 检测结果列表

        Returns:
            决策结果
        """
        if not detections:
            return Decision(
                level=DecisionLevel.SKIP,
                should_like=False,
                confidence=0.0,
                reason="未检测到人体",
                detections=[],
            )

        minimum = self.min_chest_ratio if min_ratio is None else min_ratio
        auto_minimum = self.min_chest_ratio * 1.1 if min_ratio is None else min_ratio
        # 转换检测结果
        results = []
        for det in detections:
            result = DetectionResult(
                box=det.get("box", [0, 0, 0, 0]),
                confidence=det.get("confidence", 0),
                chest_ratio=det.get("chest_to_body_ratio", 0),
                is_large=det.get("chest_to_body_ratio", 0) >= minimum,
            )
            results.append(result)

        # 找出最佳检测（胸部比例最大的）
        best_result = max(results, key=lambda r: r.chest_ratio)

        # 计算总体置信度
        avg_confidence = sum(r.confidence for r in results) / len(results)
        max_ratio = max(r.chest_ratio for r in results)

        # 判断是否为大胸
        has_large_breast = any(r.is_large for r in results)

        # 保守策略决策
        if self.conservative:
            # 保守策略：必须同时满足多个条件
            if (
                has_large_breast
                and best_result.confidence >= self.auto_like_threshold
                and best_result.chest_ratio >= auto_minimum
            ):
                return Decision(
                    level=DecisionLevel.AUTO_LIKE,
                    should_like=True,
                    confidence=best_result.confidence,
                    reason=f"高置信度大胸检测 (比例:{best_result.chest_ratio:.2f}, 置信度:{best_result.confidence:.2f})",
                    detections=results,
                )
            elif (
                has_large_breast
                and best_result.confidence >= self.manual_confirm_threshold
            ):
                return Decision(
                    level=DecisionLevel.MANUAL_CONFIRM,
                    should_like=False,  # 需要人工确认
                    confidence=best_result.confidence,
                    reason=f"中置信度，建议人工确认 (比例:{best_result.chest_ratio:.2f}, 置信度:{best_result.confidence:.2f})",
                    detections=results,
                )
            else:
                return Decision(
                    level=DecisionLevel.SKIP,
                    should_like=False,
                    confidence=best_result.confidence,
                    reason=f"未达到大胸标准或置信度不足 (比例:{best_result.chest_ratio:.2f}, 置信度:{best_result.confidence:.2f})",
                    detections=results,
                )
        else:
            # 激进策略：任一条件满足即可
            if has_large_breast or best_result.confidence >= self.auto_like_threshold:
                return Decision(
                    level=DecisionLevel.AUTO_LIKE,
                    should_like=True,
                    confidence=best_result.confidence,
                    reason=f"激进策略：检测到目标 (比例:{best_result.chest_ratio:.2f})",
                    detections=results,
                )
            else:
                return Decision(
                    level=DecisionLevel.SKIP,
                    should_like=False,
                    confidence=best_result.confidence,
                    reason="未检测到目标",
                    detections=results,
                )

    def batch_decision(self, results_list: List[List[Dict]]) -> List[Decision]:
        """
        批量决策

        Args:
            results_list: 多个检测结果列表

        Returns:
            决策结果列表
        """
        return [self.make_decision(results) for results in results_list]

    def get_stats(self, decisions: List[Decision]) -> Dict:
        """
        获取决策统计

        Args:
            decisions: 决策列表

        Returns:
            统计信息
        """
        total = len(decisions)
        auto_like = sum(1 for d in decisions if d.level == DecisionLevel.AUTO_LIKE)
        manual = sum(1 for d in decisions if d.level == DecisionLevel.MANUAL_CONFIRM)
        skip = sum(1 for d in decisions if d.level == DecisionLevel.SKIP)

        return {
            "total": total,
            "auto_like": auto_like,
            "auto_like_rate": auto_like / total if total > 0 else 0,
            "manual_confirm": manual,
            "manual_rate": manual / total if total > 0 else 0,
            "skip": skip,
            "skip_rate": skip / total if total > 0 else 0,
            "avg_confidence": sum(d.confidence for d in decisions) / total
            if total > 0
            else 0,
        }


if __name__ == "__main__":
    # 测试
    engine = DecisionEngine(conservative=True)

    # 测试案例1：高置信度大胸
    detections1 = [
        {"box": [100, 100, 200, 200], "confidence": 0.92, "chest_to_body_ratio": 0.62}
    ]

    decision1 = engine.make_decision(detections1)
    print(f"\n测试1 - 高置信度大胸:")
    print(f"  决策: {decision1.level.value}")
    print(f"  是否点赞: {decision1.should_like}")
    print(f"  理由: {decision1.reason}")

    # 测试案例2：中置信度
    detections2 = [
        {"box": [100, 100, 200, 200], "confidence": 0.72, "chest_to_body_ratio": 0.58}
    ]

    decision2 = engine.make_decision(detections2)
    print(f"\n测试2 - 中置信度:")
    print(f"  决策: {decision2.level.value}")
    print(f"  是否点赞: {decision2.should_like}")
    print(f"  理由: {decision2.reason}")

    # 测试案例3：低置信度
    detections3 = [
        {"box": [100, 100, 200, 200], "confidence": 0.45, "chest_to_body_ratio": 0.48}
    ]

    decision3 = engine.make_decision(detections3)
    print(f"\n测试3 - 低置信度:")
    print(f"  决策: {decision3.level.value}")
    print(f"  是否点赞: {decision3.should_like}")
    print(f"  理由: {decision3.reason}")
