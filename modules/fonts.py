"""加载内置中文字体（assets/fonts/ 下的 .ttf/.otf/.ttc）并设为全局字体。"""
from __future__ import annotations

import logging

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from .paths import external_root, resource_path

log = logging.getLogger(__name__)

# 内置字体缺失时依次尝试的系统字体
FALLBACK_FAMILIES = ["Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei", "Microsoft YaHei"]


def load_fonts(app: QApplication, point_size: int = 14) -> str:
    families: list[str] = []
    for root in (external_root() / "assets/fonts", resource_path("assets/fonts")):
        if not root.is_dir():
            continue
        for f in sorted(root.iterdir()):
            if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                fid = QFontDatabase.addApplicationFont(str(f))
                if fid >= 0:
                    families += QFontDatabase.applicationFontFamilies(fid)
    available = set(QFontDatabase.families())
    # 界面字体只从含简体中文的字体里选（assets/fonts 里的 Barlow Condensed 只用于数字与英文编号）
    cjk = [f for f in families
           if QFontDatabase.WritingSystem.SimplifiedChinese in QFontDatabase.writingSystems(f)]
    chosen = next((f for f in cjk + FALLBACK_FAMILIES if f in available), None)
    if chosen:
        app.setFont(QFont(chosen, point_size))
        log.info("界面字体：%s", chosen)
    else:
        log.warning("未找到中文字体，中文可能显示为方块；请将字体放入 assets/fonts/")
    return chosen or ""
