"""评估脚本 — 用 gemini-3.1-pro-preview 评审筛选和摘要的质量

流程：搜集 -> 筛选 -> 摘要 -> AI 评审 -> 输出报告
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from google import genai

from config import Config
from collector import Collector
from filter import Filter
from summarizer import Summarizer
from logger import setup_logging

_EVAL_PROMPT = """你是一名资深 AI 工程师，正在评审一个自动资讯筛选系统的输出质量。

用户画像：一名从事大模型开发应用的工程师，关注 LLM 和 OCR/文档解析两个领域。
用户只关心：新模型发布、重大版本更新、算法/架构创新、训练方法突破、与文档OCR直接相关的研究。
用户不关心：人尽皆知的老项目介绍、日常维护更新、产品营销、招聘、与算法无关的工程话题。

## 原始搜集到的资讯（筛选前）
共 {raw_count} 条：
{raw_items}

## 筛选后保留的资讯
共 {filtered_count} 条：
{filtered_items}

## 最终摘要结果
共 {summary_count} 条：
{summary_items}

请从以下维度评审：

### 1. 误保留（不该保留却保留了）
逐条检查筛选后的资讯，列出不应该保留的条目及原因。重点关注：
- 没有具体更新内容、仅凭项目描述保留的 GitHub 项目
- 与 LLM/OCR 算法无关的内容
- 人尽皆知的老项目介绍

### 2. 误过滤（该保留却被过滤了）
对比原始资讯和筛选结果，列出被错误过滤的有价值条目及原因。

### 3. 摘要质量
评价最终摘要是否准确、简洁、有信息量。指出质量差的摘要。

### 4. 筛选 prompt 改进建议
基于以上分析，给出具体的筛选提示词改进建议。要具体到应该增加/修改/删除哪条规则。

请用中文回答，格式清晰。"""


def main():
    setup_logging()
    config = Config.load()
    client = genai.Client(api_key=config.gemini_api_key)

    # 1. 搜集
    print("=" * 60)
    print("第1步：搜集资讯...")
    collector = Collector(config)
    raw_items = collector.collect()
    print(f"搜集到 {len(raw_items)} 条原始资讯")

    # 2. 筛选
    print("=" * 60)
    print("第2步：AI 筛选...")
    news_filter = Filter(config)
    filtered_items = news_filter.filter(raw_items)
    print(f"筛选后保留 {len(filtered_items)} 条")

    # 3. 摘要
    print("=" * 60)
    print("第3步：AI 摘要...")
    summarizer = Summarizer(config)
    summarized = summarizer.summarize(filtered_items)
    print(f"摘要生成完成 {len(summarized)} 条")

    # 4. 构建评审输入
    print("=" * 60)
    print("第4步：AI 评审（gemini-3.1-pro-preview）...")

    raw_text = "\n".join(
        f"[{i}] {item.title} | 来源:{item.source} | {item.raw_summary[:300]}"
        for i, item in enumerate(raw_items)
    )
    filtered_text = "\n".join(
        f"[{i}] {item.title} | 来源:{item.source} | {item.raw_summary[:300]}"
        for i, item in enumerate(filtered_items)
    )
    summary_text = "\n".join(
        f"[{i}] {item.title} | 重要性:{item.importance.value} | 领域:{item.domain.value} | 来源:{item.source}\n    摘要: {item.summary}"
        for i, item in enumerate(summarized)
    )

    prompt = _EVAL_PROMPT.format(
        raw_count=len(raw_items),
        raw_items=raw_text,
        filtered_count=len(filtered_items),
        filtered_items=filtered_text,
        summary_count=len(summarized),
        summary_items=summary_text,
    )

    response = client.models.generate_content(
        model="gemini-3.1-pro-preview",
        contents=prompt,
    )

    report = response.text

    # 5. 输出报告
    print("=" * 60)
    print("评审报告：")
    print("=" * 60)
    print(report)

    # 保存到文件
    report_path = os.path.join(os.path.dirname(__file__), "eval_report.txt")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(f"原始资讯: {len(raw_items)} 条\n")
        f.write(f"筛选保留: {len(filtered_items)} 条\n")
        f.write(f"最终摘要: {len(summarized)} 条\n")
        f.write("=" * 60 + "\n")
        f.write(report)
    print(f"\n报告已保存到 {report_path}")


if __name__ == "__main__":
    main()
