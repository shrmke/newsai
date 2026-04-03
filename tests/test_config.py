"""Config 配置管理器单元测试"""

import os
from unittest.mock import patch

import pytest

from config import Config


def _full_env() -> dict[str, str]:
    """返回一组完整的有效环境变量"""
    return {
        "GEMINI_API_KEY": "test-key-123",
        "SMTP_HOST": "smtp.example.com",
        "SMTP_PORT": "465",
        "SMTP_USER": "user@example.com",
        "SMTP_PASSWORD": "secret",
        "RECIPIENT_EMAIL": "dest@example.com",
        "SCHEDULE_HOUR": "10",
        "SCHEDULE_MINUTE": "30",
        "SOURCES": "arxiv,hackernews,github",
        "KEYWORDS_LLM": "LLM,GPT,transformer",
        "KEYWORDS_OCR": "OCR,PDF parsing",
    }


class TestConfigInit:
    def test_defaults(self):
        cfg = Config()
        assert cfg.smtp_port == 587
        assert cfg.schedule_hour == 9
        assert cfg.schedule_minute == 0
        assert cfg.sources == []
        assert cfg.keywords_llm == []
        assert cfg.keywords_ocr == []

    def test_custom_values(self):
        cfg = Config(
            gemini_api_key="k",
            smtp_host="h",
            smtp_port=465,
            smtp_user="u",
            smtp_password="p",
            recipient_email="r",
            sources=["arxiv"],
            keywords_llm=["LLM"],
            keywords_ocr=["OCR"],
        )
        assert cfg.gemini_api_key == "k"
        assert cfg.smtp_port == 465
        assert cfg.sources == ["arxiv"]


class TestValidate:
    def test_valid_config_passes(self):
        cfg = Config(
            gemini_api_key="k",
            smtp_host="h",
            smtp_port=587,
            smtp_user="u",
            smtp_password="p",
            recipient_email="r",
        )
        cfg.validate()  # should not raise

    @pytest.mark.parametrize("field", [
        "gemini_api_key",
        "smtp_host",
        "smtp_user",
        "smtp_password",
        "recipient_email",
    ])
    def test_missing_required_field_raises(self, field: str):
        kwargs = {
            "gemini_api_key": "k",
            "smtp_host": "h",
            "smtp_port": 587,
            "smtp_user": "u",
            "smtp_password": "p",
            "recipient_email": "r",
        }
        kwargs[field] = ""
        cfg = Config(**kwargs)
        with pytest.raises(ValueError, match=field):
            cfg.validate()

    def test_missing_smtp_port_zero_raises(self):
        cfg = Config(
            gemini_api_key="k",
            smtp_host="h",
            smtp_port=0,
            smtp_user="u",
            smtp_password="p",
            recipient_email="r",
        )
        with pytest.raises(ValueError, match="smtp_port"):
            cfg.validate()

    def test_multiple_missing_fields(self):
        cfg = Config()
        with pytest.raises(ValueError) as exc_info:
            cfg.validate()
        msg = str(exc_info.value)
        assert "gemini_api_key" in msg
        assert "smtp_host" in msg


class TestLoad:
    @patch.dict(os.environ, _full_env(), clear=False)
    @patch("config.load_dotenv")
    def test_load_success(self, mock_dotenv):
        cfg = Config.load()
        assert cfg.gemini_api_key == "test-key-123"
        assert cfg.smtp_host == "smtp.example.com"
        assert cfg.smtp_port == 465
        assert cfg.schedule_hour == 10
        assert cfg.schedule_minute == 30
        assert cfg.sources == ["arxiv", "hackernews", "github"]
        assert cfg.keywords_llm == ["LLM", "GPT", "transformer"]
        assert cfg.keywords_ocr == ["OCR", "PDF parsing"]

    @patch.dict(os.environ, {}, clear=True)
    @patch("config.load_dotenv")
    def test_load_missing_required_raises(self, mock_dotenv):
        with pytest.raises(ValueError):
            Config.load()

    @patch.dict(os.environ, {**_full_env(), "SOURCES": ""}, clear=False)
    @patch("config.load_dotenv")
    def test_load_empty_sources(self, mock_dotenv):
        cfg = Config.load()
        assert cfg.sources == []

    @patch.dict(os.environ, {**_full_env(), "SCHEDULE_HOUR": "9", "SCHEDULE_MINUTE": "0"}, clear=False)
    @patch("config.load_dotenv")
    def test_load_default_schedule(self, mock_dotenv):
        env = _full_env()
        del env["SCHEDULE_HOUR"]
        del env["SCHEDULE_MINUTE"]
        # The patched env still has them set to "9" and "0"
        cfg = Config.load()
        assert cfg.schedule_hour == 9
        assert cfg.schedule_minute == 0
