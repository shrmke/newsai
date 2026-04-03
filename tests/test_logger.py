"""日志模块单元测试"""

import logging
import os
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from logger import setup_logging

_LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


@pytest.fixture(autouse=True)
def _reset_root_logger():
    """每个测试前后重置根 logger"""
    root = logging.getLogger()
    original_handlers = root.handlers[:]
    original_level = root.level
    yield
    root.handlers = original_handlers
    root.level = original_level


class TestSetupLogging:
    """setup_logging 功能测试"""

    def test_root_logger_has_two_handlers(self):
        """配置后根 logger 应有控制台和文件两个 handler"""
        setup_logging()
        root = logging.getLogger()
        assert len(root.handlers) == 2

    def test_has_stream_handler(self):
        """应包含 StreamHandler（控制台输出）"""
        setup_logging()
        root = logging.getLogger()
        handler_types = [type(h) for h in root.handlers]
        assert logging.StreamHandler in handler_types

    def test_has_file_handler(self):
        """应包含 FileHandler（文件输出）"""
        setup_logging()
        root = logging.getLogger()
        handler_types = [type(h) for h in root.handlers]
        assert logging.FileHandler in handler_types

    def test_log_format_contains_required_fields(self):
        """日志格式应包含时间戳、级别、模块名和消息"""
        setup_logging()
        root = logging.getLogger()
        for handler in root.handlers:
            fmt = handler.formatter._fmt
            assert "%(asctime)s" in fmt
            assert "%(levelname)s" in fmt
            assert "%(name)s" in fmt
            assert "%(message)s" in fmt

    def test_log_file_named_with_date(self):
        """日志文件应以 newsai_YYYY-MM-DD.log 格式命名"""
        setup_logging()
        root = logging.getLogger()
        file_handlers = [h for h in root.handlers if isinstance(h, logging.FileHandler)]
        assert len(file_handlers) == 1
        filepath = file_handlers[0].baseFilename
        expected_name = f"newsai_{datetime.now().strftime('%Y-%m-%d')}.log"
        assert filepath.endswith(expected_name)

    def test_log_file_in_logs_directory(self):
        """日志文件应位于 logs/ 目录下"""
        setup_logging()
        root = logging.getLogger()
        file_handlers = [h for h in root.handlers if isinstance(h, logging.FileHandler)]
        filepath = Path(file_handlers[0].baseFilename)
        assert filepath.parent == _LOGS_DIR

    def test_default_level_is_info(self):
        """默认日志级别应为 INFO"""
        setup_logging()
        root = logging.getLogger()
        assert root.level == logging.INFO

    def test_custom_level(self):
        """应支持自定义日志级别"""
        setup_logging(level=logging.DEBUG)
        root = logging.getLogger()
        assert root.level == logging.DEBUG

    def test_no_duplicate_handlers_on_repeated_calls(self):
        """多次调用 setup_logging 不应产生重复 handler"""
        setup_logging()
        setup_logging()
        root = logging.getLogger()
        assert len(root.handlers) == 2

    def test_child_logger_inherits_config(self):
        """子模块 logger 应继承根 logger 的配置"""
        setup_logging()
        child = logging.getLogger("test_module")
        assert child.getEffectiveLevel() == logging.INFO

    def test_writes_to_log_file(self, tmp_path):
        """验证日志消息确实写入文件"""
        setup_logging()
        test_logger = logging.getLogger("test_write")
        test_logger.info("测试日志消息")

        # 刷新 handler
        root = logging.getLogger()
        for h in root.handlers:
            h.flush()

        log_file = _LOGS_DIR / f"newsai_{datetime.now().strftime('%Y-%m-%d')}.log"
        content = log_file.read_text(encoding="utf-8")
        assert "测试日志消息" in content
