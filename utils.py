"""通用工具函数模块"""

import logging
import time
from typing import Callable, TypeVar

T = TypeVar("T")


def retry_with_backoff(
    func: Callable[[], T],
    max_retries: int,
    interval: float,
    logger: logging.Logger,
) -> T:
    """通用重试函数，支持最大重试次数和固定间隔配置。

    Args:
        func: 需要重试的无参可调用对象。
        max_retries: 最大重试次数（至少为 1）。
        interval: 每次重试之间的等待秒数。
        logger: 用于记录重试警告的 logger 实例。

    Returns:
        func() 的返回值。

    Raises:
        Exception: 当所有重试均失败后抛出。
    """
    for attempt in range(max_retries):
        try:
            return func()
        except Exception as e:
            logger.warning(f"第 {attempt + 1} 次尝试失败: {e}")
            if attempt < max_retries - 1:
                time.sleep(interval)
    raise Exception(f"重试 {max_retries} 次后仍然失败")
