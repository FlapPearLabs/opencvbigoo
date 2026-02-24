"""
短视频平台自动化控制器
集成浏览器、检测、决策模块
"""

import time
import tempfile
from pathlib import Path
from typing import Optional
from enum import Enum
from loguru import logger

from src.browser.controller import BrowserController
from src.detection.yolov8_pose_detector import YOLOv8PoseDetector, BreastSizeEstimator
from src.decision.engine import DecisionEngine, Decision
from src.decision.interactive import SemiAutoMode, AutoMode, UserAction


class Platform(Enum):
    """支持的平台"""

    DOUYIN = "douyin"  # 抖音网页版
    BILIBILI = "bilibili"  # B站
    TIKTOK = "tiktok"  # TikTok


class ShortVideoController:
    """
    短视频自动化控制器
    整合浏览器、检测、决策模块
    """

    # 平台配置
    PLATFORM_CONFIG = {
        Platform.DOUYIN: {
            "url": "https://www.douyin.com",
            "like_buttons": [
                'div[data-e2e="like-icon"]',
                'button[data-e2e="like-icon"]',
                '[aria-label*="赞"]',
            ],
            "next_button": None,  # 抖音用键盘下箭头
            "video_container": "video",
        },
        Platform.BILIBILI: {
            "url": "https://www.bilibili.com",
            "like_button": ".video-like",
            "next_button": ".next-play",
            "video_container": "video",
        },
    }

    def __init__(
        self,
        platform: Platform = Platform.DOUYIN,
        mode: str = "semi",
        headless: bool = False,
        auto_like_threshold: float = 0.85,
        manual_confirm_threshold: float = 0.6,
        per_video_window_seconds: float = 8.0,
        capture_interval_seconds: float = 1.0,
        cleanup_every_n_captures: int = 20,
        max_cache_files: int = 120,
    ):
        """
        初始化控制器

        Args:
            platform: 目标平台
            mode: 运行模式 (semi/auto)
            headless: 是否无头模式
            auto_like_threshold: 自动点赞阈值
            manual_confirm_threshold: 人工确认阈值
            per_video_window_seconds: 单条视频检测窗口（秒）
            capture_interval_seconds: 截图检测目标间隔（秒）
            cleanup_every_n_captures: 每多少次截图触发一次缓存清理
            max_cache_files: 缓存最多保留文件数
        """
        self.platform = platform
        self.mode = mode
        self.headless = headless

        # 初始化各模块
        self.browser = BrowserController(headless=headless)
        self.detector = YOLOv8PoseDetector(conf_threshold=0.5)
        self.estimator = BreastSizeEstimator(conservative=True)
        self.decision_engine = DecisionEngine(
            auto_like_threshold=auto_like_threshold,
            manual_confirm_threshold=manual_confirm_threshold,
            conservative=True,
        )

        # 交互模式
        if mode == "semi":
            self.interactive = SemiAutoMode(
                auto_like_threshold=auto_like_threshold,
                manual_confirm_threshold=manual_confirm_threshold,
                show_visualization=True,
            )
        else:
            self.interactive = AutoMode(
                like_threshold=auto_like_threshold, conservative=True
            )

        # 统计信息
        self.stats = {
            "total_videos": 0,
            "liked": 0,
            "skipped": 0,
            "errors": 0,
            "captures": 0,
        }

        # 临时目录
        self.temp_dir = Path(tempfile.mkdtemp())
        self.per_video_window_seconds = max(1.0, float(per_video_window_seconds))
        self.capture_interval_seconds = max(0.1, float(capture_interval_seconds))
        self.cleanup_every_n_captures = max(1, int(cleanup_every_n_captures))
        self.max_cache_files = max(10, int(max_cache_files))
        self._last_infer_seconds = 0.0

        logger.info(f"短视频控制器初始化: 平台={platform.value}, 模式={mode}")
        logger.info(f"  单视频检测窗口: {self.per_video_window_seconds}s")
        logger.info(f"  截图检测间隔: {self.capture_interval_seconds}s")
        logger.info(
            f"  缓存清理策略: 每{self.cleanup_every_n_captures}次截图清理，最多{self.max_cache_files}张"
        )
        logger.info(f"  临时截图目录: {self.temp_dir}")

    def start(self) -> bool:
        """启动系统"""
        logger.info("🚀 启动系统...")

        # 启动浏览器
        if not self.browser.start():
            logger.error("浏览器启动失败")
            return False

        # 导航到平台
        config = self.PLATFORM_CONFIG.get(self.platform)
        if config:
            url = config.get("url")
            if not isinstance(url, str):
                logger.error("平台配置缺少有效url")
                return False
            if not self.browser.navigate(url):
                logger.error(f"无法访问 {url}")
                return False

        logger.info("✅ 系统启动成功")
        logger.info("⚠️ 请手动登录账号，登录后按回车继续...")
        input()

        return True

    def capture_frame(self) -> Optional[str]:
        """
        捕获当前视频帧

        Returns:
            截图路径
        """
        screenshot_path = str(self.temp_dir / f"frame_{int(time.time() * 1000)}.png")

        if self.browser.screenshot(screenshot_path):
            self.stats["captures"] += 1
            if self.stats["captures"] % self.cleanup_every_n_captures == 0:
                self.cleanup_temp_frames()
            return screenshot_path
        return None

    def cleanup_temp_frames(self):
        """按数量限制清理最旧截图，避免缓存占用过高"""
        if not self.temp_dir.exists():
            return

        frames = sorted(
            self.temp_dir.glob("frame_*.png"),
            key=lambda p: p.stat().st_mtime,
        )
        overflow = len(frames) - self.max_cache_files
        if overflow <= 0:
            return

        for old_file in frames[:overflow]:
            old_file.unlink(missing_ok=True)

        logger.debug(f"清理截图缓存: 删除{overflow}张，保留{self.max_cache_files}张")

    def _delete_frame_file(self, image_path: Optional[str]):
        """删除单张截图（处理完立即清理）"""
        if not image_path:
            return
        try:
            Path(image_path).unlink(missing_ok=True)
        except Exception as e:
            logger.debug(f"删除截图失败: {e}")

    def _wait_for_next_capture(self):
        """根据推理耗时控制采样节奏，防止截图过密"""
        sleep_seconds = max(
            0.0, self.capture_interval_seconds - self._last_infer_seconds
        )
        if sleep_seconds > 0:
            time.sleep(sleep_seconds)

    def _interactive_process(self, confidence: float, is_large: bool, image):
        """根据模式执行交互决策"""
        if isinstance(self.interactive, SemiAutoMode):
            return self.interactive.process(
                confidence=confidence,
                is_large=is_large,
                image=image,
                video_info={},
            )

        return self.interactive.process(confidence=confidence, is_large=is_large)

    def detect_and_decide(
        self, image_path: str
    ) -> tuple[Optional[Decision], Optional[dict[str, object]]]:
        """
        检测并决策

        Args:
            image_path: 图片路径

        Returns:
            (decision, detection_result)
        """
        # 检测
        detections = self.detector.detect(image_path)

        if not detections:
            return None, None

        # 估算尺寸
        def _ratio(d: dict[str, object]) -> float:
            v = d.get("chest_to_body_ratio", 0.0)
            return float(v) if isinstance(v, (int, float)) else 0.0

        best_detection = max(detections, key=_ratio)
        estimate = self.estimator.estimate(best_detection)

        # 决策
        decision = self.decision_engine.make_decision(detections)

        return decision, estimate

    def like_video(self) -> bool:
        """
        点赞当前视频

        Returns:
            是否成功
        """
        config = self.PLATFORM_CONFIG.get(self.platform)
        if not config:
            logger.error("未知平台")
            return False

        try:
            # 尝试点击点赞按钮（多选择器回退）
            like_selectors = config.get("like_buttons") or []
            if isinstance(like_selectors, str):
                like_selectors = [like_selectors]
            for like_selector in like_selectors:
                if self.browser.click(like_selector):
                    logger.info(f"👍 点赞成功 (selector={like_selector})")
                    return True

            # 备用方案：按键盘L键（很多平台支持）
            page = self.browser.page
            if page is None:
                logger.error("浏览器页面不存在")
                return False
            page.keyboard.press("l")
            logger.info("👍 点赞成功 (键盘)")
            return True

        except Exception as e:
            logger.error(f"点赞失败: {e}")
            return False

    def next_video(self) -> bool:
        """
        切换到下一条视频

        Returns:
            是否成功
        """
        try:
            page = self.browser.page
            if page is None:
                logger.error("浏览器页面不存在")
                return False

            # 抖音优先尝试键盘，再回退鼠标滚轮
            page.keyboard.press("ArrowDown")
            time.sleep(0.4)
            page.mouse.wheel(0, 900)
            time.sleep(0.4)
            logger.info("⏭️ 切换到下一条")
            return True

        except Exception as e:
            logger.error(f"切换失败: {e}")
            return False

    def process_single_video(self) -> UserAction:
        """
        处理单条视频

        Returns:
            用户操作
        """
        self.stats["total_videos"] += 1
        video_start = time.monotonic()

        while (time.monotonic() - video_start) < self.per_video_window_seconds:
            # 1. 截图
            image_path = self.capture_frame()
            if not image_path:
                logger.warning("截图失败，等待后重试")
                self.stats["errors"] += 1
                self._last_infer_seconds = 0.0
                self._wait_for_next_capture()
                continue

            try:
                # 2. 检测和决策
                infer_start = time.monotonic()
                decision, estimate = self.detect_and_decide(image_path)
                self._last_infer_seconds = time.monotonic() - infer_start

                if decision is None:
                    logger.info("当前帧未检测到目标，继续观察同一视频")
                    self._wait_for_next_capture()
                    continue

                # 3. 交互决策
                import cv2

                image = cv2.imread(image_path)
                is_large = bool(estimate.get("is_large", False)) if estimate else False
                result = self._interactive_process(
                    confidence=decision.confidence,
                    is_large=is_large,
                    image=image,
                )

                # 4. 执行操作
                if result.action == UserAction.LIKE:
                    self.like_video()
                    self.stats["liked"] += 1
                    self.next_video()
                    return UserAction.LIKE

                if result.action == UserAction.EXIT:
                    return UserAction.EXIT

                if result.action == UserAction.PAUSE:
                    logger.info("⏸️ 暂停，按回车继续...")
                    input()

                # 非点赞继续观察当前视频，直到超时
                self._wait_for_next_capture()

            finally:
                self._delete_frame_file(image_path)

        logger.info(f"⏱️ {self.per_video_window_seconds}s 内未命中，自动切换下一条")
        self.stats["skipped"] += 1
        self.next_video()
        return UserAction.SKIP

    def run(self, max_videos: int = 100):
        """
        运行主循环

        Args:
            max_videos: 最大处理视频数
        """
        logger.info(f"🎬 开始运行，最大处理 {max_videos} 条视频")

        try:
            for i in range(max_videos):
                logger.info(f"\n{'=' * 50}")
                logger.info(f"📹 视频 {i + 1}/{max_videos}")
                logger.info(f"{'=' * 50}")

                action = self.process_single_video()

                if action == UserAction.EXIT:
                    logger.info("用户退出")
                    break

                # 短暂延迟
                time.sleep(1)

        except KeyboardInterrupt:
            logger.info("用户中断")

        finally:
            self.print_stats()

    def print_stats(self):
        """打印统计信息"""
        print("\n" + "=" * 50)
        print("📊 运行统计")
        print("=" * 50)
        print(f"总处理数: {self.stats['total_videos']}")
        print(f"已点赞: {self.stats['liked']}")
        print(f"已跳过: {self.stats['skipped']}")
        print(f"错误数: {self.stats['errors']}")
        print(f"截图数: {self.stats['captures']}")
        if self.stats["total_videos"] > 0:
            like_rate = self.stats["liked"] / self.stats["total_videos"] * 100
            print(f"点赞率: {like_rate:.1f}%")
        print("=" * 50)

        # 交互模式统计
        if hasattr(self.interactive, "print_stats"):
            self.interactive.print_stats()

    def close(self):
        """关闭系统"""
        self.browser.close()
        # 清理临时文件
        import shutil

        if self.temp_dir.exists():
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        logger.info("系统已关闭")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


if __name__ == "__main__":
    # 测试运行
    print("=" * 50)
    print("BigO 短视频自动化系统")
    print("=" * 50)
    print("\n使用方法:")
    print("  1. 系统会自动打开浏览器")
    print("  2. 请手动登录抖音/B站账号")
    print("  3. 登录后按回车开始自动处理")
    print("  4. 按 Ctrl+C 或 Q 退出")
    print("=" * 50)

    with ShortVideoController(
        platform=Platform.DOUYIN, mode="semi", headless=False
    ) as controller:
        if controller.start():
            controller.run(max_videos=50)
