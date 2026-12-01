"""历史回顾页（需求 7.4）：左侧地图面板 + “了解 1945”克制动画，右侧可滚动的历史背景文字。

文字全部来自 data/history.json。地图底图缺失时只画中性示意面板（经纬网格 + 说明文字 + 标注点），
绝不自行绘制任何海岸线或国界轮廓。动画：标注点处柔和闪光 → 光晕扩散 → 少量光点向外飘散并渐隐，
总时长 4 秒，活跃粒子总数 ≤ 150，结束后停止定时器并显示结语。
"""
from __future__ import annotations

import math
import random

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, \
    QRadialGradient
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from modules.touch import enable_kinetic_scroll

from . import theme
from .widgets import Page, header, label

US_ACCENT = theme.US_ACCENT   # 中性色：美国对日使用原子弹的历史背景
CN_ACCENT = theme.ACCENT  # 金色：中国两弹一星
KIND_LABELS = {"us": "历史背景（1945）", "cn": "中国 · 自主研发与和平宗旨"}

ANIM_TOTAL = 4.0        # 秒
FRAME_MS = 33
MAX_PARTICLES = 150
SPAWN_WINDOW = 1.0      # 每个标注点开始后多长时间内持续释放光点
LIFE_MIN, LIFE_MAX = 1.0, 1.8
MAX_STAGGER_SPAN = 1.2  # 最后一个标注点最晚的开始时间


