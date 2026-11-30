"""统一视觉常量（占位风格：深蓝 + 金色，待甲方提供设计素材后替换）。

所有尺寸按 1024×600 逻辑像素设计。左上角 SAFE×SAFE 区域留给“返回主页”悬浮按钮，页面不得在此放内容。
"""

BG = "#0b1a30"
PANEL = "#13294a"
CARD = "#1c3a66"
CARD_BORDER = "#2d5590"
ACCENT = "#e0b04a"
ACCENT_DARK = "#b88a2c"
TEXT = "#f2f5fa"
SUBTEXT = "#a9bbd6"
MUTED = "#6f84a3"
OK = "#3ecf6e"
DANGER = "#e0604a"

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
