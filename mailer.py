"""邮件发送器 — 通过 SMTP 发送 HTML 邮件"""

import logging
import os
import smtplib
from email.mime.text import MIMEText
from pathlib import Path

from config import Config
from utils import retry_with_backoff

logger = logging.getLogger(__name__)

# 本地备份目录
_REPORTS_DIR = Path(__file__).resolve().parent / "reports"


class Mailer:
    """通过 SMTP 发送 HTML 格式的每日资讯邮件。"""

    def __init__(self, config: Config) -> None:
        self.config = config

    def send(self, html_content: str, date: str) -> bool:
        """发送 HTML 邮件。

        主题格式为 "每日AI资讯摘要 - {date}"。
        发送失败时重试最多3次（间隔10秒），仍失败则保存本地备份。

        Args:
            html_content: 邮件 HTML 正文。
            date: 报告日期，格式 YYYY-MM-DD。

        Returns:
            True 表示邮件发送成功，False 表示发送失败已保存本地备份。
        """
        subject = f"每日AI资讯摘要 - {date}"

        msg = MIMEText(html_content, "html", "utf-8")
        msg["Subject"] = subject
        msg["From"] = self.config.smtp_user
        msg["To"] = self.config.recipient_email

        def _do_send() -> None:
            port = self.config.smtp_port
            if port == 465:
                with smtplib.SMTP_SSL(self.config.smtp_host, port) as server:
                    server.login(self.config.smtp_user, self.config.smtp_password)
                    server.sendmail(
                        self.config.smtp_user,
                        self.config.recipient_email,
                        msg.as_string(),
                    )
            else:
                with smtplib.SMTP(self.config.smtp_host, port) as server:
                    server.starttls()
                    server.login(self.config.smtp_user, self.config.smtp_password)
                    server.sendmail(
                        self.config.smtp_user,
                        self.config.recipient_email,
                        msg.as_string(),
                    )

        try:
            retry_with_backoff(_do_send, max_retries=3, interval=10, logger=logger)
            logger.info(f"邮件发送成功: {subject}")
            return True
        except Exception as e:
            logger.error(f"邮件发送失败（重试耗尽）: {e}")
            backup_path = self._save_backup(html_content, date)
            logger.error(f"报告已保存到本地备份: {backup_path}")
            return False

    def _save_backup(self, html_content: str, date: str) -> str:
        """保存报告到本地 reports/ 目录。

        Args:
            html_content: HTML 报告内容。
            date: 报告日期，格式 YYYY-MM-DD。

        Returns:
            保存的文件路径。
        """
        os.makedirs(_REPORTS_DIR, exist_ok=True)
        filepath = _REPORTS_DIR / f"report_{date}.html"
        filepath.write_text(html_content, encoding="utf-8")
        logger.info(f"本地备份已保存: {filepath}")
        return str(filepath)
