"""retry_with_backoff 单元测试"""

import logging
from unittest.mock import MagicMock, patch

import pytest

from utils import retry_with_backoff

logger = logging.getLogger("test_utils")


class TestRetryWithBackoff:
    """retry_with_backoff 测试"""

    def test_success_on_first_attempt(self):
        """首次调用成功时直接返回结果"""
        func = MagicMock(return_value="ok")
        result = retry_with_backoff(func, max_retries=3, interval=0, logger=logger)
        assert result == "ok"
        assert func.call_count == 1

    def test_success_after_retries(self):
        """前几次失败后成功时返回结果"""
        func = MagicMock(side_effect=[ValueError("fail"), ValueError("fail"), "ok"])
        result = retry_with_backoff(func, max_retries=3, interval=0, logger=logger)
        assert result == "ok"
        assert func.call_count == 3

    def test_all_retries_exhausted(self):
        """所有重试均失败时抛出异常"""
        func = MagicMock(side_effect=ValueError("always fail"))
        with pytest.raises(Exception, match="重试 3 次后仍然失败"):
            retry_with_backoff(func, max_retries=3, interval=0, logger=logger)
        assert func.call_count == 3

    def test_single_retry(self):
        """max_retries=1 时只尝试一次"""
        func = MagicMock(side_effect=RuntimeError("boom"))
        with pytest.raises(Exception, match="重试 1 次后仍然失败"):
            retry_with_backoff(func, max_retries=1, interval=0, logger=logger)
        assert func.call_count == 1

    @patch("utils.time.sleep")
    def test_sleep_called_between_retries(self, mock_sleep):
        """重试之间调用 time.sleep 等待指定间隔"""
        func = MagicMock(side_effect=[ValueError("x"), ValueError("x"), "done"])
        retry_with_backoff(func, max_retries=3, interval=5.0, logger=logger)
        assert mock_sleep.call_count == 2
        mock_sleep.assert_called_with(5.0)

    @patch("utils.time.sleep")
    def test_no_sleep_after_last_failure(self, mock_sleep):
        """最后一次失败后不再 sleep"""
        func = MagicMock(side_effect=ValueError("fail"))
        with pytest.raises(Exception):
            retry_with_backoff(func, max_retries=2, interval=10.0, logger=logger)
        # 2 次重试，只在第 1 次失败后 sleep 1 次
        assert mock_sleep.call_count == 1

    def test_logs_warnings_on_failure(self):
        """每次失败时记录 WARNING 日志"""
        mock_logger = MagicMock()
        func = MagicMock(side_effect=[ValueError("err1"), "ok"])
        retry_with_backoff(func, max_retries=2, interval=0, logger=mock_logger)
        mock_logger.warning.assert_called_once()
        assert "第 1 次尝试失败" in mock_logger.warning.call_args[0][0]

    def test_return_value_preserved(self):
        """返回值类型正确保留"""
        func = MagicMock(return_value={"key": [1, 2, 3]})
        result = retry_with_backoff(func, max_retries=1, interval=0, logger=logger)
        assert result == {"key": [1, 2, 3]}
