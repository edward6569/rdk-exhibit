import logging
import sys


def setup_logging(level: str = "INFO") -> None:
    """日志输出到 stdout，由 systemd/journald 收集。"""
    logging.basicConfig(
        level=getattr(logging, str(level).upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
        force=True,
    )
