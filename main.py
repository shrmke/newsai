"""入口文件 — 启动定时调度或立即执行一次资讯搜集流程"""

import argparse
import sys

from config import Config
from logger import setup_logging
from scheduler import NewsDigestScheduler


def main() -> None:
    """入口函数。

    - 无参数：启动定时调度模式
    - --run-now：立即执行一次完整流程
    """
    parser = argparse.ArgumentParser(description="每日AI资讯摘要系统")
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="立即执行一次完整的资讯搜集与发送流程",
    )
    args = parser.parse_args()

    # 初始化日志
    setup_logging()

    # 加载并校验配置
    try:
        config = Config.load()
    except ValueError as e:
        print(f"配置错误: {e}", file=sys.stderr)
        sys.exit(1)

    # 根据参数选择运行模式
    scheduler = NewsDigestScheduler(config)
    if args.run_now:
        scheduler.run_once()
    else:
        scheduler.start()


if __name__ == "__main__":
    main()
