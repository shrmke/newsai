"""AI 摘要生成器 — 调用 Gemini API 批量生成中文摘要"""

import json
import logging

from google import genai

from config import Config
from models import (
    Domain,
    Importance,
    NewsItem,
    SummarizedNewsItem,
)
from utils import retry_with_backoff

logger = logging.getLogger(__name__)

# 每批处理的资讯数量
_BATCH_SIZE = 20

_BATCH_PROMPT_TEMPLATE = """你是一个AI领域资讯分析助手。请对以下 {count} 条资讯逐一进行分析。

{items_text}

请返回一个严格的 JSON 数组（不要包含 markdown 代码块标记），数组中每个元素对应一条资讯，格式如下：
[
  {{
    "index": 0,
    "summary": "不超过200字的中文核心内容摘要",
    "domain": "LLM" 或 "OCR",
    "importance": "高" 或 "中" 或 "低"
  }},
  ...
]

说明：
- index: 资讯的序号（从0开始），必须与输入顺序一致
- summary: 用中文概括该资讯的核心内容，不超过200个字符
- domain: 如果与大模型/LLM相关选 "LLM"，如果与OCR/文件解析相关选 "OCR"
- importance: 根据资讯的创新性、影响力和实用性评估重要程度

重要约束（忠实原文底线）：
- 摘要必须严格基于提供的原始文本，不得使用外部知识补充未提及的细节
- 如果原始文本不完整或被截断，只概括已有内容，不要脑补实验结果、数据或结论
- 不知为不知，可以说"文章探讨了某某问题"，但不要编造具体数字或细节

请确保返回的数组长度为 {count}，且每条都有对应结果。"""

_DOMAIN_MAP = {
    "LLM": Domain.LLM,
    "OCR": Domain.OCR,
}

_IMPORTANCE_MAP = {
    "高": Importance.HIGH,
    "中": Importance.MEDIUM,
    "低": Importance.LOW,
}


class Summarizer:
    """调用 Gemini API 批量生成中文摘要"""

    def __init__(self, config: Config):
        self.config = config
        self.client = genai.Client(api_key=config.gemini_api_key)

    def summarize(self, items: list[NewsItem]) -> list[SummarizedNewsItem]:
        """批量处理资讯，每批最多 {_BATCH_SIZE} 条，大幅减少 API 调用次数。"""
        if not items:
            return []

        results: list[SummarizedNewsItem] = []

        for batch_start in range(0, len(items), _BATCH_SIZE):
            batch = items[batch_start:batch_start + _BATCH_SIZE]
            batch_num = batch_start // _BATCH_SIZE + 1
            total_batches = (len(items) + _BATCH_SIZE - 1) // _BATCH_SIZE
            logger.info("处理第 %d/%d 批，共 %d 条", batch_num, total_batches, len(batch))

            try:
                batch_results = self._call_gemini_batch(batch)
                results.extend(batch_results)
            except Exception as e:
                logger.error("第 %d 批摘要生成失败，使用原始摘要: %s", batch_num, e)
                for item in batch:
                    results.append(self._fallback(item))

        return results

    def _call_gemini_batch(self, batch: list[NewsItem]) -> list[SummarizedNewsItem]:
        """批量调用 Gemini API，含重试逻辑（最多3次，间隔5秒）"""
        items_text = "\n".join(
            f"--- 资讯 {i} ---\n标题: {item.title}\n来源: {item.source}\n摘要: {item.raw_summary}\n"
            for i, item in enumerate(batch)
        )
        prompt = _BATCH_PROMPT_TEMPLATE.format(count=len(batch), items_text=items_text)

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

            data_list = json.loads(text)
            if not isinstance(data_list, list):
                raise ValueError(f"期望 JSON 数组，实际得到: {type(data_list)}")

            # 按 index 建立映射，容错处理
            result_map: dict[int, dict] = {}
            for entry in data_list:
                idx = entry.get("index", -1)
                if 0 <= idx < len(batch):
                    result_map[idx] = entry

            results: list[SummarizedNewsItem] = []
            for i, item in enumerate(batch):
                if i in result_map:
                    entry = result_map[i]
                    summary = entry.get("summary", item.raw_summary)
                    if len(summary) > 200:
                        summary = summary[:200]
                    domain = _DOMAIN_MAP.get(entry.get("domain", "LLM"), Domain.LLM)
                    importance = _IMPORTANCE_MAP.get(entry.get("importance", "中"), Importance.MEDIUM)
                    results.append(SummarizedNewsItem(
                        title=item.title, url=item.url, source=item.source,
                        published_at=item.published_at, summary=summary,
                        domain=domain, importance=importance, ai_generated=True,
                    ))
                else:
                    logger.warning("第 %d 条资讯未在 API 响应中找到，使用原始摘要", i)
                    results.append(self._fallback(item))
            return results

        return retry_with_backoff(func=_api_call, max_retries=3, interval=5, logger=logger)

    @staticmethod
    def _fallback(item: NewsItem) -> SummarizedNewsItem:
        """API 失败时的降级处理"""
        return SummarizedNewsItem(
            title=item.title, url=item.url, source=item.source,
            published_at=item.published_at, summary=item.raw_summary,
            domain=Domain.LLM, importance=Importance.LOW, ai_generated=False,
        )
