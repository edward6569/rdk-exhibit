"""统一视觉常量（默认“中国红”：正红底 + 深红卡片 + 金色强调）。

所有尺寸按 1024×600 逻辑像素设计。左上角 SAFE×SAFE 区域留给“返回主页”悬浮按钮，页面不得在此放内容。
"""

import os

# 配色方案：环境变量 EXHIBIT_THEME 选择（blue / red / red_bright），默认 red_bright（中国红）。
PALETTES: dict[str, dict[str, str]] = {
    "blue": dict(BG="#0b1a30", PANEL="#13294a", CARD="#1c3a66", CARD_BORDER="#2d5590",
                 ACCENT="#e0b04a", ACCENT_DARK="#b88a2c", TEXT="#f2f5fa", SUBTEXT="#a9bbd6", MUTED="#6f84a3",
                 MAP_TOP="#16304f", MAP_BOTTOM="#0e2140", GRID="#7896be", IMG_TOP="#24467a", IMG_BOTTOM="#142b4d",
                 US_ACCENT="#8fa6c2"),
    # 深红 + 金：深酒红底，卡片暗红，金色强调
    "red": dict(BG="#2a0b0e", PANEL="#3e1116", CARD="#5c1a20", CARD_BORDER="#8c2f35",
                ACCENT="#f2c35b", ACCENT_DARK="#c9973a", TEXT="#fbf3ea", SUBTEXT="#e2bcb0", MUTED="#a87d74",
                MAP_TOP="#4a161b", MAP_BOTTOM="#2e0d10", GRID="#d89a8e", IMG_TOP="#6e2229", IMG_BOTTOM="#3e1116",
                US_ACCENT="#b8aaa4"),
    # 中国红：正红底，深红卡片，金色强调
    "red_bright": dict(BG="#a3151c", PANEL="#7d0f15", CARD="#8e1219", CARD_BORDER="#d0504f",
                       ACCENT="#ffd166", ACCENT_DARK="#d9a83c", TEXT="#fffaf2", SUBTEXT="#ffd9cc", MUTED="#e3a59b",
                       MAP_TOP="#8a1219", MAP_BOTTOM="#6a0c12", GRID="#ffc4b8", IMG_TOP="#b3262c", IMG_BOTTOM="#7d0f15",
                       US_ACCENT="#e6d6cf"),
}
THEME = os.environ.get("EXHIBIT_THEME", "red_bright")
if THEME not in PALETTES:
    THEME = "red_bright"
_P = PALETTES[THEME]

BG = _P["BG"]
PANEL = _P["PANEL"]
CARD = _P["CARD"]
CARD_BORDER = _P["CARD_BORDER"]
ACCENT = _P["ACCENT"]
ACCENT_DARK = _P["ACCENT_DARK"]
TEXT = _P["TEXT"]
SUBTEXT = _P["SUBTEXT"]
MUTED = _P["MUTED"]
MAP_TOP = _P["MAP_TOP"]          # 历史回顾示意面板渐变
MAP_BOTTOM = _P["MAP_BOTTOM"]
GRID = _P["GRID"]                # 示意面板网格线（再叠加透明度）
IMG_TOP = _P["IMG_TOP"]          # 缺图占位渐变
IMG_BOTTOM = _P["IMG_BOTTOM"]
US_ACCENT = _P["US_ACCENT"]      # 历史回顾“1945 背景”中性色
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


def base_stylesheet() -> str:
    return f"""
    QWidget {{ color: {TEXT}; font-size: {FONT_BODY}px; }}
    QWidget#page, QWidget#root {{ background: {BG}; }}
    QLabel#title {{ font-size: {FONT_TITLE}px; font-weight: bold; color: {TEXT}; }}
    QLabel#subtitle {{ font-size: {FONT_SMALL}px; color: {SUBTEXT}; }}
    QLabel#h2 {{ font-size: {FONT_H2}px; font-weight: bold; color: {ACCENT}; }}
    QLabel#body {{ font-size: {FONT_BODY}px; color: {TEXT}; }}
    QLabel#muted {{ font-size: {FONT_SMALL}px; color: {MUTED}; }}
    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical, QScrollBar:horizontal {{ background: transparent; width: 6px; height: 6px; margin: 0; }}
    QScrollBar::handle {{ background: {CARD_BORDER}; border-radius: 3px; min-height: 30px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
    QPushButton {{ background: {CARD}; color: {TEXT}; border: 1px solid {CARD_BORDER}; border-radius: 12px;
                   font-size: {FONT_BODY}px; padding: 8px 16px; min-height: {MIN_TOUCH - 18}px; }}
    QPushButton:pressed {{ background: {ACCENT}; color: {BG}; }}
    QPushButton:disabled {{ background: {PANEL}; color: {MUTED}; border-color: {PANEL}; }}
    """
