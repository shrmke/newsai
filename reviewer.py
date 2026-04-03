"""二次校验器 — 用 gemini-3.1-pro-preview 对摘要结果做质量审核

审核维度：
1. 是否存在幻觉（摘要包含原文未提及的信息）
2. 是否应该被过滤（不符合用户关注领域）
3. 重要性评级是否合理
"""

import json
import logging

from google import genai

from config import Config
from models import SummarizedNewsItem, Importance
from utils import retry_with_backoff

logger = logging.getLogger(__name__)

_BATCH_SIZE = 20

_REVIEW_PROMPT = """你是一名资深 AI 工程师，负责审核资讯摘要系统的输出质量。

用户画像：大模型开发应用工程师，只关注 LLM 和 OCR/文档解析领域的重要动态。
用户不关心：人尽皆知的老项目介绍、日常维护更新、产品营销、与算法无关的工程话题。

请逐条审核以下 {count} 条摘要，判断每条是否应该保留：

{items_text}

对每条资讯，请判断：
1. 该条是否对用户有价值（是否属于重大更新/新研究/新模型，而非老项目介绍或日常维护）
2. 摘要是否忠实于原始信息（是否有编造/脑补的内容）
3. 重要性评级是否合理

返回一个严格的 JSON 数组（不要 markdown 代码块），每个元素格式：
[
  {{"index": 0, "keep": true, "importance": "高"}},
  {{"index": 1, "keep": false, "reason": "仅描述老项目，无具体更新"}},
  ...
]

字段说明：
- index: 资讯序号
- keep: true 保留 / false 剔除
- importance: 如果保留，给出你认为合理的重要性（"高"/"中"/"低"），可以修正原评级
- reason: 如果剔除，简要说明原因（保留时可省略）"""

_IMPORTANCE_MAP = {
    "高": Importance.HIGH,
    "中": Importance.MEDIUM,
    "低": Importance.LOW,
}


class Reviewer:
    """用 gemini-3.1-pro-preview 对摘要结果做二次校验"""

    def __init__(self, config: Config):
        self.config = config
        self.client = genai.Client(api_key=config.gemini_api_key)

    def review(self, items: list[SummarizedNewsItem]) -> list[SummarizedNewsItem]:
        """审核摘要列表，剔除不合格条目，修正重要性评级。"""
        if not items:
            return []

        kept: list[SummarizedNewsItem] = []

        for batch_start in range(0, len(items), _BATCH_SIZE):
            batch = items[batch_start:batch_start + _BATCH_SIZE]
            batch_num = batch_start // _BATCH_SIZE + 1
            total_batches = (len(items) + _BATCH_SIZE - 1) // _BATCH_SIZE
            logger.info("二次校验第 %d/%d 批，共 %d 条", batch_num, total_batches, len(batch))

            try:
                batch_kept = self._review_batch(batch)
                kept.extend(batch_kept)
            except Exception as e:
                logger.warning("第 %d 批校验失败，全部保留: %s", batch_num, e)
                kept.extend(batch)

        logger.info("二次校验完成：%d -> %d 条", len(items), len(kept))
        return kept

    def _review_batch(self, batch: list[SummarizedNewsItem]) -> list[SummarizedNewsItem]:
        """对一批摘要调用 Gemini 审核。"""
        items_text = "\n".join(
            f"[{i}] 标题: {item.title} | 来源: {item.source} | 重要性: {item.importance.value} | 领域: {item.domain.value}\n    摘要: {item.summary}"
            for i, item in enumerate(batch)
        )
        prompt = _REVIEW_PROMPT.format(count=len(batch), items_text=items_text)

        def _api_call() -> list[SummarizedNewsItem]:
            response = self.client.models.generate_content(
                model="gemini-3.1-pro-preview",
                contents=prompt,
            )
            text = response.text.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3].strip()

            reviews = json.loads(text)
            if not isinstance(reviews, list):
                raise ValueError(f"期望 JSON 数组，实际得到: {type(reviews)}")

            kept: list[SummarizedNewsItem] = []
            for review in reviews:
                idx = review.get("index", -1)
                if idx < 0 or idx >= len(batch):
                    continue
                if not review.get("keep", True):
                    reason = review.get("reason", "未通过二次校验")
                    logger.info("剔除 [%d] %s — %s", idx, batch[idx].title, reason)
                    continue

                item = batch[idx]
                # 修正重要性评级
                new_imp = review.get("importance")
                if new_imp and new_imp in _IMPORTANCE_MAP:
                    item.importance = _IMPORTANCE_MAP[new_imp]
                kept.append(item)

            return kept

        return retry_with_backoff(func=_api_call, max_retries=2, interval=5, logger=logger)
