"""数据模型定义"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class Domain(str, Enum):
    """资讯领域分类"""
    LLM = "大模型（LLM）"
    OCR = "OCR/文件解析"


class Importance(str, Enum):
    """重要程度"""
    HIGH = "高"
    MEDIUM = "中"
    LOW = "低"

    @property
    def sort_order(self) -> int:
        """用于排序，高=0, 中=1, 低=2"""
        return {"高": 0, "中": 1, "低": 2}[self.value]


@dataclass
class NewsItem:
    """原始资讯条目"""
    title: str
    url: str
    source: str
    published_at: datetime
    raw_summary: str


@dataclass
class SummaryResult:
    """Gemini API 返回的摘要结果"""
    summary: str
    domain: Domain
    importance: Importance
    ai_generated: bool = True


@dataclass
class SummarizedNewsItem:
    """带摘要的资讯条目"""
    title: str
    url: str
    source: str
    published_at: datetime
    summary: str
    domain: Domain
    importance: Importance
    ai_generated: bool = True


@dataclass
class CollectionStats:
    """搜集统计信息"""
    total_count: int
    llm_count: int
    ocr_count: int
    collection_time: float
    date: str
