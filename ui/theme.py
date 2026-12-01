"""统一视觉常量：“星河”中国红主题（深红径向渐变底 + 星点轨道 + 金色细线）。

所有尺寸按 1024×600 逻辑像素设计。左上角 SAFE×SAFE 区域留给“返回主页”悬浮按钮，页面不得在此放内容。
背景（渐变、星点、轨道线）由 backdrop() 按窗口尺寸绘制一次并缓存，运行时只做贴图，不做模糊或混合。
"""

from __future__ import annotations

import random

BG = "#7e0c13"            # 主底色（也用作金色按钮上的文字色）
BG_CENTER = "#b0161e"     # 径向渐变中心（偏右上）
BG_EDGE = "#4e0509"       # 径向渐变边缘
PANEL = "#5a070c"         # 面板 / 禁用态
CARD = "#6a0a10"          # 卡片底
CARD_BORDER = "#9e4f35"   # 卡片描边（金色 35% 叠在深红上的效果，取实色以省去运行时混合）
ACCENT = "#ffcf7a"        # 金色强调
ACCENT_DARK = "#d9a24e"
TEXT = "#fff4ee"
SUBTEXT = "#f3c3b3"
MUTED = "#c98d80"
MAP_TOP = "#6e0a10"       # 历史回顾示意面板渐变
MAP_BOTTOM = "#4a0509"
GRID = "#ffcf7a"          # 示意面板网格线（再叠加透明度）
IMG_TOP = "#740c13"       # 缺图占位渐变
IMG_BOTTOM = "#4e060b"
US_ACCENT = "#d9c7bf"     # 历史回顾“1945 背景”中性色
CARD_CSS = "rgba(78, 5, 9, 0.47)"           # 样式表用的半透明卡片底（与 widgets.paint_card 一致）
CARD_BORDER_CSS = "rgba(255, 207, 122, 0.37)"  # 样式表用的金色细描边
OK = "#3ecf6e"
DANGER = "#e0604a"


def rgba(hex_color: str, alpha: int) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha


SAFE = 80          # 左上角保留区边长
MARGIN = 16        # 页面外边距
GAP = 16           # 控件间距
MIN_TOUCH = 64     # 最小触摸尺寸
RADIUS = 16

FONT_TITLE = 28    # px
FONT_H2 = 22
FONT_BODY = 17
FONT_SMALL = 14

# 数字 / 英文编号字体（assets/fonts/BarlowCondensed-*.ttf，SIL OFL）；缺失时回退到界面字体
NUM_FAMILY = "Barlow Condensed"


def num_font(px: int, bold: bool = True):
    """年份、编号、英文小标题用的窄体数字字体。"""
    from PySide6.QtGui import QFont, QFontDatabase
    f = QFont()
    if NUM_FAMILY in QFontDatabase.families():
        f.setFamilies([NUM_FAMILY, QFont().family()])  # 中文字符回退到界面字体
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def num_css(px: int, spacing: int = 0) -> str:
    """样式表版本的 num_font（用于 QLabel）。"""
    return (f'font-family: "{NUM_FAMILY}"; font-size: {px}px; font-weight: bold;'
            + (f" letter-spacing: {spacing}px;" if spacing else ""))


_BACKDROP: dict = {}


def backdrop(w: int, h: int):
    """整屏背景：径向渐变 + 星点 + 两条轨道线。按尺寸缓存，只画一次。"""
    key = (w, h)
    if key in _BACKDROP:
        return _BACKDROP[key]
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient
    pm = QPixmap(max(1, w), max(1, h))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QRadialGradient(QPointF(w * 0.70, h * 0.30), max(w, h) * 0.85)
    g.setColorAt(0.0, QColor(BG_CENTER))
    g.setColorAt(0.55, QColor(BG))
    g.setColorAt(1.0, QColor(BG_EDGE))
    p.fillRect(pm.rect(), g)
    # 轨道线
    p.setBrush(Qt.BrushStyle.NoBrush)
    for cx, cy, rw, rh, ang, a in ((0.88, 0.05, 0.42, 0.36, -14, 46), (0.25, 0.92, 0.50, 0.40, 8, 34)):
        p.save()
        p.translate(w * cx, h * cy)
        p.rotate(ang)
        p.setPen(QPen(QColor(*rgba(ACCENT, a)), 1))
        p.drawEllipse(QRectF(-w * rw, -h * rh, w * rw * 2, h * rh * 2))
        p.restore()
    # 星点（固定种子，每次启动位置一致）
    rnd = random.Random(1970)
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(int(w * h / 7000)):
        x, y = rnd.random() * w, rnd.random() * h
        r = rnd.choice((0.6, 0.8, 0.8, 1.0, 1.3))
        col = ACCENT if rnd.random() < 0.4 else "#ffffff"
        p.setBrush(QColor(*rgba(col, rnd.randint(70, 170))))
        p.drawEllipse(QPointF(x, y), r, r)
    p.end()
    _BACKDROP.clear()
    _BACKDROP[key] = pm
    return pm


def base_stylesheet() -> str:
    return f"""
    QWidget {{ color: {TEXT}; font-size: {FONT_BODY}px; }}
    QWidget#page {{ background: transparent; }}
    QWidget#root {{ background: {BG}; }}
    QLabel#title {{ font-size: {FONT_TITLE}px; font-weight: bold; color: {TEXT}; letter-spacing: 3px; }}
    QLabel#kicker {{ {num_css(13, 3)} color: {ACCENT}; }}
    QLabel#subtitle {{ font-size: {FONT_SMALL}px; color: {SUBTEXT}; }}
    QLabel#h2 {{ font-size: {FONT_H2}px; font-weight: bold; color: {ACCENT}; }}
    QLabel#body {{ font-size: {FONT_BODY}px; color: {TEXT}; }}
    QLabel#muted {{ font-size: {FONT_SMALL}px; color: {MUTED}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; width: 6px; height: 6px; margin: 0; }}
    QScrollBar::handle {{ background: {CARD_BORDER}; border-radius: 3px; min-height: 30px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
    QPushButton {{ background: {CARD_CSS}; color: {TEXT}; border: 1px solid {CARD_BORDER_CSS}; border-radius: 12px;
                   font-size: {FONT_BODY}px; padding: 8px 16px; min-height: {MIN_TOUCH - 18}px; }}
    QPushButton:pressed {{ background: {ACCENT}; color: {BG}; border-color: {ACCENT}; }}
    QPushButton:disabled {{ background: {PANEL}; color: {MUTED}; border-color: {PANEL}; }}
    """
