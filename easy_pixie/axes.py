"""沿参考线绘制文字与占比分布"""

from .brush import Painter
from .view import Box, Label, View


class AnchoredLabel(Label):
    """按墨迹或行顶对齐参考线，保留小数偏移到最终绘制"""

    normalize_lines = True

    def __init__(self, value, **options):
        self.x = options.pop("x", 0)
        self.anchor = options.pop("x_fraction", None)
        self.y = options.pop("y", 0)
        self.shrink = options.pop("shrink", "true") not in ("false", False)
        self.maximum = options.pop("max_width", None)
        super().__init__(value, **options)

    def content(self, horizontal, vertical):
        limit = horizontal.limit
        if isinstance(self.maximum, str) and self.maximum.endswith("%"):
            if limit is not None:
                limit = int(limit * float(self.maximum[:-1]) / 100)
        elif self.maximum is not None:
            limit = min(limit, int(self.maximum)) if limit is not None else int(self.maximum)
        if limit == 0:
            return Box(0, 0, lambda *_: None)
        font = self.brush(self.weight, self.size)
        if self.mode in ("wrap", "items"):
            return self._wrapped(font, limit, horizontal.factor, width=horizontal.size,
                                 offset=(self.x, self.y))
        shrink = self.shrink and self.mode in ("title", "heading", "number")
        line = self._fit(font, limit, shrink)
        width = horizontal.size if horizontal.size is not None else round(line.width)
        anchor = horizontal.factor if self.anchor is None else float(self.anchor)
        offset = self.x + width * anchor - line.width * horizontal.factor

        top = self.y
        if self.mode in ("title", "heading"):
            top, _ = line.align_ink(top, center=self.mode == "heading")
        elif self.mode == "number":
            top += (self.size - font.size) / 2
        return Box.label(width, self.size,
                         lambda image, x, y: line.draw(image, x + offset, y + top, self.color),
                         font, (top, top))


class Bars(View):
    """叠加柱图，数据为每列的数值和覆盖比例"""

    def __init__(self, values, *, colors, gap=0, minimum=0, **style):
        super().__init__(**style)
        self.values = values
        self.colors = colors
        self.gap = gap
        self.minimum = int(minimum)

    def content(self, horizontal, vertical):
        width, height = horizontal.limit or 0, vertical.size or 0
        peak = max((value for value, _ in self.values), default=0)
        step = width / max(1, len(self.values))

        def draw(image, x, y):
            if not peak:
                return
            painter = Painter(image)
            for index, (value, fraction) in enumerate(self.values):
                if not value:
                    continue
                size = max(self.minimum, round(height * value / peak))
                left = x + index * step + self.gap / 2
                painter.rectangle((left, y + height - size, step - self.gap, size), self.colors[0])
                if fraction:
                    part = max(1, round(size * fraction))
                    painter.rectangle((left, y + height - part, step - self.gap, part),
                                      self.colors[1])

        return Box(width, height, draw)


COMPONENTS = {"AnchoredLabel": AnchoredLabel, "Bars": Bars}
