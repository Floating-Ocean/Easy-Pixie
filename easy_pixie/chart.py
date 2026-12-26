"""共享零基线的非负数值分布图"""

from math import ceil, isfinite
from typing import ClassVar, NamedTuple

import pixie

from .brush import Painter, paint, parse_color
from .view import Box, Text, View
from .xml_values import boolean, words

__all__ = ["Chart", "Bars"]


class _Style(NamedTuple):
    axis_color: str = "#8ba0b8"
    legend: bool = True
    label_size: int = 16
    stroke_width: int = 3
    tick_step: int = 0
    smooth: bool = True
    area: bool = True
    empty_text: str = "暂无数据"


def _ratio(value, peak):
    try:
        return float(value / peak)
    except TypeError:
        # Decimal 与 float 不能直接相除。
        return float(value) / float(peak)


def _curve(points, smooth):
    path = pixie.Path()
    x, y = points[0]
    path.move_to(x, y)
    for nx, ny in points[1:]:
        if smooth:
            # 各序列使用相同的平滑插值，不越过相邻采样值
            for j in range(1, 17):
                t = j / 16
                path.line_to(x + t*(nx-x), y + t*t*(3-2*t)*(ny-y))
        else:
            path.line_to(nx, ny)
        x, y = nx, ny
    return path


def _area(image, points, color, bottom, curve):
    path = pixie.Path()
    path.add_path(curve)
    path.line_to(points[-1][0], bottom)
    path.line_to(points[0][0], bottom)
    path.close_path()
    gradient = pixie.Paint(pixie.LINEAR_GRADIENT_PAINT)
    rgb = parse_color(color)
    for stop, y in enumerate((min(y for _, y in points), bottom)):
        gradient.gradient_handle_positions.append(pixie.Vector2(0, y))
        tint = pixie.Color(rgb.r, rgb.g, rgb.b, rgb.a*0.32*(1-stop))
        gradient.gradient_stops.append(pixie.ColorStop(tint, stop))
    image.fill_path(path, gradient)


