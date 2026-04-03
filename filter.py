"""AI 筛选器 — 用 Gemini 从搜集到的资讯中筛选出高价值内容"""

import json
import logging

from google import genai

from config import Config
from models import NewsItem
from utils import retry_with_backoff

logger = logging.getLogger(__name__)

_BATCH_SIZE = 40

_FILTER_PROMPT = """你是一名 AI 领域资讯筛选助手。用户是一名大模型开发应用工程师，只关注 LLM 和 OCR/文档解析两个领域的重要动态。

请从以下 {count} 条资讯中，严格筛选出真正有价值的内容。宁可漏掉，不可放过噪音。

## 按来源分类的筛选规则

### arXiv 论文
- 保留：与文档 OCR、版面分析、表格提取、PDF 解析、VLM、多模态文档理解直接相关的新论文
- 过滤：虽然关键词匹配但实际内容与文档解析无关的论文

### GitHub 项目（最严格）
每条 GitHub 资讯的摘要中可能包含"近期更新:"字段，记录了最近的 commit 信息。

判断流程：
1. 先看项目描述是否属于 OCR/文档解析核心领域（见下方"高权重领域"规则），如果是则直接保留
2. 否则检查是否有"近期更新:"字段：
   - 没有"近期更新:" -> 直接过滤
   - 有"近期更新:" -> 逐条分析 commit 内容是否为重大更新

重大更新的判断标准（必须满足至少一条才保留）：
- 明确提及支持了新的知名模型（如 DeepSeek V3、Qwen3 等）
- 核心架构重构或引入新的训练/推理算子、量化方法
- 新版本发布（含实质性功能变更，不是纯版本号 bump）
- 显著性能提升（有具体数据或明确描述）
- 重要 API 变更或 breaking change

严禁保留仅包含以下内容的条目：
- Bug 修复（Fix）、配置文件修改（yaml/json）
- CI/CD 调整（Actions/Docker）、依赖升级（Bump/Upgrade）
- 文档拼写错误修复、代码格式化、参数微调、merge commit

特殊过滤规则：
- 过滤所有 Awesome-* 列表、论文合集、Prompt 集合等资源收藏类项目（除非本身提出了新的评测基准）
- 过滤仅将大模型 API 套壳成 CLI/插件/SaaS 的项目，保留在底层做 Token 优化、显存优化、检索算法改进的工程项目
- "star 数高"或"项目描述听起来重要"不是保留理由

### GitHub Release
- 保留：包含重大功能变更或新版本说明的 release
- 过滤：仅修复 bug 或小版本补丁的 release

### Hacker News
- 只保留与 LLM/OCR 算法、模型架构、训练方法、新模型发布直接相关的技术内容
- 最多保留 5 条
- 保留：涉及未广泛曝光的前沿模型、重要评测结果、核心技术突破
- 过滤：产品营销、招聘、融资、商业新闻、与算法无关的工程话题

## 高权重领域（无论是否有最新更新，只要属于该领域的硬核工具或模型，一律保留）
以下关键词命中的项目给予最高权重：
- 文档智能（Document Intelligence）
- 多模态文档解析
- PDF 转 Markdown / PDF Linearization
- 版面分析（Layout Analysis）
- 端到端 OCR 模型
- 为大模型提取/处理文档数据的工具

## 通用过滤规则
- 过滤仅介绍项目本身的内容（如"某项目是一个xxx框架，获得N万star"）
- 过滤与算法/模型无关的内容（DevOps、前端、运维等）
- 过滤重复或高度相似的内容

## 资讯列表
{items_text}

## 输出格式
返回一个严格的 JSON 数组（不要 markdown 代码块），只包含值得保留的资讯序号：
[0, 3, 7, ...]

没有值得保留的则返回 []。"""


class Filter:
    """用 Gemini 对搜集到的资讯做质量筛选"""

    def __init__(self, config: Config):
        self.config = config
        self.client = genai.Client(api_key=config.gemini_api_key)

    def filter(self, items: list[NewsItem]) -> list[NewsItem]:
        """筛选资讯，返回高价值子集。"""
        if not items:
            return []

        kept_indices: set[int] = set()
        offset = 0

        for batch_start in range(0, len(items), _BATCH_SIZE):
            batch = items[batch_start:batch_start + _BATCH_SIZE]
            batch_num = batch_start // _BATCH_SIZE + 1
            total_batches = (len(items) + _BATCH_SIZE - 1) // _BATCH_SIZE
            logger.info("筛选第 %d/%d 批，共 %d 条", batch_num, total_batches, len(batch))

            try:
                indices = self._filter_batch(batch)
                for idx in indices:
                    if 0 <= idx < len(batch):
                        kept_indices.add(offset + idx)
            except Exception as e:
                logger.warning("第 %d 批筛选失败，全部保留: %s", batch_num, e)
                for i in range(len(batch)):
                    kept_indices.add(offset + i)

            offset += len(batch)

        result = [items[i] for i in sorted(kept_indices)]
        logger.info("筛选完成：%d -> %d 条", len(items), len(result))
        return result

    def _filter_batch(self, batch: list[NewsItem]) -> list[int]:
        """对一批资讯调用 Gemini 筛选，返回保留的索引列表。"""
        items_text = "\n".join(
            f"[{i}] 标题: {item.title} | 来源: {item.source} | 摘要: {item.raw_summary[:500]}"
            for i, item in enumerate(batch)
        )
        prompt = _FILTER_PROMPT.format(count=len(batch), items_text=items_text)

        def _api_call() -> list[int]:
            response = self.client.models.generate_content(
                model="gemini-3.1-flash-lite-preview",
                contents=prompt,
            )
            text = response.text.strip()
            if text.startswith("```"):
                text = text.split("\n", 1)[1] if "\n" in text else text[3:]
            if text.endswith("```"):
                text = text[:-3].strip()

            indices = json.loads(text)
            if not isinstance(indices, list):
                raise ValueError(f"期望 JSON 数组，实际得到: {type(indices)}")
            return [int(i) for i in indices if isinstance(i, (int, float))]

        return retry_with_backoff(func=_api_call, max_retries=2, interval=3, logger=logger)
