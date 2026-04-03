"""日志模块 — 配置 logging，同时输出到控制台和日志文件"""

import logging
import os
from datetime import datetime
from pathlib import Path

# 日志目录
_LOGS_DIR = Path(__file__).resolve().parent / "logs"

# 日志格式
_LOG_FORMAT = "%(asctime)s - %(levelname)s - %(name)s - %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    """配置根 logger，同时输出到控制台和 logs/ 目录下的日志文件。

    日志文件按日期命名，格式为 newsai_YYYY-MM-DD.log。
    其他模块通过 logging.getLogger(__name__) 获取各自的 logger。

    Args:
        level: 日志级别，默认 INFO。
    """
    # 确保日志目录存在
    os.makedirs(_LOGS_DIR, exist_ok=True)

    # 日志文件名：newsai_YYYY-MM-DD.log
    log_filename = f"newsai_{datetime.now().strftime('%Y-%m-%d')}.log"
    log_filepath = _LOGS_DIR / log_filename

    formatter = logging.Formatter(_LOG_FORMAT)

    # 控制台 handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)

    # 文件 handler
    file_handler = logging.FileHandler(log_filepath, encoding="utf-8")
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    # 配置根 logger
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # 避免重复添加 handler（多次调用 setup_logging 时）
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)
