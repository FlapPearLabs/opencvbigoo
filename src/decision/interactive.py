"""
决策引擎交互模块
实现半自动决策模式的用户交互界面
"""

from typing import Optional, Callable
from dataclasses import dataclass
from enum import Enum
from loguru import logger
import cv2
import numpy as np


class UserAction(Enum):
    """用户操作"""

    LIKE = "like"  # 点赞
    SKIP = "skip"  # 跳过
    NEXT = "next"  # 下一条
    PAUSE = "pause"  # 暂停
    EXIT = "exit"  # 退出


@dataclass
class InteractiveDecision:
    """交互式决策结果"""

    action: UserAction  # 用户操作
    auto_decision: bool  # 是否自动决策
    confidence: float  # 置信度
    reason: str  # 理由


class SemiAutoMode:
    """
    半自动决策模式
    高置信度自动处理，中置信度人工确认
    """

    def __init__(
        self,
        auto_like_threshold: float = 0.85,
        manual_confirm_threshold: float = 0.6,
        show_visualization: bool = True,
    ):
        """
        初始化半自动模式

        Args:
            auto_like_threshold: 自动点赞阈值
            manual_confirm_threshold: 人工确认阈值
            show_visualization: 是否显示可视化结果
        """
        self.auto_like_threshold = auto_like_threshold
        self.manual_confirm_threshold = manual_confirm_threshold
        self.show_visualization = show_visualization

        # 统计信息
        self.stats = {
            "auto_like": 0,
            "auto_skip": 0,
            "manual_like": 0,
            "manual_skip": 0,
            "total": 0,
        }

        logger.info(f"半自动模式初始化:")
        logger.info(f"  自动点赞阈值: {auto_like_threshold}")
        logger.info(f"  人工确认阈值: {manual_confirm_threshold}")

    def process(
        self,
        confidence: float,
        is_large: bool,
        image: np.ndarray = None,
        video_info: dict = None,
    ) -> InteractiveDecision:
        """
        处理单条视频

        Args:
            confidence: 检测置信度
            is_large: 是否检测到大胸
            image: 视频帧图像（用于可视化）
            video_info: 视频信息

        Returns:
            交互式决策结果
        """
        self.stats["total"] += 1

        # 自动决策（高置信度）
        if confidence >= self.auto_like_threshold and is_large:
            self.stats["auto_like"] += 1
            logger.info(f"🤖 自动点赞 (置信度: {confidence:.2f})")
            return InteractiveDecision(
                action=UserAction.LIKE,
                auto_decision=True,
                confidence=confidence,
                reason="高置信度自动决策",
            )

        # 自动跳过（低置信度且不是大胸）
        if confidence < self.manual_confirm_threshold and not is_large:
            self.stats["auto_skip"] += 1
            logger.info(f"🤖 自动跳过 (置信度: {confidence:.2f})")
            return InteractiveDecision(
                action=UserAction.SKIP,
                auto_decision=True,
                confidence=confidence,
                reason="低置信度自动跳过",
            )

        # 人工确认（中置信度）
        return self._manual_confirm(confidence, is_large, image, video_info)

    def _manual_confirm(
        self,
        confidence: float,
        is_large: bool,
        image: np.ndarray = None,
        video_info: dict = None,
    ) -> InteractiveDecision:
        """
        人工确认模式

        Args:
            confidence: 检测置信度
            is_large: 是否检测到大胸
            image: 视频帧图像
            video_info: 视频信息

        Returns:
            用户决策结果
        """
        # 显示信息
        print("\n" + "=" * 50)
        print("🎯 需要人工确认")
        print("=" * 50)

        if video_info:
            print(f"视频: {video_info.get('title', 'Unknown')}")
            print(f"作者: {video_info.get('author', 'Unknown')}")

        print(f"检测置信度: {confidence:.2f}")
        print(f"是否大胸: {'是' if is_large else '否/不确定'}")
        print(f"建议: {'👍 可能符合标准' if is_large else '❓ 需要判断'}")

        # 显示图像（如果有）
        if image is not None and self.show_visualization:
            display_img = image.copy()
            # 添加信息覆盖层
            h, w = display_img.shape[:2]
            overlay = display_img.copy()
            cv2.rectangle(overlay, (0, 0), (w, 120), (0, 0, 0), -1)
            cv2.addWeighted(overlay, 0.7, display_img, 0.3, 0, display_img)

            # 添加文字
            cv2.putText(
                display_img,
                f"Confidence: {confidence:.2f}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2,
            )
            cv2.putText(
                display_img,
                f"Large: {'Yes' if is_large else 'No'}",
                (10, 60),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0) if is_large else (0, 0, 255),
                2,
            )
            cv2.putText(
                display_img,
                "Press: [Y]Like [N]Skip [Q]Quit",
                (10, 90),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 255),
                2,
            )

            cv2.imshow("Semi-Auto Mode", display_img)

        # 等待用户输入
        print("\n操作选项:")
        print("  [Y/Enter] - 点赞并继续")
        print("  [N]       - 跳过并继续")
        print("  [S]       - 跳过并保存")
        print("  [P]       - 暂停")
        print("  [Q]       - 退出程序")
        print("-" * 50)

        if image is not None and self.show_visualization:
            # 使用OpenCV等待按键
            key = cv2.waitKey(0) & 0xFF
            cv2.destroyWindow("Semi-Auto Mode")

            if key == ord("y") or key == 13:  # Enter键
                action = UserAction.LIKE
                self.stats["manual_like"] += 1
            elif key == ord("n"):
                action = UserAction.SKIP
                self.stats["manual_skip"] += 1
            elif key == ord("s"):
                action = UserAction.SKIP
                self.stats["manual_skip"] += 1
                logger.info("已记录待处理帧（可扩展为保存至标注队列）")
            elif key == ord("p"):
                action = UserAction.PAUSE
            elif key == ord("q"):
                action = UserAction.EXIT
            else:
                action = UserAction.SKIP  # 默认跳过
                self.stats["manual_skip"] += 1
        else:
            # 命令行模式
            choice = input("选择操作 [Y/n/p/q]: ").strip().lower()

            if choice in ["y", "yes", ""]:
                action = UserAction.LIKE
                self.stats["manual_like"] += 1
            elif choice == "p":
                action = UserAction.PAUSE
            elif choice == "q":
                action = UserAction.EXIT
            else:
                action = UserAction.SKIP
                self.stats["manual_skip"] += 1

        logger.info(f"👤 人工决策: {action.value} (置信度: {confidence:.2f})")

        return InteractiveDecision(
            action=action, auto_decision=False, confidence=confidence, reason="人工确认"
        )

    def get_stats(self) -> dict:
        """获取统计信息"""
        total = self.stats["total"]
        if total == 0:
            return self.stats

        return {
            **self.stats,
            "auto_rate": (self.stats["auto_like"] + self.stats["auto_skip"]) / total,
            "manual_rate": (self.stats["manual_like"] + self.stats["manual_skip"])
            / total,
            "like_rate": (self.stats["auto_like"] + self.stats["manual_like"]) / total,
        }

    def print_stats(self):
        """打印统计信息"""
        stats = self.get_stats()
        print("\n" + "=" * 50)
        print("📊 半自动模式统计")
        print("=" * 50)
        print(f"总处理数: {stats['total']}")
        print(f"自动点赞: {stats['auto_like']}")
        print(f"自动跳过: {stats['auto_skip']}")
        print(f"人工点赞: {stats['manual_like']}")
        print(f"人工跳过: {stats['manual_skip']}")
        if "auto_rate" in stats:
            print(f"自动决策率: {stats['auto_rate'] * 100:.1f}%")
            print(f"点赞率: {stats['like_rate'] * 100:.1f}%")
        print("=" * 50)


