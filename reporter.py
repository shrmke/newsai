"""报告生成器 — 使用 Jinja2 渲染 HTML 报告"""

import logging
import os
from collections import OrderedDict

from jinja2 import Environment, FileSystemLoader

from models import SummarizedNewsItem, CollectionStats, Domain

logger = logging.getLogger(__name__)


class Reporter:
    """生成 HTML 格式报告"""

    def __init__(self):
        templates_dir = os.path.join(os.path.dirname(__file__), "templates")
        self._env = Environment(
            loader=FileSystemLoader(templates_dir),
            autoescape=True,
        )

    def generate(self, items: list[SummarizedNewsItem], stats: CollectionStats) -> str:
        """
        使用 Jinja2 模板渲染 HTML 报告。
        按领域分组，组内按重要程度排序。
        返回 HTML 字符串。
        """
        groups = self._group_and_sort(items)
        template = self._env.get_template("report.html")
        html = template.render(date=stats.date, groups=groups, stats=stats)
        logger.info("报告生成完成，共 %d 个领域分组", len(groups))
        return html

    @staticmethod
    def _group_and_sort(
        items: list[SummarizedNewsItem],
    ) -> OrderedDict[str, list[SummarizedNewsItem]]:
        """按领域分组，组内按重要程度排序（高→中→低）"""
        grouped: dict[str, list[SummarizedNewsItem]] = {}
        for item in items:
            key = item.domain.value
            grouped.setdefault(key, []).append(item)

        # 组内按重要程度升序排序（sort_order: 高=0, 中=1, 低=2）
        for key in grouped:
            grouped[key].sort(key=lambda x: x.importance.sort_order)

        # 按 Domain 枚举定义顺序排列分组
        ordered = OrderedDict()
        for domain in Domain:
            if domain.value in grouped:
                ordered[domain.value] = grouped[domain.value]
        return ordered
