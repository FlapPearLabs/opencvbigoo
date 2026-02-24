"""
BigO - 大胸内容自动识别系统
主入口文件
"""

import argparse
import sys
from pathlib import Path

# 添加src到路径
sys.path.insert(0, str(Path(__file__).parent))

from utils.logger import setup_logger
from utils.config import load_config


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="BigO - 大胸内容自动识别系统")
    parser.add_argument(
        "--mode",
        choices=["auto", "semi"],
        default="semi",
        help="运行模式: auto(全自动), semi(半自动)",
    )
    parser.add_argument("--config", default="configs/config.yaml", help="配置文件路径")

    args = parser.parse_args()

    # 加载配置
    config = load_config(args.config)

    # 设置日志
    logger = setup_logger(config.get("logging", {}))

    logger.info(f"🚀 BigO系统启动，模式: {args.mode}")
    logger.info("更多功能开发中...")

    # TODO: 这里将集成各个模块
    # 1. 初始化浏览器
    # 2. 加载检测模型
    # 3. 启动主循环


if __name__ == "__main__":
    main()