class AutoMode:
    """
    全自动决策模式
    达到阈值自动点赞，无需人工干预
    """

    def __init__(self, like_threshold: float = 0.85, conservative: bool = True):
        """
        初始化全自动模式

        Args:
            like_threshold: 点赞阈值
            conservative: 是否保守模式
        """
        self.like_threshold = like_threshold
        self.conservative = conservative

        self.stats = {"liked": 0, "skipped": 0, "total": 0}

        logger.info(f"全自动模式初始化:")
        logger.info(f"  点赞阈值: {like_threshold}")
        logger.info(f"  保守模式: {conservative}")

    def process(self, confidence: float, is_large: bool) -> InteractiveDecision:
        """
        处理单条视频

        Args:
            confidence: 检测置信度
            is_large: 是否检测到大胸

        Returns:
            决策结果
        """
        self.stats["total"] += 1

        # 决策逻辑
        should_like = False

        if self.conservative:
            # 保守模式：必须同时满足高置信度和大胸
            should_like = confidence >= self.like_threshold and is_large
        else:
            # 激进模式：任一条件满足即可
            should_like = confidence >= self.like_threshold or is_large

        if should_like:
            self.stats["liked"] += 1
            logger.info(f"🤖 自动点赞 (置信度: {confidence:.2f})")
            return InteractiveDecision(
                action=UserAction.LIKE,
                auto_decision=True,
                confidence=confidence,
                reason="全自动决策：符合点赞条件",
            )
        else:
            self.stats["skipped"] += 1
            logger.info(f"🤖 自动跳过 (置信度: {confidence:.2f})")
            return InteractiveDecision(
                action=UserAction.SKIP,
                auto_decision=True,
                confidence=confidence,
                reason="全自动决策：不符合点赞条件",
            )

    def get_stats(self) -> dict:
        """获取统计信息"""
        total = self.stats["total"]
        if total == 0:
            return self.stats

        return {**self.stats, "like_rate": self.stats["liked"] / total}

    def print_stats(self):
        """打印统计信息"""
        stats = self.get_stats()
        print("\n" + "=" * 50)
        print("📊 全自动模式统计")
        print("=" * 50)
        print(f"总处理数: {stats['total']}")
        print(f"已点赞: {stats['liked']}")
        print(f"已跳过: {stats['skipped']}")
        if "like_rate" in stats:
            print(f"点赞率: {stats['like_rate'] * 100:.1f}%")
        print("=" * 50)


if __name__ == "__main__":
    # 测试半自动模式
    print("测试半自动模式...")

    mode = SemiAutoMode(auto_like_threshold=0.85, manual_confirm_threshold=0.6)

    # 模拟测试
    test_cases = [
        (0.92, True),  # 高置信度，自动点赞
        (0.45, False),  # 低置信度，自动跳过
        (0.72, True),  # 中置信度，需要确认
    ]

    for conf, is_large in test_cases:
        print(f"\n测试: 置信度={conf}, 大胸={is_large}")
        result = mode.process(conf, is_large)
        print(f"结果: {result.action.value}, 自动决策={result.auto_decision}")

    mode.print_stats()
