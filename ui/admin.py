"""管理员入口：数字密码框 + 管理页（硬件自检、退出程序）。"""
from __future__ import annotations

import hashlib
import hmac
import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QGridLayout, QLabel, QPushButton, QVBoxLayout

from . import theme

log = logging.getLogger(__name__)


def _expected_hash(cfg: dict) -> str:
    kiosk = (cfg or {}).get("kiosk") or {}
    h = str(kiosk.get("admin_password_sha256") or "").strip().lower()
    return h if len(h) == 64 and all(c in "0123456789abcdef" for c in h) else ""


def admin_configured(cfg: dict) -> bool:
    return bool(_expected_hash(cfg))


def check_password(cfg: dict, pin: str) -> bool:
    """未配置或格式错误时一律拒绝（fail closed）。
    生成哈希：python3 -c "import hashlib;print(hashlib.sha256(b'你的数字密码').hexdigest())"
    """
    expected = _expected_hash(cfg)
    if not expected:
        log.error("admin_password_sha256 未配置或格式错误，管理员入口已锁定")
        return False
    return bool(pin) and hmac.compare_digest(hashlib.sha256(pin.encode()).hexdigest(), expected)


class PinDialog(QDialog):
    """触摸数字键盘。accepted 表示密码正确。"""

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self._cfg = cfg
        self._pin = ""
        self.setModal(True)
        self.setStyleSheet(theme.base_stylesheet() + f"QDialog {{ background: {theme.PANEL}; border: 2px solid {theme.ACCENT}; }}")
        self.setFixedSize(360, 470)
        self._display = QLabel("请输入管理员密码")
        self._display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._display.setStyleSheet(f"font-size: {theme.FONT_H2}px; padding: 8px;")
        grid = QGridLayout()
        grid.setSpacing(8)
        keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "取消", "0", "确定"]
        for i, k in enumerate(keys):
            b = QPushButton(k)
            b.setMinimumSize(96, 72)
            b.clicked.connect(lambda _=False, k=k: self._press(k))
            grid.addWidget(b, i // 3, i % 3)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.addWidget(self._display)
        lay.addLayout(grid)

    def _press(self, k: str):
        if k == "取消":
            self.reject()
        elif k == "确定":
            if not admin_configured(self._cfg):
                self._pin = ""
                self._display.setText("未配置管理员密码")
            elif check_password(self._cfg, self._pin):
                self.accept()
            else:
                self._pin = ""
                self._display.setText("密码错误")
        elif len(self._pin) < 12:
            self._pin += k
            self._display.setText("●" * len(self._pin))