class Chart(View):
    """绘制折线或分组柱状图，所有序列共用同一量程和横轴标签"""

    uses_font_family = True
    xml_attributes: ClassVar = {
        "colors": words, "labels": words, "area": boolean, "smooth": boolean,
        "legend": boolean, "label_size": int, "stroke_width": float, "tick_step": int,
    }

    def __init__(self, series, *, labels=None, kind="line", **options):
        colors = options.pop("colors", ("#81b5ff", "#4de0b4", "#ffbc69", "#c599ff"))
        self.colors = tuple(colors)
        self.family = options.pop("font_family", None)
        self.chart = _Style(**{k: options.pop(k) for k in _Style._fields if k in options})
        super().__init__(**options)
        if kind not in ("line", "bar") or not series or not self.colors:
            raise ValueError("请指定 line 或 bar、数据序列和颜色")
        self.kind = kind
        self.series = {k: tuple(v) for k, v in series.items()}
        count = len(next(iter(self.series.values())))
        self.labels = list(map(str, labels if labels is not None else range(count)))
        if len(self.labels) != count or any(len(v) != count for v in self.series.values()):
            raise ValueError("序列与标签长度不一致")
        if any(not isfinite(v) or v < 0 for row in self.series.values() for v in row):
            raise ValueError("仅支持非负有限数值")

    def _label(self, title, color):
        return Text(title, size=self.chart.label_size, color=color,
                    font_family=self.family, overflow="ellipsis")

    def _points(self, values, width, bottom, peak):
        count = len(values)
        bars = self.kind == "bar"
        step = width / max(1, count if bars else count-1)
        x = step/2 if bars or count == 1 else 0
        return [(6 + x + i*step, bottom - _ratio(v, peak)*(bottom-8))
                for i, v in enumerate(values)]

    def _plot(self, image, width, bottom, peak):
        for i, values in enumerate(self.series.values()):
            color = self.colors[i % len(self.colors)]
            points = self._points(values, width, bottom, peak)
            if self.kind == "bar":
                bar_width = width * 0.76 / len(points) / len(self.series)
                for x, y in points:
                    mark = pixie.Path()
                    mark.rect(x + (i-len(self.series)/2)*bar_width, y, bar_width, bottom-y)
                    image.fill_path(mark, paint(color))
            else:
                highest = max(values)
                if len(points) > 1:
                    curve = _curve(points, self.chart.smooth)
                    if self.chart.area and highest:
                        _area(image, points, color, bottom, curve)
                    image.stroke_path(curve, paint(color),
                                      stroke_width=self.chart.stroke_width)
                if not highest and len(points) > 1:
                    continue
                mark = pixie.Path()
                mark.circle(*points[values.index(highest)], self.chart.stroke_width+1)
                image.fill_path(mark, paint(color))

    def content(self, horizontal, vertical):
        width = horizontal.limit if horizontal.limit is not None else 480
        height = vertical.size if vertical.size is not None else 180
        return Box(width, height, lambda image, x, y: self._draw(image, x, y, width, height))

    def _draw(self, image, x, y, width, height):
        plot_width = width - 32
        top = self.chart.label_size + 16 if self.chart.legend else 0
        bottom = height - top - self.chart.label_size - 12
        if plot_width < 10 or bottom < 12:
            raise ValueError("图表空间不足")
        peak = max((max(v, default=0) for v in self.series.values()), default=0)
        if self.chart.legend:
            self._legend(image, x, y, width)
        if not peak:
            if self.chart.empty_text:
                empty = self._label(self.chart.empty_text, self.chart.axis_color).measure(width)
                empty.draw(image, x+(width-empty.width)//2, y+height//2)
            return
        self._layer(image, (x+10, y+top), plot_width, bottom, peak)
        self._ticks(image, x, y+height-self.chart.label_size-2, plot_width)

    def _layer(self, image, origin, plot_width, bottom, peak):
        layer = pixie.Image(plot_width+12, bottom+8)
        grid = pixie.Path()
        for pos in (8, (bottom+8)/2, bottom):
            grid.rect(6, pos, plot_width, 1)
        brush = paint(self.chart.axis_color)
        brush.opacity = 0.28
        layer.fill_path(grid, brush)
        self._plot(layer, plot_width, bottom, peak)
        image.draw(layer, pixie.translate(*origin))

    def _legend(self, image, x, y, width):
        for i, title in enumerate(self.series):
            label = self._label(title, self.colors[i % len(self.colors)])
            label.measure(width//len(self.series)-4).draw(image, x+i*width//len(self.series), y)

    def _ticks(self, image, x, y, width):
        count = len(self.labels)
        interval = self.chart.tick_step or max(1, ceil(count*64/width))
        points = self._points([0]*count, width, 0, 1)
        indices = list(range(0, count, interval))
        if (count-1-indices[-1])*width/count >= self.chart.label_size*2:
            indices.append(count-1)
        right = 0
        for index in indices:
            label = self._label(self.labels[index], self.chart.axis_color)
            box = label.measure(min(width, int(width*interval/count)))
            left = round(10+points[index][0]-box.width/2)
            left = max(0, min(width+32-box.width, left))
            if left >= right:
                box.draw(image, x+left, y)
                right = left + box.width


class Bars(View):
    """叠加柱图，数据为每列的数值和覆盖比例"""

    xml_attributes: ClassVar = {"colors": words, "gap": int}

    def __init__(self, values, *, colors, gap=0, minimum=0, **style):
        super().__init__(**style)
        self.values = tuple(values) if iter(values) is values else values
        self.colors = colors
        self.gap = gap
        self.minimum = int(minimum)

    def content(self, horizontal, vertical):
        width, height = horizontal.limit or 0, vertical.size or 0
        values = tuple((value, fraction) for value, fraction in self.values)
        peak = max((value for value, _ in values), default=0)
        step = width / max(1, len(values))

        def draw(image, x, y):
            if not peak:
                return
            painter = Painter(image)
            for index, (value, fraction) in enumerate(values):
                if not value:
                    continue
                size = min(height, max(self.minimum, round(height * value / peak)))
                left = x + index * step + self.gap / 2
                painter.rectangle((left, y + height - size, step - self.gap, size), self.colors[0])
                if fraction > 0:
                    part = min(size, max(1, round(size * fraction)))
                    painter.rectangle((left, y + height - part, step - self.gap, part),
                                      self.colors[1])

        return Box(width, height, draw)
