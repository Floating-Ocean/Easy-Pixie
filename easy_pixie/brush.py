"""字体选择和画布上的基础绘图"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pixie

from . import lines
from .text import _new_font
from .color import hex_to_color


def parse_color(color):
    """支持带透明度的十六进制颜色及 Pixie 原生颜色"""
    if not isinstance(color, str):
        return color
    return hex_to_color(color) if color.startswith("#") else pixie.parse_color(color)


def paint(color):
    """创建纯色画笔"""
    brush = pixie.Paint(pixie.SOLID_PAINT)
    brush.color = parse_color(color)
    return brush


@dataclass(frozen=True)
class FontFamily:
    """按字重选择文件，缺省使用库内字体"""

    files: Mapping[str, str] = field(default_factory=dict, hash=False)

    def path(self, weight):
        """未配置的字重使用内置字体"""
        return self.files.get(weight)

    def brush(self, weight, size):
        """创建独立画笔，允许局部调整字号"""
        return _new_font(weight, size, self.path(weight))

    def layout(self, text, weight, size):
        """测量单行文本"""
        return lines.Line(text, self.brush(weight, size))

    def fit(self, text, weight, size, width, **options):
        """返回适配宽度后的行和字号"""
        line = lines.fit(self.brush(weight, size), text, width, **options)
        return line, int(line.font.size)

    def styled(self, text, weight, size, **style):
        """构建定高文字块"""
        return lines.TextBlock(text, weight, size, custom_font_path=self.path(weight), **style)

    def wrap_lines(self, values, width, size, weight="M"):
        """分别折行并保留输入顺序"""
        font = self.brush(weight, size)
        return [row for value in values if value
                for row, _ in lines.split_lines(font, value, width)]

    def wrap_items(self, items, width, size, weight="M", *, separator=" "):
        """优先保持条目完整"""
        return lines.wrap_items(self.brush(weight, size), items, width, separator)


@dataclass
class Painter:
    """在已有图像上绘制，可指定局部坐标原点"""
    image: pixie.Image
    x: float = 0
    y: float = 0

    def path(self, path, color, stroke=0):
        """按局部原点填充或描边"""
        offset = pixie.translate(self.x, self.y)
        if stroke:
            self.image.stroke_path(path, paint(color), offset, stroke_width=stroke)
        else:
            self.image.fill_path(path, paint(color), offset)

    def rectangle(self, bounds, color, radius=0):
        """按左上角和宽高绘制矩形"""
        x, y, width, height = bounds
        if width <= 0 or height <= 0:
            return
        path = pixie.Path()
        if radius:
            corner = min(width / 2, height / 2, radius)
            path.rounded_rect(x + self.x, y + self.y, width, height, corner, corner, corner, corner)
            self.image.fill_path(path, paint(color))
        else:
            path.rect(x, y, width, height)
            self.path(path, color)

    def circle(self, x, y, radius, color):
        """绘制实心圆"""
        path = pixie.Path()
        path.circle(x + self.x, y + self.y, radius)
        self.image.fill_path(path, paint(color))

    def segment(self, start, end, color, width=1):
        """绘制线段"""
        path = pixie.Path()
        path.move_to(start[0] + self.x, start[1] + self.y)
        path.line_to(end[0] + self.x, end[1] + self.y)
        self.image.stroke_path(path, paint(color), stroke_width=width)

    def polygon(self, points, color):
        """绘制封闭多边形"""
        path = pixie.Path()
        path.move_to(*points[0])
        for point in points[1:]:
            path.line_to(*point)
        path.close_path()
        self.path(path, color)


def mask_corners(image, radius, inset=0):
    """在透明外边距内裁出圆角"""
    width, height = image.width - inset * 2, image.height - inset * 2
    corner = min(width / 2, height / 2, radius)
    outline = pixie.Path()
    outline.rounded_rect(inset, inset, width, height, corner, corner, corner, corner)
    mask = pixie.Mask(image.width, image.height)
    mask.fill_path(outline)
    image.mask_draw(mask)


@dataclass(frozen=True)
class Frame:
    """为整个布局添加透明边距或扩展背景，并裁切最终画布"""
    radius: int = 0
    padding: int = 0
    inset: int = 0
    top: int = 0
    side: int = 0
    color: str | None = None

    def apply(self, content):
        """inset 用于已经预留透明边距的布局"""
        pad, side, top = self.padding, self.side, self.top
        if not (pad or side or top):
            if self.radius:
                mask_corners(content, self.radius, self.inset)
            return content
        width = content.width + 2 * side
        height = content.height + top
        output = pixie.Image(width + 2 * pad, height + 2 * pad)
        if self.color:
            strips = pixie.Path()
            strips.rect(pad, pad, width, top)
            if side:
                strips.rect(pad, pad + top, side, content.height)
                strips.rect(pad + width - side, pad + top, side, content.height)
            output.fill_path(strips, paint(self.color))
        output.draw(content, pixie.translate(pad + side, pad + top))
        if self.radius:
            mask_corners(output, self.radius, pad)
        return output
