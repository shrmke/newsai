"""配置管理器 — 从 .env 文件加载并校验配置"""

import os
from pathlib import Path

from dotenv import load_dotenv


# 项目根目录（newsai/ 所在目录）
_PROJECT_DIR = Path(__file__).resolve().parent

# 必需配置项名称列表
_REQUIRED_FIELDS = [
    "gemini_api_key",
    "smtp_host",
    "smtp_port",
    "smtp_user",
    "smtp_password",
    "recipient_email",
]


class Config:
    """从 .env 文件加载并校验配置"""

    def __init__(
        self,
        gemini_api_key: str = "",
        smtp_host: str = "",
        smtp_port: int = 587,
        smtp_user: str = "",
        smtp_password: str = "",
        recipient_email: str = "",
        schedule_hour: int = 9,
        schedule_minute: int = 0,
        sources: list[str] | None = None,
        keywords_llm: list[str] | None = None,
        keywords_ocr: list[str] | None = None,
        github_orgs_llm: list[str] | None = None,
        github_repos_ocr: list[str] | None = None,
        keywords_hn_llm: list[str] | None = None,
        github_token: str = "",
    ):
        self.gemini_api_key = gemini_api_key
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_user = smtp_user
        self.smtp_password = smtp_password
        self.recipient_email = recipient_email
        self.schedule_hour = schedule_hour
        self.schedule_minute = schedule_minute
        self.sources = sources if sources is not None else []
        self.keywords_llm = keywords_llm if keywords_llm is not None else []
        self.keywords_ocr = keywords_ocr if keywords_ocr is not None else []
        self.github_orgs_llm = github_orgs_llm if github_orgs_llm is not None else []
        self.github_repos_ocr = github_repos_ocr if github_repos_ocr is not None else []
        self.keywords_hn_llm = keywords_hn_llm if keywords_hn_llm is not None else []
        self.github_token = github_token

    def validate(self) -> None:
        """校验所有必需配置项是否已设置，缺失时抛出 ValueError"""
        missing = [
            field for field in _REQUIRED_FIELDS if not getattr(self, field, None)
        ]
        if missing:
            raise ValueError(
                f"缺少必需配置项: {', '.join(missing)}"
            )

    @classmethod
    def load(cls) -> "Config":
        """从 .env 加载配置，校验必需项，缺失则抛出 ValueError"""
        load_dotenv(dotenv_path=_PROJECT_DIR / ".env")

        def _csv(key: str) -> list[str]:
            raw = os.getenv(key, "")
            return [s.strip() for s in raw.split(",") if s.strip()] if raw else []

        config = cls(
            gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
            smtp_host=os.getenv("SMTP_HOST", ""),
            smtp_port=int(os.getenv("SMTP_PORT", "587")),
            smtp_user=os.getenv("SMTP_USER", ""),
            smtp_password=os.getenv("SMTP_PASSWORD", ""),
            recipient_email=os.getenv("RECIPIENT_EMAIL", ""),
            schedule_hour=int(os.getenv("SCHEDULE_HOUR", "9")),
            schedule_minute=int(os.getenv("SCHEDULE_MINUTE", "0")),
            sources=_csv("SOURCES"),
            keywords_llm=_csv("KEYWORDS_LLM"),
            keywords_ocr=_csv("KEYWORDS_OCR"),
            github_orgs_llm=_csv("GITHUB_ORGS_LLM"),
            github_repos_ocr=_csv("GITHUB_REPOS_OCR"),
            keywords_hn_llm=_csv("KEYWORDS_HN_LLM"),
            github_token=os.getenv("GITHUB_TOKEN", ""),
        )
        config.validate()
        return config
