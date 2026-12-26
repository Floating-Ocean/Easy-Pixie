"""静态图片的盒模型与基础组件"""

from abc import ABC, abstractmethod
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, ClassVar, NamedTuple

import pixie

from .brush import FontFamily, mask_corners, paint, parse_color
from .color import GradientColor, apply_tint
from .lines import TextBlock, draw_block
from .shape import GradientDirection, Loc, draw_gradient_rect, draw_mask_rect, draw_rect
from .text import StyledString
from .xml_values import boolean, dimension, edges

__all__ = ["View", "Text", "Image", "Spacer", "Divider", "Axis", "Box", "Art", "square_image",
           "measure_text_groups"]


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
    background: str | pixie.Color | None = None
    gradient: GradientColor | None = None
    x: float = 0
    y: float = 0
    x_fraction: float | None = None
    y_fraction: float | None = None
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

    def shift(self, length, fraction):
        """将内容的对齐点移到指定比例坐标"""
        return 0 if fraction is None else length * (float(fraction) - self.factor)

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
    def group(cls, width, height, positions, baseline=None):
        """按 (子盒子, 左边距, 上边距) 组合测量结果，坐标相对内容区原点。"""
        items = tuple(positions)

        def draw(image, x, y):
            for box, left, top in items:
                box.draw(image, x + left, y + top)

        return cls(width, height, draw, baseline)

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

    xml_attributes: ClassVar = {
        "width": dimension, "height": dimension, "min_height": int,
        "margin": edges, "padding": edges, "weight": float, "radius": int,
        "x": float, "y": float, "x_fraction": float, "y_fraction": float,
    }

    def __init__(self, **style):
        self.style = Style(**style)
        self.margin = Edges.parse(self.style.margin)
        self.padding = Edges.parse(self.style.padding)

    def _horizontal_axis(self, width, fill_x):
        return _axis("match_parent" if fill_x else self.style.width, width,
                     (self.padding.left, self.padding.right),
                     (self.margin.left, self.margin.right),
                     ("left", "center", "right").index(self.style.align)/2)

    def _vertical_axis(self, height, fill_y):
        return _axis("match_parent" if fill_y else self.style.height, height,
                     (self.padding.top, self.padding.bottom),
                     (self.margin.top, self.margin.bottom),
                     ("top", "center", "bottom").index(self.style.vertical_align)/2)

    def measure(self, width=None, height=None, *, fill_x=False, fill_y=False, **options):
        """测量含外边距的盒子。额外参数只传给此轮的 content，不写入组件。"""
        guide = options.pop("_baseline", None)
        horizontal = self._horizontal_axis(width, fill_x)
        vertical = self._vertical_axis(height, fill_y)
        if horizontal.limit == 0 or vertical.limit == 0:
            content = Box(0, 0, lambda *_: None)
        else:
            content = self.content(horizontal, vertical, **options)
        return self._place(content, horizontal, vertical, guide)

    def _place(self, content, horizontal, vertical, guide):
        """统一安放内容和背景，并将基线换算到外盒坐标。"""
        style = self.style
        width = horizontal.extra + (content.width if horizontal.size is None else horizontal.size)
        descent = content.extra_descent if vertical.size is None else 0
        if vertical.size is None and style.min_height:
            vertical = vertical._replace(size=max(style.min_height-vertical.extra, content.height))
            # 最小高度增加的空间中，只有位于内容下方的部分能容纳下降部
            below = (vertical.size - content.height
                     - (round(vertical.origin(content.height)) - vertical.offset))
            descent = max(0, descent - below)
        height = (content.height if vertical.size is None else vertical.size) + vertical.extra

        top = vertical.origin(content.height)
        if guide is not None and content.baseline is not None:
            top = guide - content.baseline
        dx = style.x + horizontal.shift(width-horizontal.extra, style.x_fraction)
        dy = style.y + vertical.shift(height-vertical.extra, style.y_fraction)

        def draw(image, x, y):
            if (style.background or style.gradient) and width and height:
                rect = Loc(round(x+dx) + self.margin.left, round(y+dy) + self.margin.top,
                           width, height)
                radius = min(style.radius, width//2, height//2)
                if style.gradient:
                    draw_gradient_rect(image, rect, style.gradient,
                                       GradientDirection.DIAGONAL_LEFT_TO_RIGHT, radius)
                if style.background:
                    color = parse_color(style.background)
                    if radius and color.a < 1:
                        draw_mask_rect(image, rect, color, radius)
                    else:
                        draw_rect(image, paint(color), rect, radius)
            content.draw(image, round(x + horizontal.origin(content.width) + dx),
                         round(y + top + dy))

        baseline = content.baseline
        if baseline is not None:
            baseline += round(top)
        return Box(width + horizontal.outer, height + vertical.outer, draw, baseline, descent)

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

    xml_attributes: ClassVar = {"thickness": int, "vertical": boolean}

    def __init__(self, color="#cccccc", thickness=1, vertical=False, **style):
        style.setdefault("width", thickness if vertical else "match_parent")
        style.setdefault("height", "match_parent" if vertical else thickness)
        style.setdefault("background", color)
        super().__init__(**style)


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

    xml_attributes: ClassVar = {"clip_radius": int}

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


_text_sizes = ContextVar("text_sizes", default=None)


def measure_text_groups(measure):
    """测量一组子树。仅当其中有 size_group 时，按各组的最小字号再测量一次。"""
    sizes = {}
    token = _text_sizes.set(sizes)
    try:
        result = measure()
        return measure() if sizes else result
    finally:
        _text_sizes.reset(token)


class Text(View):
    """纯文本、条目或 StyledString 共用断行、字形测量和绘制"""

    uses_font_family = True
    xml_attributes: ClassVar = {
        "size": int, "auto_size": boolean, "line_multiplier": float, "padding_bottom": int,
    }

    def __init__(self, text="", *, size=24, font_weight="M", **style):
        family = style.pop("font_family", None) or FontFamily()
        path = style.pop("custom_font_path", None)
        if isinstance(text, StyledString):
            font = text.font
            size, path = font.size, font.typeface.file_path
            style.setdefault("color", font.paint.color)
            style.setdefault("line_multiplier", text.line_multiplier)
            style.setdefault("max_width", text.max_width)
            style.setdefault("padding_bottom", text.padding_bottom)
            text = text.content
        self.size = size
        self.weight = font_weight
        self.maximum = style.pop("max_width", None)
        self.size_group = style.pop("size_group", None)
        auto_size = style.pop("auto_size", False)
        self.minimum = int(style.pop("min_size", 1 if auto_size else 0))
        overflow = style.pop("overflow", "wrap")
        if overflow not in ("wrap", "ellipsis", "middle"):
            raise ValueError("overflow 应为 wrap、ellipsis 或 middle")
        budget = int(style.pop("max_lines", 0)) or None
        if overflow != "wrap" and budget is None:
            budget = 1
        spacing = style.pop("line_height", "ink")
        if spacing not in ("em", "font", "ink"):
            spacing = int(spacing)
        pattern = style.pop("format", "")
        self.value = text if isinstance(text, (list, tuple)) else format(text, pattern)
        self.options = {
            "custom_font_path": path or family.path(font_weight),
            "font_color": parse_color(style.pop("color", "#000")),
            "line_multiplier": style.pop("line_multiplier", 1),
            "line_height": spacing,
            "padding_bottom": style.pop("padding_bottom", 0),
            "ink_align": style.pop("ink_align", None),
            "separator": style.pop("separator", " "),
            "max_lines": budget,
            "ellipsis": overflow == "ellipsis",
            "middle_ellipsis": overflow == "middle",
        }
        super().__init__(**style)

    def _limit(self, width):
        if self.maximum is None:
            return width
        if isinstance(self.maximum, str) and self.maximum.endswith("%"):
            if width is None:
                return None
            return min(width, int(width * float(self.maximum[:-1]) / 100))
        return int(self.maximum) if width is None else min(width, int(self.maximum))

    def content(self, horizontal, vertical):
        width = self._limit(horizontal.limit)
        if width is not None and width <= 0:
            return Box(0, 0, lambda *_: None)
        sizes = _text_sizes.get() if self.size_group else None
        size = self.size
        if sizes is not None:
            size = max(self.minimum, min(size, sizes.get(self.size_group, size)))
        block = TextBlock(self.value, self.weight, size, factor=horizontal.factor,
                          max_width=width if width is not None else float("inf"),
                          min_size=self.minimum, **self.options)
        if not block.lines:
            return Box(0, 0, lambda *_: None)
        if sizes is not None:
            sizes[self.size_group] = min(sizes.get(self.size_group, size), int(block.font.size))
        return Box.label(block.width, block.height,
                         lambda img, x, y: draw_block(img, block, x, y), block.font,
                         (block.positions[0][1], block.positions[-1][1]))
