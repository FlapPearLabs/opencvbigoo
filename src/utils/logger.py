"""
日志工具模块
"""

import sys
from pathlib import Path
from loguru import logger
from typing import Any


def setup_logger(config: dict) -> Any:
    """
    配置日志

    Args:
        config: 日志配置字典

    Returns:
        配置好的logger实例
    """
    # 移除默认处理器
    logger.remove()

    # 日志级别
    level = config.get("level", "INFO")

    # 添加控制台输出
    logger.add(
        sys.stdout,
        level=level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
        "<level>{level: <8}</level> | "
        "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
        "<level>{message}</level>",
    )

    # 添加文件输出
    log_file = config.get("file", "logs/bigo.log")
    if log_file:
        # 确保日志目录存在
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)

        logger.add(
            log_file,
            level=level,
            rotation=config.get("max_size", "10MB"),
            retention=config.get("backup_count", 5),
            encoding="utf-8",
        )

    return logger
