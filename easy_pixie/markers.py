"""按画布比例定位的折线和多边形"""

from functools import lru_cache
from typing import ClassVar

import pixie

from .brush import Painter
from .layout import Stack
from .view import Box, View


@lru_cache(maxsize=64)
def _vertices(points):
    values = tuple(map(float, points.split()))
    return tuple(zip(values[::2], values[1::2], strict=True))


class Marker(View):
    """图内锚点支持比例和像素偏移，可在锚点放置多边形或向锚点绘制线段"""

    xml_attributes: ClassVar = {"stroke_width": float, "start": float, "fraction": float}

    def __init__(self, points="", *, color, **style):
        self.vertices = _vertices(points)
        self.color = color
        self.offset = style.pop("x", 0), style.pop("y", 0)
        self.anchor = float(style.pop("x_fraction", 0)), float(style.pop("y_fraction", 0))
        self.stroke = style.pop("stroke_width", 0)
        self.radius = float(style.pop("dot", 0))
        self.segment = style.pop("start", None), style.pop("fraction", 1)
        super().__init__(**style)

    def content(self, horizontal, vertical):
        width, height = horizontal.limit or 0, vertical.limit or 0

        def draw(image, x, y):
            left = x + self.offset[0] + width * self.anchor[0]
            top = y + self.offset[1] + height * self.anchor[1]
            painter = Painter(image)
            start, fraction = self.segment
            if self.radius:
                painter.circle(left, top, self.radius, self.color)
            elif start is not None:
                origin = y + start
                end = origin + fraction * (top - origin)
                painter.segment((left, origin), (left, end), self.color, self.stroke)
            elif self.stroke and not self.vertices:
                painter.segment((left, top), (left + width, top), self.color, self.stroke)
            elif self.stroke:
                for a, b in zip(self.vertices[::2], self.vertices[1::2], strict=True):
                    painter.segment((left + a[0], top + a[1]), (left + b[0], top + b[1]),
                                    self.color, self.stroke)
            else:
                painter.polygon([(left + dx, top + dy) for dx, dy in self.vertices], self.color)

        return Box(width, height, draw)


class Layer(Stack):
    """在独立图层内绘制，限定子项绘制范围"""

    def content(self, horizontal, vertical):
        items = super().content(horizontal, vertical)
        width = horizontal.size or items.width
        height = vertical.size or items.height
        if not width or not height:
            return Box(width, height, lambda *_: None)

        def draw(image, x, y):
            layer = pixie.Image(width, height)
            items.draw(layer, round((width - items.width) * horizontal.factor),
                       round((height - items.height) * vertical.factor))
            image.draw(layer, pixie.translate(x, y))

        return Box(width, height, draw)


COMPONENTS = {"Marker": Marker, "Layer": Layer}