def _as_float(v, default: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if math.isnan(f):
        return default
    return min(1.0, max(0.0, f))


def _glow_sprite(size: int = 48) -> QPixmap:
    """预渲染的柔和光点（白金色径向渐变），绘制粒子时只需缩放贴图，开销低。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = size / 2
    g = QRadialGradient(QPointF(c, c), c)
    g.setColorAt(0.0, QColor(255, 252, 238, 255))
    g.setColorAt(0.25, QColor(255, 236, 180, 200))
    g.setColorAt(0.6, QColor(240, 200, 110, 70))
    g.setColorAt(1.0, QColor(224, 176, 74, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QRectF(0, 0, size, size))
    p.end()
    return pm


class MapView(QWidget):
    """地图面板：底图或中性示意面板、标注点、克制的光晕动画、结语。所有绘制在 paintEvent 中完成。"""

    finished = Signal()

    def __init__(self, image_path, note: str, markers: list, closing: str, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pix = QPixmap(str(image_path)) if image_path else QPixmap()
        self._scaled = QPixmap()
        self._note = note
        self._closing = closing
        self._markers = []
        for m in markers:
            if not isinstance(m, dict):
                continue
            self._markers.append({
                "name": str(m.get("name") or ""),
                "date": str(m.get("date") or ""),
                "x": _as_float(m.get("x"), 0.5),
                "y": _as_float(m.get("y"), 0.5),
            })
        self._sprite = _glow_sprite()
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()
        self._t = 0.0
        self._last = 0.0
        self._running = False
        self._done = False
        self._spawn_acc: list[float] = []
        self._particles: list[list[float]] = []  # [x, y, vx, vy, age, life, size, marker] 坐标相对于标注点像素
        self._rng = random.Random()
        self.peak_particles = 0

    # ---- 状态 ----
    @property
    def has_markers(self) -> bool:
        return bool(self._markers)

    @property
    def running(self) -> bool:
        return self._running

    @property
    def particle_count(self) -> int:
        return len(self._particles)

    def reset(self):
        self.stop()
        self._done = False
        self._t = 0.0
        self.peak_particles = 0
        self.update()

    def stop(self):
        """立即停止动画与定时器（离开页面时调用）。"""
        self._timer.stop()
        self._running = False
        self._particles.clear()
        self.update()

    def start(self):
        if self._running or not self._markers:
            return
        self._done = False
        self._particles.clear()
        self._spawn_acc = [0.0] * len(self._markers)
        self._t = self._last = 0.0
        self.peak_particles = 0
        self._running = True
        self._clock.start()
        self._timer.start()
        self.update()

    def _starts(self) -> list[float]:
        n = len(self._markers)
        stagger = min(0.5, MAX_STAGGER_SPAN / max(1, n - 1))
        return [i * stagger for i in range(n)]

    def _tick(self):
        now = self._clock.elapsed() / 1000.0
        dt = min(0.1, max(0.0, now - self._last))
        self._last = now
        self._t = now
        if now >= ANIM_TOTAL:
            self._timer.stop()
            self._running = False
            self._particles.clear()
            self._done = True
            self.update()
            self.finished.emit()
            return
        # 更新现有光点：缓慢向外飘、逐渐减速
        drag = math.exp(-1.6 * dt)
        alive = []
        for pt in self._particles:
            pt[4] += dt
            if pt[4] >= pt[5]:
                continue
            pt[0] += pt[2] * dt
            pt[1] += pt[3] * dt
            pt[2] *= drag
            pt[3] *= drag
            alive.append(pt)
        self._particles = alive
        # 释放新光点（全局上限 MAX_PARTICLES）
        scale = self._scale()
        for i, st in enumerate(self._starts()):
            u = now - st
            if u < 0 or u > SPAWN_WINDOW:
                continue
            if self._spawn_acc[i] == 0.0:
                want = 28.0  # 初始一小簇
                self._spawn_acc[i] = 1e-6
            else:
                want = 0.0
            self._spawn_acc[i] += 45.0 * dt  # 之后每秒约 45 个
            want += math.floor(self._spawn_acc[i])
            self._spawn_acc[i] -= math.floor(self._spawn_acc[i])
            for _ in range(int(want)):
                if len(self._particles) >= MAX_PARTICLES:
                    break
                self._particles.append(self._new_particle(i, scale))
        self.peak_particles = max(self.peak_particles, len(self._particles))
        self.update()

    def _new_particle(self, marker: int, scale: float) -> list[float]:
        a = self._rng.uniform(0, 2 * math.pi)
        sp = self._rng.uniform(25, 70) * scale
        r0 = self._rng.uniform(0, 6) * scale
        return [math.cos(a) * r0, math.sin(a) * r0, math.cos(a) * sp, math.sin(a) * sp - 6 * scale,
                0.0, self._rng.uniform(LIFE_MIN, LIFE_MAX), self._rng.uniform(5, 11) * scale, float(marker)]

    # ---- 几何 ----
    def _scale(self) -> float:
        return max(0.6, min(1.4, min(self.width(), self.height()) / 420.0))

    def _content_rect(self) -> QRectF:
        """标注点坐标的参照矩形：有底图时为底图实际绘制区域，否则为示意面板内框。"""
        r = QRectF(self.rect())
        if not self._pix.isNull():
            if self._scaled.isNull() or self._scaled.size() != self._pix.size().scaled(
                    self.size(), Qt.AspectRatioMode.KeepAspectRatio):
                self._scaled = self._pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation)
            w, h = self._scaled.width(), self._scaled.height()
            return QRectF(r.left() + (r.width() - w) / 2, r.top() + (r.height() - h) / 2, w, h)
        return r.adjusted(14, 14, -14, -14)

    def _marker_pos(self, m: dict, cr: QRectF) -> QPointF:
        return QPointF(cr.left() + m["x"] * cr.width(), cr.top() + m["y"] * cr.height())

    # ---- 绘制 ----
    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, theme.RADIUS, theme.RADIUS)
        p.setClipPath(clip)
        cr = self._content_rect()
        if not self._pix.isNull():
            p.fillRect(r, QColor(theme.PANEL))
            p.drawPixmap(cr.topLeft(), self._scaled)
        else:
            self._paint_schematic(p, r, cr)
        positions = [self._marker_pos(m, cr) for m in self._markers]
        if self._running:
            self._paint_effects(p, positions)
        obstacles = self._paint_markers(p, positions, r)
        alpha = 1.0 if self._done else (max(0.0, (self._t - 3.0) / 1.0) if self._running else 0.0)
        if alpha > 0 and self._closing:
            self._paint_closing(p, r, alpha, obstacles)
        p.setClipping(False)
        p.setPen(QPen(QColor(theme.CARD_BORDER), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), theme.RADIUS, theme.RADIUS)
        p.end()

    def _paint_schematic(self, p: QPainter, r: QRectF, cr: QRectF):
        """中性示意面板：只有网格纹理与说明文字，不画任何海岸线/国界。"""
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(theme.MAP_TOP))
        g.setColorAt(1, QColor(theme.MAP_BOTTOM))
        p.fillRect(r, g)
        step = max(28.0, min(cr.width(), cr.height()) / 10)
        p.setPen(QPen(QColor(*theme.rgba(theme.GRID, 34)), 1))
        x = cr.left()
        while x <= cr.right() + 0.5:
            p.drawLine(QPointF(x, cr.top()), QPointF(x, cr.bottom()))
            x += step
        y = cr.top()
        while y <= cr.bottom() + 0.5:
            p.drawLine(QPointF(cr.left(), y), QPointF(cr.right(), y))
            y += step
        p.setPen(QPen(QColor(*theme.rgba(theme.GRID, 70)), 1, Qt.PenStyle.DashLine))
        p.drawRect(cr)
        # 说明文字（顶部，醒目）
        text = (self._note + "\n" if self._note else "") + "【示意图 · 底图待替换】"
        f = QFont(self.font())
        f.setPixelSize(theme.FONT_SMALL + 2)
        p.setFont(f)
        fm = QFontMetrics(f)
        box_w = cr.width() - 24
        tr = fm.boundingRect(0, 0, int(box_w - 24), 400, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap), text)
        box = QRectF(cr.left() + 12, cr.top() + 12, box_w, tr.height() + 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(*theme.rgba(theme.BG, 200)))
        p.drawRoundedRect(box, 10, 10)
        p.setPen(QColor(theme.SUBTEXT))
        p.drawText(box.adjusted(12, 8, -12, -8), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)

    def _paint_effects(self, p: QPainter, positions: list[QPointF]):
        s = self._scale()
        starts = self._starts()
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for i, c in enumerate(positions):
            u = self._t - starts[i]
            if u < 0:
                continue
            # 柔和闪光：0.12 s 达到峰值，约 0.9 s 内渐隐
            if u < 0.9:
                a = u / 0.12 if u < 0.12 else max(0.0, 1 - (u - 0.12) / 0.78) ** 2
                rad = (26 + 40 * min(1.0, u / 0.5)) * s
                g = QRadialGradient(c, rad)
                g.setColorAt(0, QColor(255, 250, 235, int(230 * a)))
                g.setColorAt(0.4, QColor(250, 225, 160, int(120 * a)))
                g.setColorAt(1, QColor(224, 176, 74, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(g)
                p.drawEllipse(c, rad, rad)
            # 两道扩散光晕环，逐渐变淡
            for delay, dur, max_r in ((0.1, 2.2, 120.0), (0.5, 2.1, 85.0)):
                k = (u - delay) / dur
                if 0 <= k < 1:
                    ease = 1 - (1 - k) ** 3
                    rr = (8 + max_r * ease) * s
                    a = (1 - k) ** 1.5
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor(255, 226, 160, int(70 * a)), (10 - 6 * k) * s))
                    p.drawEllipse(c, rr, rr)
                    p.setPen(QPen(QColor(255, 248, 230, int(170 * a)), max(1.0, 2.5 * s)))
                    p.drawEllipse(c, rr, rr)
        # 光点
        sw = self._sprite.width()
        src = QRectF(0, 0, sw, sw)
        for pt in self._particles:
            idx = int(pt[7])
            if idx >= len(positions):
                continue
            k = pt[4] / pt[5]
            a = (k / 0.15 if k < 0.15 else (1 - k) / 0.85) * 0.85
            if a <= 0:
                continue
            c = positions[idx]
            sz = pt[6] * (1.0 - 0.3 * k) * 2
            p.setOpacity(a)
            p.drawPixmap(QRectF(c.x() + pt[0] - sz / 2, c.y() + pt[1] - sz / 2, sz, sz), self._sprite, src)
        p.restore()

    def _paint_markers(self, p: QPainter, positions: list[QPointF], bounds: QRectF):
        s = self._scale()
        fn = QFont(self.font())
        fn.setPixelSize(theme.FONT_H2)
        fn.setBold(True)
        fd = QFont(self.font())
        fd.setPixelSize(theme.FONT_SMALL + 1)
        fmn, fmd = QFontMetrics(fn), QFontMetrics(fd)
        placed: list[QRectF] = []
        dots: list[QRectF] = []
        inner = bounds.adjusted(6, 6, -6, -6)
        for m, c in zip(self._markers, positions):
            rad = 8 * s
            dots.append(QRectF(c.x() - rad - 6 * s, c.y() - rad - 6 * s, 2 * (rad + 6 * s), 2 * (rad + 6 * s)))
            # 点
            p.setPen(QPen(QColor(255, 255, 255, 230), 2.5))
            p.setBrush(QColor(theme.ACCENT))
            p.drawEllipse(c, rad, rad)
            p.setPen(QPen(QColor(*theme.rgba(theme.ACCENT, 110)), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, rad + 6 * s, rad + 6 * s)
            if not (m["name"] or m["date"]):
                continue
            # 标签：在右/左/下/上中选第一个不与已放标签重叠、且不出界的位置
            w = max(fmn.horizontalAdvance(m["name"]), fmd.horizontalAdvance(m["date"])) + 20
            h = (fmn.height() if m["name"] else 0) + (fmd.height() if m["date"] else 0) + 10
            gap = rad + 10 * s
            cands = [
                QRectF(c.x() + gap, c.y() - h / 2, w, h),
                QRectF(c.x() - gap - w, c.y() - h / 2, w, h),
                QRectF(c.x() - w / 2, c.y() + gap, w, h),
                QRectF(c.x() - w / 2, c.y() - gap - h, w, h),
            ]

            def fit(rc: QRectF) -> QRectF:
                dx = max(0.0, inner.left() - rc.left()) - max(0.0, rc.right() - inner.right())
                dy = max(0.0, inner.top() - rc.top()) - max(0.0, rc.bottom() - inner.bottom())
                return rc.translated(dx, dy)

            box = None
            for rc in cands:
                rc2 = fit(rc)
                if not any(rc2.intersects(o) for o in placed) and not rc2.contains(c):
                    box = rc2
                    break
            if box is None:
                box = fit(cands[0])
            placed.append(box)
            p.setPen(QPen(QColor(theme.CARD_BORDER), 1))
            p.setBrush(QColor(*theme.rgba(theme.BG, 215)))
            p.drawRoundedRect(box, 8, 8)
            y = box.top() + 5
            if m["name"]:
                p.setFont(fn)
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(box.left() + 10, y, box.width() - 20, fmn.height()),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, m["name"])
                y += fmn.height()
            if m["date"]:
                p.setFont(fd)
                p.setPen(QColor(theme.SUBTEXT))
                p.drawText(QRectF(box.left() + 10, y, box.width() - 20, fmd.height()),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, m["date"])
        return placed + dots

    def _paint_closing(self, p: QPainter, r: QRectF, alpha: float, obstacles: list[QRectF] | None = None):
        f = QFont(self.font())
        f.setPixelSize(theme.FONT_TITLE + 2)
        f.setBold(True)
        fm = QFontMetrics(f)
        tw = min(r.width() - 32, fm.horizontalAdvance(self._closing) + 48)
        tr = fm.boundingRect(0, 0, int(tw - 32), 400, int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                             self._closing)
        h = tr.height() + 24
        cx = r.center().x()
        # 依次尝试：底部 / 顶部 / 中部，选第一个不压住标记点和标签的位置；都不行时用底部
        cands = [QRectF(cx - tw / 2, r.bottom() - h - 18, tw, h),
                 QRectF(cx - tw / 2, r.top() + 18, tw, h),
                 QRectF(cx - tw / 2, r.center().y() - h / 2, tw, h)]
        obstacles = obstacles or []
        box = next((c for c in cands if not any(c.intersects(o) for o in obstacles)), cands[0])
        p.save()
        p.setOpacity(alpha)
        p.setPen(QPen(QColor(theme.ACCENT), 2))
        p.setBrush(QColor(*theme.rgba(theme.BG, 225)))
        p.drawRoundedRect(box, h / 2 if h < 80 else 16, h / 2 if h < 80 else 16)
        p.setFont(f)
        p.setPen(QColor(theme.ACCENT))
        p.drawText(box.adjusted(16, 12, -16, -12), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._closing)
        p.restore()


class SectionCard(QFrame):
    """一段历史文字：左侧色条 + 分类小标签 + 标题 + 正文。us 灰蓝，cn 金色。"""

    def __init__(self, sec: dict, parent=None):
        super().__init__(parent)
        kind = str(sec.get("kind") or "").lower()
        accent = {"us": US_ACCENT, "cn": CN_ACCENT}.get(kind, theme.SUBTEXT)
        tag_text = str(sec.get("label") or KIND_LABELS.get(kind, ""))
        bg = "rgba(143,166,194,0.08)" if kind == "us" else ("rgba(224,176,74,0.08)" if kind == "cn" else theme.CARD_CSS)
        self.setObjectName("histSection")
        self.setStyleSheet(
            f"QFrame#histSection {{ background: {bg}; border: 1px solid {theme.CARD_BORDER_CSS};"
            f" border-left: 6px solid {accent}; border-radius: 12px; }}"
            f" QFrame#histSection QLabel {{ background: transparent; border: none; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 16, 16)
        lay.setSpacing(8)
        if tag_text:
            tag = label(tag_text, "muted", wrap=False)
            tag.setStyleSheet(f"QLabel {{ color: {theme.BG}; background: {accent}; border-radius: 10px;"
                              f" padding: 3px 12px; font-size: {theme.FONT_SMALL + 1}px; font-weight: bold; }}")
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(tag)
            row.addStretch(1)
            lay.addLayout(row)
        heading = str(sec.get("heading") or "")
        if heading:
            h = label(heading, "h2")
            h.setStyleSheet(f"QLabel {{ color: {accent if kind else theme.TEXT}; font-size: {theme.FONT_H2 + 2}px;"
                            f" font-weight: bold; }}")
            lay.addWidget(h)
        text = str(sec.get("text") or "")
        if text:
            b = label(text, "body")
            b.setStyleSheet(f"QLabel {{ font-size: {theme.FONT_BODY + 2}px; color: {theme.TEXT}; }}")
            lay.addWidget(b)


class HistoryPage(Page):
    name = "history"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        data = services.content.load("history")
        if not isinstance(data, dict):
            data = {}
        mp = data.get("map") if isinstance(data.get("map"), dict) else {}
        markers = mp.get("markers") if isinstance(mp.get("markers"), list) else []
        sections = data.get("sections") if isinstance(data.get("sections"), list) else []

        img = mp.get("image")
        self.map = MapView(services.content.asset(img) if isinstance(img, str) else None,
                           str(mp.get("placeholder_note") or ""),
                           markers, str(data.get("closing") or ""))
        self.map.finished.connect(self._on_finished)

        self.btn = QPushButton(str(data.get("button") or "开始"))
        self.btn.setMinimumHeight(theme.MIN_TOUCH + 4)
        self.btn.setMinimumWidth(220)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setStyleSheet(
            f"QPushButton {{ background: {theme.ACCENT}; color: {theme.BG}; border: none; border-radius: 34px;"
            f" font-size: {theme.FONT_H2 + 2}px; font-weight: bold; padding: 6px 36px; }}"
            f" QPushButton:pressed {{ background: {theme.ACCENT_DARK}; }}"
            f" QPushButton:disabled {{ background: {theme.PANEL}; color: {theme.MUTED}; }}")
        self.btn.clicked.connect(self._play)
        self.btn.setEnabled(self.map.has_markers)

        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.map, 1)
        brow = QHBoxLayout()
        brow.addStretch(1)
        brow.addWidget(self.btn)
        brow.addStretch(1)
        left.addLayout(brow)

        # 右侧文字列
        col = QWidget()
        cl = QVBoxLayout(col)
        cl.setContentsMargins(0, 0, 10, 8)
        cl.setSpacing(theme.GAP)
        n = 0
        for sec in sections:
            if isinstance(sec, dict) and (sec.get("heading") or sec.get("text")):
                cl.addWidget(SectionCard(sec))
                n += 1
        if n == 0:
            empty = label("内容整理中，敬请期待", "subtitle")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(f"QLabel {{ font-size: {theme.FONT_H2}px; color: {theme.SUBTEXT}; padding: 40px 0; }}")
            cl.addWidget(empty)
        cl.addStretch(1)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidget(col)
        enable_kinetic_scroll(self.scroll)

        body = QHBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN - 6, theme.MARGIN)
        body.setSpacing(theme.GAP + 4)
        body.addLayout(left, 56)
        body.addWidget(self.scroll, 44)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 8, 0, 0)
        root.setSpacing(4)
        root.addWidget(header(str(data.get("title") or "历史回顾"), str(data.get("subtitle") or ""), kicker="04 / HISTORY"))
        root.addLayout(body, 1)

    @property
    def peak_particles(self) -> int:
        """本次动画中同时活跃的光点峰值（测试用，应 ≤ 150）。"""
        return self.map.peak_particles

    def _play(self):
        if self.map.running or not self.map.has_markers:
            return
        self.btn.setEnabled(False)
        self.map.start()

    def _on_finished(self):
        self.btn.setEnabled(self.map.has_markers)

    def on_enter(self, **kwargs):  # noqa: ARG002
        self.map.reset()
        self.btn.setEnabled(self.map.has_markers)
        self.scroll.verticalScrollBar().setValue(0)

    def on_leave(self):
        self.map.stop()
        self.btn.setEnabled(self.map.has_markers)

    def hideEvent(self, ev):  # noqa: N802
        self.map.stop()
        self.btn.setEnabled(self.map.has_markers)
        super().hideEvent(ev)
