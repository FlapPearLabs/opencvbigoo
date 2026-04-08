"""
BigO - 大胸内容自动识别系统
主入口文件
"""

import argparse
import sys
from pathlib import Path

# 添加项目根目录到路径（这样 src.controller 才能正确解析）
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils.logger import setup_logger
from utils.config import load_config
from controller import ShortVideoController, Platform


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="BigO - 大胸内容自动识别系统")
    parser.add_argument(
        "--mode",
        choices=["auto", "semi"],
        default="semi",
        help="运行模式: auto(全自动), semi(半自动)",
    )
    parser.add_argument(
        "--platform",
        choices=["douyin", "bilibili", "tiktok"],
        default="douyin",
        help="目标平台",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=50,
        dest="max_videos",
        help="最大处理视频数",
    )
    parser.add_argument(
        "--window-seconds",
        type=float,
        default=8.0,
        dest="window_seconds",
        help="单个视频检测窗口时长（秒）",
    )
    parser.add_argument(
        "--capture-interval",
        type=float,
        default=1.0,
        dest="capture_interval",
        help="截图检测间隔（秒）",
    )
    parser.add_argument(
        "--config",
        default="configs/config.yaml",
        help="配置文件路径",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="无头模式（不显示浏览器窗口）",
    )

    args = parser.parse_args()

    # 加载配置
    config = load_config(args.config)

    # 设置日志
    logger = setup_logger(config.get("logging", {}))

    logger.info(f"🚀 BigO系统启动，模式: {args.mode}")

    # 映射平台
    platform_map = {
        "douyin": Platform.DOUYIN,
        "bilibili": Platform.BILIBILI,
        "tiktok": Platform.TIKTOK,
    }
    platform = platform_map.get(args.platform, Platform.DOUYIN)

    # 创建控制器
    controller = ShortVideoController(
        platform=platform,
        mode=args.mode,
        headless=args.headless,
        per_video_window_seconds=args.window_seconds,
        capture_interval_seconds=args.capture_interval,
    )

    try:
        # 启动（阻塞：等待手动登录后按回车）
        if not controller.start():
            logger.error("启动失败")
            sys.exit(1)

        # 运行主循环
        controller.run(max_videos=args.max_videos)

    except KeyboardInterrupt:
        logger.info("收到中断信号，正在关闭...")

    finally:
        controller.close()
        logger.info("BigO 已退出")


if __name__ == "__main__":
    main()
