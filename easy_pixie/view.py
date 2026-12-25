"""静态图片的盒模型与基础组件"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from math import ceil
from typing import Callable, NamedTuple

import pixie

from .brush import mask_corners, paint, parse_color
from .color import apply_tint
from .lines import Line, fit as fit_line, wrap, wrap_items
from .shape import Loc, draw_rect
from .text import StyledString

__all__ = ["View", "Text", "Image", "Spacer", "Divider", "Box", "Label", "Art", "square_image"]


class Edges(NamedTuple):
    """上、右、下、左"""
    top: int
    right: int
    bottom: int
    left: int

    @classmethod
    def parse(cls, value):
        """接受统一值、上下和左右、四边分别指定"""
        if isinstance(value, int):
            return cls(value, value, value, value)
        if len(value) == 2:
            return cls(*value, *value)
        return cls(*value)


class Style(NamedTuple):
    """宽高包含内边距，不含外边距"""
    width: int | str | None = None
    height: int | str | None = None
    padding: int | tuple = 0
    margin: int | tuple = 0
    align: str = "left"
    vertical_align: str = "top"
    weight: float = 0
    background: str | None = None
    radius: int = 0
    min_height: int = 0


class Axis(NamedTuple):
    """单轴的可用空间与目标尺寸"""
    limit: int | None
    size: int | None
    offset: int
    extra: int
    outer: int
    factor: float

    def origin(self, length):
        """按内容尺寸计算起点"""
        return self.offset + (0 if self.size is None else (self.size - length) * self.factor)


def _axis(request, available, padding, margin, factor):
    outer = sum(margin) if available is None else min(sum(margin), available)
    space = None if available is None else available - outer
    size = space if request == "match_parent" else request
    if size == "wrap_content":
        size = None
    limit = space if size is None else size
    extra = sum(padding) if limit is None else min(sum(padding), limit)
    inner = None if limit is None else limit - extra
    return Axis(inner, None if size is None else inner, padding[0] + margin[0],
                extra, outer, factor)


def font_baseline(font):
    """首行基线相对于 Pixie 行顶的距离"""
    face = font.typeface
    return round((face.ascent() + face.line_gap()/2) * font.scale())


@dataclass
class Box:
    """排版后的尺寸与绘制函数，可在不同位置重复绘制"""
    width: int
    height: int
    paint: Callable
    baseline: int | None = None
    extra_descent: int = 0

    @classmethod
    def label(cls, width, height, draw, font, offsets=(0, 0)):
        """定高标签在基线行中额外保留末行下降部"""
        first, last = offsets
        bottom = round(last + font.default_line_height())
        return cls(width, height, draw, round(first) + font_baseline(font),
                   max(0, bottom - height))

    def baseline_shift(self, guide):
        """无基线的子项保持顶对齐"""
        return 0 if guide is None or self.baseline is None else guide - self.baseline

    def draw(self, image, x=0, y=0):
        """返回下一个纵坐标"""
        self.paint(image, x, y)
        return y + self.height


class View(ABC):
    """组件测量时返回含外边距的盒子，子类实现内容测量和绘制"""

    def __init__(self, **style):
        self.style = Style(**style)
        self.margin = Edges.parse(self.style.margin)
        self.padding = Edges.parse(self.style.padding)

    def measure(self, width=None, height=None, *, fill_x=False, fill_y=False):
        """父布局提供可用空间，分配权重时可强制填满该轴"""
        style, pad, margin = self.style, self.padding, self.margin
        horizontal = _axis("match_parent" if fill_x else style.width, width,
                           (pad.left, pad.right),
                           (margin.left, margin.right),
                           ("left", "center", "right").index(style.align)/2)
        vertical = _axis("match_parent" if fill_y else style.height, height,
                         (pad.top, pad.bottom),
                         (margin.top, margin.bottom),
                         ("top", "center", "bottom").index(style.vertical_align)/2)
        if horizontal.limit == 0 or vertical.limit == 0:
            content = Box(0, 0, lambda *_: None)
        else:
            content = self.content(horizontal, vertical)
        w = (content.width if horizontal.size is None else horizontal.size) + horizontal.extra
        if vertical.size is None and style.min_height:
            vertical = vertical._replace(size=max(style.min_height-vertical.extra, content.height))
        h = (content.height if vertical.size is None else vertical.size) + vertical.extra

        def draw(image, x, y):
            if style.background and w and h:
                rect = Loc(x + margin.left, y + margin.top, w, h)
                draw_rect(image, paint(style.background), rect, style.radius)
            content.draw(image, round(x + horizontal.origin(content.width)),
                         round(y + vertical.origin(content.height)))

        baseline = content.baseline
        if baseline is not None:
            baseline += round(vertical.origin(content.height))
        return Box(w + horizontal.outer, h + vertical.outer, draw, baseline,
                   0 if vertical.size is not None else content.extra_descent)

    @abstractmethod
    def content(self, horizontal, vertical):
        """子类返回不含边距的内容盒子"""
        raise NotImplementedError

    @property
    def outer_width(self):
        """含外边距的宽度"""
        return self.measure().width

    @property
    def outer_height(self):
        """含外边距的高度"""
        return self.measure().height

    @property
    def width(self):
        """不含外边距的宽度"""
        return self.outer_width - self.margin.left - self.margin.right

    @property
    def height(self):
        """不含外边距的高度"""
        return self.outer_height - self.margin.top - self.margin.bottom

    def draw(self, image, x=0, y=0):
        """在已有图像上绘制"""
        return self.measure(image.width - x, image.height - y).draw(image, x, y)

    def render(self, width=None, height=None):
        """生成透明画布，显式传入的尺寸优先于根节点尺寸"""
        box = self.measure(width, height, fill_x=width is not None, fill_y=height is not None)
        image = pixie.Image(max(1, box.width), max(1, box.height))
        box.draw(image)
        return image


class Spacer(View):
    """占位，可用 weight 分配剩余空间"""

    def content(self, horizontal, vertical):
        return Box(0, 0, lambda *_: None)


class Divider(Spacer):
    """水平或竖直分隔线"""

    def __init__(self, color="#cccccc", thickness=1, vertical=False, **style):
        style.setdefault("width", thickness if vertical else "match_parent")
        style.setdefault("height", "match_parent" if vertical else thickness)
        super().__init__(background=color, **style)


def square_image(image, size, radius=0, *, crop=True):
    """以中心裁切或拉伸为方图，再处理圆角"""
    if crop:
        edge = min(image.width, image.height)
        image = image.sub_image((image.width - edge) // 2, (image.height - edge) // 2, edge, edge)
    tile = image.resize(size, size)
    if radius:
        mask_corners(tile, radius)
    return tile


class Image(View):
    """等比缩放图片，支持 contain、cover、fill"""

    def __init__(self, source: pixie.Image, fit="contain", clip_radius=0, tint=None, **style):
        self.clip_radius = clip_radius
        super().__init__(**style)
        self.tint = parse_color(tint)
        self.source = source
        if fit not in ("contain", "cover", "fill"):
            raise ValueError("fit 仅支持 contain、cover、fill")
        self.fit = fit

    def content(self, horizontal, vertical):
        source = self.source
        w = horizontal.size or round(source.width * (vertical.size or source.height)/source.height)
        h = vertical.size or round(source.height * w/source.width)
        w = max(1, min(w, horizontal.limit or w))
        h = max(1, min(h, vertical.limit or h))
        if self.fit == "cover" and w == h:
            source = square_image(source, w)
        elif self.fit != "fill":
            scale = (max if self.fit == "cover" else min)(w/source.width, h/source.height)
            sw, sh = max(1, round(source.width*scale)), max(1, round(source.height*scale))
            source = source.resize(sw, sh)
            if self.fit == "cover":
                source = source.sub_image((sw-w)//2, (sh-h)//2, w, h)
        else:
            source = source.resize(w, h)
        if self.tint is not None:
            source = apply_tint(source, self.tint)
        if self.clip_radius:
            mask_corners(source, self.clip_radius)
        return Box(source.width, source.height,
                   lambda img, x, y: img.draw(source, pixie.translate(x, y)))


class Art(View):
    """回调接收图像及内容区域的左上角坐标、宽度和高度"""

    def __init__(self, callback, **style):
        super().__init__(**style)
        self.callback = callback

    def content(self, horizontal, vertical):
        width, height = horizontal.limit or 0, vertical.size or 0
        return Box(width, height, lambda img, x, y: self.callback(img, x, y, width, height))


class Label(View):
    """按字号占位，支持省略、缩小、字形顶对齐和固定行距换行"""

    normalize_lines = False

    def __init__(self, value, *, size=24, **style):
        self.mode = style.pop("fit", "text")
        self.step = style.pop("line_height", size)
        self.size = size
        if self.mode == "items":
            self.value = (tuple(value), style.pop("separator", " "))
        else:
            self.value = format(value, style.pop("format", ""))
        self.color = parse_color(style.pop("color", "#000000"))
        self.weight = style.pop("font_weight", "M")
        family = style.pop("font_family", None)
        path = style.pop("custom_font_path", None)
        self.brush = family.brush if family else lambda w, s: StyledString(
            "", w, s, custom_font_path=path).font
        super().__init__(**style)

    def _wrapped(self, font, limit, factor, *, width=None, offset=(0, 0)):
        dx, dy = offset
        limit = limit if limit is not None else float("inf")
        if self.mode == "items":
            items, separator = self.value
            rows = [Line(text, font) for text in wrap_items(font, items, limit, separator)]
            if not rows:
                return Box(0, 0, lambda *_: None)
        else:
            rows = list(wrap(font, self.value, limit))
        if self.normalize_lines:
            for row in rows:
                row.text = " ".join(row.text.split())
        if width is None:
            width = round(max(row.width for row in rows))

        def draw(image, x, y):
            for i, row in enumerate(rows):
                left = x + dx + (width-row.width)*factor
                row.draw(image, left, y+dy+i*self.step, self.color)

        return Box.label(width, self.step*len(rows), draw, font, (dy, dy+self.step*(len(rows)-1)))

    def _fit(self, font, limit, shrink):
        return fit_line(font, " ".join(self.value.split()), limit, number=shrink)

    def content(self, horizontal, vertical):
        font = self.brush(self.weight, self.size)
        limit = horizontal.limit
        if self.mode in ("wrap", "items"):
            return self._wrapped(font, limit, horizontal.factor)
        line = self._fit(font, limit, self.mode in ("number", "title"))
        if self.mode == "number" and limit is not None:
            left = (limit-line.width)*horizontal.factor
            top = (self.size-font.size)/2
            return Box.label(limit, self.size,
                             lambda img, x, y: line.draw(img, x+left, y+top, self.color),
                             font, (top, top))
        top, end = line.ink_bounds() if self.mode == "title" else (0, self.size)
        return Box.label(round(line.width), round(end)-round(top),
                         lambda img, x, y: line.draw(img, x, y-round(top), self.color),
                         font, (-round(top), -round(top)))


class Text(View):
    """按可见字形对齐的文本，支持自动换行或单行省略"""

    def __init__(self, text: StyledString, overflow="wrap", **style):
        super().__init__(**style)
        self.text = text
        if overflow not in ("wrap", "ellipsis"):
            raise ValueError("overflow 仅支持 wrap、ellipsis")
        self.overflow = overflow
        if (isinstance(self.style.width, int) and
                self.style.width <= self.padding.left + self.padding.right):
            raise ValueError("内边距后须留出文字宽度")

    def content(self, horizontal, vertical):
        text = self.text
        limit = text.max_width if horizontal.limit is None else min(
            text.max_width, horizontal.limit)
        if limit <= 0:
            return Box(0, 0, lambda *_: None)
        if self.overflow == "ellipsis":
            lines = [fit_line(text.font, " ".join(text.content.splitlines()), limit).text]
        else:
            lines = (row.text for row in wrap(text.font, text.content, limit))
        step = int(text.font.layout_bounds("A").y * text.line_multiplier)
        rows = []
        for i, line in enumerate(lines):
            layout = text.font.typeset(line)
            rows.append((layout, layout.compute_bounds(), i * step))
        start = min(y + box.y for _, box, y in rows)
        end = max(y + (box.y + box.h if box.h else step) for _, box, y in rows)
        width = ceil(max(box.w for _, box, _ in rows))

        def draw(image, x, y):
            for layout, box, dy in rows:
                dx = (width - box.w) * horizontal.factor - box.x
                image.arrangement_fill_text(layout, pixie.translate(round(x+dx), round(y+dy-start)))

        return Box(width, ceil(end-start) + text.padding_bottom, draw,
                   font_baseline(text.font) - round(start))
