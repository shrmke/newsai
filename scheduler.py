"""定时调度器 — 编排完整的资讯搜集流程"""

import logging
import time
import traceback
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from collector import Collector
from config import Config
from filter import Filter
from mailer import Mailer
from models import CollectionStats, Domain
from reporter import Reporter
from reviewer import Reviewer
from summarizer import Summarizer

logger = logging.getLogger(__name__)


class NewsDigestScheduler:
    """定时调度器，编排完整的资讯搜集与发送流程。"""

    def __init__(self, config: Config) -> None:
        self.config = config

    def run_once(self) -> None:
        """立即执行一次完整流程：搜集 → 摘要 → 报告 → 发送。

        全流程包裹在 try/except 中，异常时记录完整堆栈跟踪。
        """
        start_time = time.time()
        today = datetime.now().strftime("%Y-%m-%d")
        logger.info("===== 资讯搜集任务开始 [%s] =====", today)

        try:
            # 1. 搜集资讯
            collector = Collector(self.config)
            items = collector.collect()
            logger.info("搜集到 %d 条原始资讯", len(items))

            # 2. AI 筛选（过滤低价值内容）
            news_filter = Filter(self.config)
            filtered = news_filter.filter(items)
            logger.info("筛选后保留 %d 条高价值资讯", len(filtered))

            # 3. AI 摘要
            summarizer = Summarizer(self.config)
            summarized = summarizer.summarize(filtered)
            logger.info("摘要生成完成，共 %d 条", len(summarized))

            # 4. 二次校验（pro 模型审核摘要质量）
            reviewer = Reviewer(self.config)
            reviewed = reviewer.review(summarized)
            logger.info("二次校验后保留 %d 条", len(reviewed))

            # 5. 构建统计信息
            elapsed = time.time() - start_time
            llm_count = sum(
                1 for item in reviewed if item.domain == Domain.LLM
            )
            ocr_count = sum(
                1 for item in reviewed if item.domain == Domain.OCR
            )
            stats = CollectionStats(
                total_count=len(reviewed),
                llm_count=llm_count,
                ocr_count=ocr_count,
                collection_time=round(elapsed, 2),
                date=today,
            )

            # 6. 生成报告
            reporter = Reporter()
            html = reporter.generate(reviewed, stats)
            logger.info("HTML 报告生成完成")

            # 7. 发送邮件
            mailer = Mailer(self.config)
            success = mailer.send(html, today)

            total_elapsed = time.time() - start_time
            if success:
                logger.info(
                    "===== 资讯搜集任务完成 [%s]，耗时 %.2f 秒，邮件发送成功 =====",
                    today,
                    total_elapsed,
                )
            else:
                logger.warning(
                    "===== 资讯搜集任务完成 [%s]，耗时 %.2f 秒，邮件发送失败（已保存本地备份） =====",
                    today,
                    total_elapsed,
                )

        except Exception:
            total_elapsed = time.time() - start_time
            logger.error(
                "===== 资讯搜集任务异常 [%s]，耗时 %.2f 秒 =====\n%s",
                today,
                total_elapsed,
                traceback.format_exc(),
            )

    def start(self) -> None:
        """启动定时调度，每天指定时间执行，支持错过任务补偿。"""
        scheduler = BlockingScheduler()
        scheduler.add_job(
            self.run_once,
            "cron",
            hour=self.config.schedule_hour,
            minute=self.config.schedule_minute,
            misfire_grace_time=3600,
        )
        logger.info(
            "调度器已启动，每天 %02d:%02d 执行资讯搜集任务",
            self.config.schedule_hour,
            self.config.schedule_minute,
        )
        try:
            scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("调度器已停止")
