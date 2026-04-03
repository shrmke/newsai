"""资讯搜集器 — 从多个信息源搜集 LLM 和 OCR/文件解析领域资讯

搜集策略：
- LLM 领域：GitHub 组织动态 + Hacker News 厂商资讯 + GitHub 热门项目
- OCR 领域：arXiv 论文 + 指定仓库动态 + GitHub 热门项目 + Hacker News
"""

import logging
import time
from datetime import datetime, timezone, timedelta

import feedparser
import requests

from config import Config
from models import NewsItem

logger = logging.getLogger(__name__)

_ARXIV_API_URL = "http://export.arxiv.org/api/query"
_HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"
_GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"


class Collector:
    """从多个信息源搜集资讯"""

    def __init__(self, config: Config) -> None:
        self.config = config
        self._cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        # GitHub API headers（带 Token 认证可提升限额到 30次/分钟）
        self._github_headers = {"Accept": "application/vnd.github.v3+json"}
        if config.github_token:
            self._github_headers["Authorization"] = f"token {config.github_token}"

    def collect(self) -> list[NewsItem]:
        all_items: list[NewsItem] = []

        source_map = {
            "arxiv": self._collect_from_arxiv,
            "hackernews": self._collect_from_hacker_news,
            "github": self._collect_from_github,
            "github_orgs": self._collect_from_github_orgs,
            "github_repos": self._collect_from_github_repos,
        }

        for source_name in self.config.sources:
            handler = source_map.get(source_name)
            if handler is None:
                logger.warning("未知信息源: %s，跳过", source_name)
                continue
            try:
                items = handler()
                logger.info("从 %s 搜集到 %d 条资讯", source_name, len(items))
                all_items.extend(items)
            except Exception:
                logger.warning("从 %s 搜集资讯失败", source_name, exc_info=True)

        if not all_items:
            logger.error("所有信息源均未返回资讯")

        deduplicated = self._deduplicate(all_items)
        logger.info("去重后共 %d 条资讯（去重前 %d 条）", len(deduplicated), len(all_items))
        return deduplicated

    # ========== arXiv（仅 OCR 领域） ==========

    def _collect_from_arxiv(self) -> list[NewsItem]:
        """通过 arXiv API 搜集 OCR/文件解析领域论文。"""
        keywords = self.config.keywords_ocr
        if not keywords:
            logger.warning("未配置 OCR 关键词，跳过 arXiv")
            return []

        query_parts = [f'all:"{kw}"' for kw in keywords]
        query = " OR ".join(query_parts)

        params = {
            "search_query": query,
            "start": 0,
            "max_results": 50,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        }

        response = requests.get(_ARXIV_API_URL, params=params, timeout=30)
        response.raise_for_status()

        feed = feedparser.parse(response.text)
        items: list[NewsItem] = []

        for entry in feed.entries:
            published_str = entry.get("published", "")
            if not published_str:
                continue
            try:
                published_dt = datetime.fromisoformat(published_str.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
            if published_dt < self._cutoff:
                continue

            title = entry.get("title", "").replace("\n", " ").strip()
            link = entry.get("link", "")
            summary = entry.get("summary", "").strip()
            if not title or not link:
                continue

            items.append(NewsItem(
                title=title, url=link, source="arXiv",
                published_at=published_dt, raw_summary=summary,
            ))
        return items

    # ========== Hacker News ==========

    def _collect_from_hacker_news(self) -> list[NewsItem]:
        """通过 HN 搜索 LLM 厂商资讯 + OCR 关键词。"""
        # LLM: 用厂商名搜索
        hn_keywords = self.config.keywords_hn_llm or [
            "OpenAI", "Anthropic", "Google Gemini", "DeepSeek", "Qwen",
        ]
        # OCR: 用 OCR 关键词搜索
        hn_keywords += self.config.keywords_ocr

        if not hn_keywords:
            return []

        cutoff_ts = int(self._cutoff.timestamp())
        items: list[NewsItem] = []

        for keyword in hn_keywords:
            try:
                params = {
                    "query": keyword,
                    "tags": "story",
                    "numericFilters": f"created_at_i>{cutoff_ts}",
                    "hitsPerPage": 10,
                }
                resp = requests.get(_HN_SEARCH_URL, params=params, timeout=15)
                resp.raise_for_status()

                for hit in resp.json().get("hits", []):
                    title = hit.get("title", "").strip()
                    url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
                    created_at_i = hit.get("created_at_i")
                    if not title or not created_at_i:
                        continue

                    points = hit.get("points", 0)
                    num_comments = hit.get("num_comments", 0)
                    raw_summary = hit.get("story_text") or f"Points: {points}, Comments: {num_comments}"

                    items.append(NewsItem(
                        title=title, url=url, source="Hacker News",
                        published_at=datetime.fromtimestamp(created_at_i, tz=timezone.utc),
                        raw_summary=raw_summary,
                    ))
            except Exception:
                logger.warning("HN 搜索 '%s' 失败", keyword, exc_info=True)
        return items

    # ========== GitHub 关键词搜索热门项目 ==========

    def _collect_from_github(self) -> list[NewsItem]:
        """GitHub Search API 搜索 LLM + OCR 关键词的热门项目。"""
        keywords = self.config.keywords_llm + self.config.keywords_ocr
        if not keywords:
            return []

        cutoff_str = self._cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        items: list[NewsItem] = []

        for keyword in keywords:
            try:
                params = {
                    "q": f"{keyword} pushed:>{cutoff_str}",
                    "sort": "stars", "order": "desc", "per_page": 10,
                }
                resp = requests.get(_GITHUB_SEARCH_URL, params=params,
                                    headers=self._github_headers, timeout=15)
                resp.raise_for_status()
                items.extend(self._parse_github_repos(resp.json().get("items", [])))
                time.sleep(2)  # 避免触发 rate limit
            except Exception:
                logger.warning("GitHub 搜索 '%s' 失败", keyword, exc_info=True)
        return items

    # ========== GitHub 组织动态（LLM 厂商） ==========

    def _collect_from_github_orgs(self) -> list[NewsItem]:
        """监控 LLM 厂商 GitHub 组织下最近24小时有更新的仓库。"""
        orgs = self.config.github_orgs_llm or [
            "openai", "google-deepmind", "anthropics", "QwenLM", "deepseek-ai",
        ]
        cutoff_str = self._cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
        items: list[NewsItem] = []

        for org in orgs:
            try:
                params = {
                    "q": f"org:{org} pushed:>{cutoff_str}",
                    "sort": "updated", "order": "desc", "per_page": 15,
                }
                resp = requests.get(_GITHUB_SEARCH_URL, params=params,
                                    headers=self._github_headers, timeout=15)
                resp.raise_for_status()
                org_items = self._parse_github_repos(resp.json().get("items", []))
                logger.info("GitHub 组织 %s: %d 个活跃仓库", org, len(org_items))
                items.extend(org_items)
                time.sleep(2)  # 避免触发 rate limit
            except Exception:
                logger.warning("GitHub 组织 '%s' 搜集失败", org, exc_info=True)
        return items

    # ========== GitHub 指定仓库动态（OCR/VLM） ==========

    def _collect_from_github_repos(self) -> list[NewsItem]:
        """监控指定 OCR/VLM 仓库的最新 release 和近期活动。"""
        repos = self.config.github_repos_ocr or [
            "opendatalab/MinerU",
            "PaddlePaddle/PaddleOCR",
            "QwenLM/Qwen2.5-VL",
            "QwenLM/Qwen2.5-Omni",
            "allenai/olmOCR",
        ]
        items: list[NewsItem] = []

        for repo_name in repos:
            # 检查最新 release
            try:
                resp = requests.get(
                    f"https://api.github.com/repos/{repo_name}/releases",
                    headers=self._github_headers, timeout=15,
                    params={"per_page": 5},
                )
                resp.raise_for_status()
                for release in resp.json():
                    published_str = release.get("published_at", "")
                    if not published_str:
                        continue
                    try:
                        published_dt = datetime.fromisoformat(published_str.replace("Z", "+00:00"))
                    except (ValueError, TypeError):
                        continue
                    if published_dt < self._cutoff:
                        continue

                    tag = release.get("tag_name", "")
                    name = release.get("name") or tag
                    body = (release.get("body") or "")[:300]

                    items.append(NewsItem(
                        title=f"{repo_name} {name}",
                        url=release.get("html_url", ""),
                        source="GitHub Release",
                        published_at=published_dt,
                        raw_summary=f"Release {tag}: {body}",
                    ))
            except Exception:
                logger.warning("GitHub Release '%s' 搜集失败", repo_name, exc_info=True)

            # 检查仓库最近活动（拉取最近 commit 摘要）
            try:
                resp = requests.get(
                    f"https://api.github.com/repos/{repo_name}",
                    headers=self._github_headers, timeout=15,
                )
                resp.raise_for_status()
                repo_data = resp.json()
                pushed_at = repo_data.get("pushed_at", "")
                if pushed_at:
                    try:
                        pushed_dt = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
                    except (ValueError, TypeError):
                        pushed_dt = None
                    if pushed_dt and pushed_dt >= self._cutoff:
                        stars = repo_data.get("stargazers_count", 0)
                        desc = repo_data.get("description") or ""
                        recent_changes = self._get_recent_commits_summary(repo_name)
                        raw_summary = f"⭐ {stars} | {desc}"
                        if recent_changes:
                            raw_summary += f"\n近期更新: {recent_changes}"
                        items.append(NewsItem(
                            title=f"{repo_name} (近期活跃)",
                            url=repo_data.get("html_url", ""),
                            source="GitHub Repo",
                            published_at=pushed_dt,
                            raw_summary=raw_summary,
                        ))
            except Exception:
                logger.warning("GitHub Repo '%s' 信息获取失败", repo_name, exc_info=True)

        return items

    # ========== 工具方法 ==========

    def _get_recent_commits_summary(self, repo_name: str) -> str:
        """拉取仓库最近24小时的 commit 消息摘要。"""
        try:
            cutoff_str = self._cutoff.strftime("%Y-%m-%dT%H:%M:%SZ")
            resp = requests.get(
                f"https://api.github.com/repos/{repo_name}/commits",
                headers=self._github_headers, timeout=15,
                params={"since": cutoff_str, "per_page": 10},
            )
            resp.raise_for_status()
            commits = resp.json()
            if not commits:
                return ""
            messages = []
            for c in commits[:10]:
                msg = c.get("commit", {}).get("message", "").split("\n")[0].strip()
                if msg:
                    messages.append(msg)
            return "; ".join(messages[:5]) if messages else ""
        except Exception:
            return ""

    def _parse_github_repos(self, repos: list[dict]) -> list[NewsItem]:
        """解析 GitHub Search API 返回的仓库列表，并拉取最近 commit 摘要。"""
        items: list[NewsItem] = []
        for repo in repos:
            name = repo.get("full_name", "")
            url = repo.get("html_url", "")
            if not name or not url:
                continue
            description = repo.get("description") or ""
            stars = repo.get("stargazers_count", 0)
            language = repo.get("language") or "Unknown"
            updated = repo.get("pushed_at", "")
            try:
                published_dt = datetime.fromisoformat(updated.replace("Z", "+00:00"))
            except (ValueError, TypeError):
                published_dt = datetime.now(timezone.utc)

            # 拉取最近 commit 摘要
            recent_changes = self._get_recent_commits_summary(name)
            raw_summary = f"⭐ {stars} | {language} | {description}"
            if recent_changes:
                raw_summary += f"\n近期更新: {recent_changes}"

            items.append(NewsItem(
                title=name, url=url, source="GitHub",
                published_at=published_dt,
                raw_summary=raw_summary,
            ))
        return items

    @staticmethod
    def _deduplicate(items: list[NewsItem]) -> list[NewsItem]:
        """按 URL 去重，保留首次出现的条目。"""
        seen_urls: set[str] = set()
        unique: list[NewsItem] = []
        for item in items:
            if item.url not in seen_urls:
                seen_urls.add(item.url)
                unique.append(item)
        return unique