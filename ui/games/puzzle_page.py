"""游戏 3：拼大国重器（点击交换拼图）。

把一张主题图片切成 3×3 共 9 块并打乱。点一块选中，再点另一块交换位置（不做拖拽）。
全部复原后播放成功音效，并显示重器名称与年份。图片与文字来自 data/games.json 的 puzzle.items。
"""
from __future__ import annotations

import logging
import random

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from .. import theme
from ..widgets import Page, header, label, load_pixmap
from .common import big_button, play_sfx, section, text

log = logging.getLogger(__name__)

N = 3
GAP = 4
ASPECT = 4 / 3  # 拼图板宽高比


class PuzzleBoard(QWidget):
    swapped = Signal()
    solved = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.src = QPixmap()
        self.order = list(range(N * N))   # order[格子位置] = 图块编号
        self.selected: int | None = None
        self.done = False
        self._scaled_key = None
        self._scaled = QPixmap()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(QSize(360, 270))

    def set_image(self, pix: QPixmap):
        self.src = pix
        self._scaled_key = None
        self.update()

    def shuffle(self):
        idx = list(range(N * N))
        while True:
            random.shuffle(idx)
            if sum(1 for i, v in enumerate(idx) if i == v) <= 1:  # 最多一块恰好在原位
                break
        self.order = idx
        self.selected = None
        self.done = False
        self.update()

    def is_solved(self) -> bool:
        return all(i == v for i, v in enumerate(self.order))

    def board_rect(self) -> QRectF:
        w, h = self.width(), self.height()
        if w / h > ASPECT:
            bw, bh = h * ASPECT, h
        else:
            bw, bh = w, w / ASPECT
        return QRectF((w - bw) / 2, (h - bh) / 2, bw, bh)

    def _cell(self, br: QRectF, pos: int) -> QRectF:
        cw, ch = br.width() / N, br.height() / N
        r, c = divmod(pos, N)
        return QRectF(br.left() + c * cw, br.top() + r * ch, cw, ch)

    def _image(self, size: QSize) -> QPixmap:
        key = (self.src.cacheKey(), size.width(), size.height())
        if key != self._scaled_key:
            self._scaled = self.src.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
            self._scaled_key = key
        return self._scaled

    def mousePressEvent(self, ev):  # noqa: N802
        if self.done:
            return
        br = self.board_rect()
        pt = ev.position()
        if not br.contains(pt):
            return
        c = min(N - 1, int((pt.x() - br.left()) / (br.width() / N)))
        r = min(N - 1, int((pt.y() - br.top()) / (br.height() / N)))
        pos = r * N + c
        if self.selected is None:
            self.selected = pos
        elif self.selected == pos:
            self.selected = None
        else:
            a = self.selected
            self.order[a], self.order[pos] = self.order[pos], self.order[a]
            self.selected = None
            self.swapped.emit()
            if self.is_solved():
                self.done = True
                self.solved.emit()
        self.update()

    def paintEvent(self, _):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        br = self.board_rect()
        p.fillRect(br, QColor(*theme.rgba(theme.BG_EDGE, 130)))
        if self.src.isNull():
            p.setPen(QColor(theme.MUTED))
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, "图片缺失")
            p.end()
            return
        img = self._image(br.size().toSize())
        tw, th = img.width() / N, img.height() / N
        if self.done:
            p.drawPixmap(br.topLeft(), img)
            p.setPen(QPen(QColor(theme.ACCENT), 5))
            p.drawRect(br.adjusted(2, 2, -2, -2))
            p.end()
            return
        for pos, tile in enumerate(self.order):
            cell = self._cell(br, pos).adjusted(GAP / 2, GAP / 2, -GAP / 2, -GAP / 2)
            tr, tc = divmod(tile, N)
            srect = QRect(int(tc * tw), int(tr * th), int(tw), int(th))
            path = QPainterPath()
            path.addRoundedRect(cell, 6, 6)
            p.save()
            p.setClipPath(path)
            p.drawPixmap(cell, img, QRectF(srect))
            p.restore()
            if pos == self.selected:
                p.fillPath(path, QColor(*theme.rgba(theme.ACCENT, 70)))
                p.setPen(QPen(QColor(theme.ACCENT), 5))
            else:
                p.setPen(QPen(QColor(theme.CARD_BORDER), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.end()


class PuzzleGamePage(Page):
    name = "game_puzzle"

    def __init__(self, services, parent=None):
        super().__init__(services, parent)
        cfg = section(services.content.load("games"), "puzzle")
        self.items = self._load_items(cfg)
        self.item: dict | None = None
        self.swaps = 0

        self.board = PuzzleBoard()
        self.board.swapped.connect(self._on_swap)
        self.board.solved.connect(self._on_solved)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.thumb_cap = label("参考图", "muted")
        self.thumb = QLabel()
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet(f"border: 2px solid {theme.CARD_BORDER}; border-radius: 8px;")
        self.name_lbl = label("", "title")
        self.name_lbl.setStyleSheet(f"color: {theme.ACCENT}; font-size: 30px; font-weight: bold;")
        self.year_lbl = label("", "h2")
        self.year_lbl.setStyleSheet(f"color: {theme.TEXT};")
        self.info_lbl = label("", "body")
        self.info_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.count_lbl = label("", "h2")
        self.hint_lbl = label("先点一块，再点另一块，两块就会交换位置。", "muted")
        side.addWidget(self.thumb_cap)
        side.addWidget(self.thumb)
        side.addWidget(self.name_lbl)
        side.addWidget(self.year_lbl)
        side.addWidget(self.count_lbl)
        side.addWidget(self.hint_lbl)
        side.addWidget(self.info_lbl, 1)
        side.addStretch(0)
        self.restart = big_button("重新打乱")
        self.restart.clicked.connect(self.new_game)
        back = big_button("换个游戏")
        back.clicked.connect(lambda: self.s.nav("games"))
        side.addWidget(self.restart)
        side.addWidget(back)
        side_w = QWidget()
        side_w.setFixedWidth(300)
        side_w.setLayout(side)

        body = QHBoxLayout()
        body.setContentsMargins(theme.MARGIN, 0, theme.MARGIN, 0)
        body.setSpacing(theme.GAP)
        body.addWidget(self.board, 1)
        body.addWidget(side_w)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, theme.MARGIN)
        root.setSpacing(8)
        root.addWidget(header(text(cfg.get("title"), "拼大国重器"),
                              text(cfg.get("subtitle"), "先点一块，再点另一块，两块交换位置"), kicker="06-3 / PUZZLE"))
        root.addLayout(body, 1)

    def _load_items(self, cfg: dict) -> list[dict]:
        out = []
        for it in cfg.get("items", []) if isinstance(cfg.get("items"), list) else []:
            if not isinstance(it, dict):
                continue
            path = self.s.content.asset(it.get("image"))
            if path is None:
                log.error("拼大国重器：图片 %s 缺失，已跳过", it.get("image"))
                continue
            out.append({"path": path, "crop": it.get("crop"), "name": text(it.get("name")),
                        "year": text(it.get("year")), "text": text(it.get("text"))})
        return out

    def _pixmap(self, item: dict) -> QPixmap:
        if "pix" in item:
            return item["pix"]
        pix = load_pixmap(item["path"], 1280)
        crop = item.get("crop")
        if (isinstance(crop, list) and len(crop) == 4 and all(isinstance(v, int) for v in crop)
                and crop[2] > 0 and crop[3] > 0):
            pix = pix.copy(QRect(*crop))
        else:  # 没写裁剪范围：从中间裁成 4:3
            w, h = pix.width(), pix.height()
            if w / max(1, h) > ASPECT:
                nw = int(h * ASPECT)
                pix = pix.copy((w - nw) // 2, 0, nw, h)
            else:
                nh = int(w / ASPECT)
                pix = pix.copy(0, (h - nh) // 2, w, nh)
        item["pix"] = pix
        return pix

    def new_game(self):
        self.swaps = 0
        if not self.items:
            self.board.set_image(QPixmap())
            self._set_solved_view(False)
            return
        choices = [i for i in self.items if i is not self.item] or self.items
        self.item = random.choice(choices)
        pix = self._pixmap(self.item)
        self.board.set_image(pix)
        self.thumb.setPixmap(pix.scaled(QSize(280, 210), Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
        self.board.shuffle()
        self._set_solved_view(False)
        self._update_count()

    def _set_solved_view(self, solved: bool):
        for w in (self.name_lbl, self.year_lbl, self.info_lbl):
            w.setVisible(solved)
        for w in (self.thumb_cap, self.thumb, self.hint_lbl):
            w.setVisible(not solved)
        self.restart.setText("再玩一次" if solved else "重新打乱")
        if solved and self.item:
            self.name_lbl.setText(self.item["name"])
            self.year_lbl.setText(self.item["year"])
            self.info_lbl.setText(self.item["text"])

    def _update_count(self):
        self.count_lbl.setText(("拼好了！用了 " if self.board.done else "已交换 ") + f"{self.swaps} 次")

    def _on_swap(self):
        self.swaps += 1
        self._update_count()

    def _on_solved(self):
        play_sfx(self.s, "win")
        self._set_solved_view(True)
        self._update_count()

    def on_enter(self, **kwargs):
        self.new_game()
