"""在布局内按声明顺序组合矢量图元"""

from dataclasses import dataclass
from math import cos, radians, sin
from typing import ClassVar

import pixie

from .brush import Painter
from .view import Box, View
from .xml_values import boolean


def _coordinate(value):
    return value if value.endswith("%") else float(value)


def _floats(value):
    return tuple(map(float, value.split()))


def _length(value, span):
    return float(value[:-1]) * span / 100 if isinstance(value, str) else value


@dataclass
class Rect:  # pylint: disable=too-many-instance-attributes
    """缺省宽高取画布尺寸，可按比例填充"""
    xml_attributes: ClassVar = {
        "x": _coordinate, "y": _coordinate, "center_x": _coordinate,
        "width": _coordinate, "height": _coordinate, "radius": float,
        "fraction": float, "base": float, "vertical": boolean,
    }

    color: str
    x: float | str = 0
    y: float | str = 0
    width: float | str | None = None
    height: float | str | None = None
    radius: float = 0
    fraction: float = 1
    center_x: float | str | None = None
    vertical: bool = False
    base: float = 0

    def draw(self, painter, width, height):
        """绘制矩形"""
        w = width if self.width is None else _length(self.width, width)
        h = height if self.height is None else _length(self.height, height)
        y = _length(self.y, height)
        span = h if self.vertical else w
        base = min(span, self.base)
        length = base + (span-base)*self.fraction
        if self.vertical:
            y += h-length
            h = length
        else:
            w = length
        radius = min(self.radius, w / 2, h / 2) if w > 0 and h > 0 else 0
        x = (_length(self.x, width) if self.center_x is None
             else _length(self.center_x, width) - w / 2)
        painter.rectangle((x, y, w, h), self.color, radius)


@dataclass
class Circle:
    """以圆心和半径定义的圆"""
    xml_attributes: ClassVar = {"x": float, "y": float, "radius": float}

    x: float
    y: float
    radius: float
    color: str

    def draw(self, painter, _width, _height):
        """绘制圆形"""
        painter.circle(self.x, self.y, self.radius, self.color)


@dataclass
class Path:
    """使用 SVG 路径数据，传入线宽时改为描边"""
    xml_attributes: ClassVar = {"stroke_width": float}

    d: str
    color: str
    stroke_width: float = 0

    def draw(self, painter, _width, _height):
        """绘制路径"""
        painter.path(pixie.parse_path(self.d), self.color, self.stroke_width)


@dataclass
class Rays:
    """在圆周上等角间隔绘制线段，角度单位为度"""
    xml_attributes: ClassVar = {
        "center": _floats, "radii": _floats, "start": float, "step": float,
        "count": int, "stroke_width": float,
    }

    center: tuple
    radii: tuple
    color: str
    start: float
    step: float
    count: int
    stroke_width: float = 1

    def draw(self, painter, _width, _height):
        """绘制径向线段"""
        x, y = self.center
        for i in range(self.count):
            angle = radians(self.start + i * self.step)
            a, b = [(x + r*cos(angle), y + r*sin(angle)) for r in self.radii]
            painter.segment(a, b, self.color, self.stroke_width)


class Shape(View):
    """组合图元，可通过 viewBox 指定设计尺寸再缩放到布局尺寸"""

    accepts_children = True
    xml_child_type = (Rect, Circle, Path, Rays)
    xml_attributes: ClassVar = {"view_box": lambda value: tuple(map(int, value.split()))}

    def __init__(self, *primitives, view_box=None, **style):
        super().__init__(**style)
        self.primitives = primitives
        self.view_box = view_box

    def content(self, horizontal, vertical):
        natural = self.view_box or (0, 0)
        width = natural[0] if horizontal.limit is None else horizontal.limit
        height = natural[1] if vertical.size is None else vertical.size

        def draw(image, x, y):
            if not width or not height:
                return
            if self.view_box:
                layer = pixie.Image(*self.view_box)
                self._paint(Painter(layer), *self.view_box)
                image.draw(layer.resize(width, height), pixie.translate(x, y))
            else:
                self._paint(Painter(image, x, y), width, height)

        return Box(width, height, draw)

    def _paint(self, painter, width, height):
        for primitive in self.primitives:
            primitive.draw(painter, width, height)
