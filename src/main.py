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

    logger.info("主流程入口已迁移至 run.bat；API 服务入口: src/local_api/server.py")
    logger.info("使用 'start_api.bat' 启动 API 服务，或直接运行 'run.bat' 启动完整流程")


if __name__ == "__main__":
    main()
