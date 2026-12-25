"""按字体实际宽度截断、缩放和断行"""

import re
from dataclasses import dataclass

import pixie

from .text import StyledString


@dataclass
class Line:
    """一行已确定字号的文字"""
    text: str
    font: pixie.Font

    @property
    def width(self):
        """排版推进宽度"""
        return self.font.layout_bounds(self.text).x

    def ink_bounds(self):
        """返回可见字形上下边界"""
        if not self.text.strip():
            return 0, 0
        bounds = self.font.typeset(self.text).compute_bounds()
        return bounds.y, bounds.y + bounds.h

    def align_ink(self, guide, *, center=False):
        """以可见顶边或中心对齐参考线"""
        top, bottom = self.ink_bounds()
        origin = round(guide - (top + bottom) / 2) if center else guide - round(top)
        return origin, origin + round(bottom)

    def draw(self, image, x, y, color):
        """在指定位置绘制"""
        if self.text:
            self.font.paint.color = color
            image.fill_text(self.font, self.text, pixie.translate(round(x), round(y)))


def _prefix(font, limit, count, sample):
    """指数扩展搜索区间，避免测量过长的后缀"""
    low, high = 0, min(count, 32)
    while font.layout_bounds(sample(high)).x <= limit:
        if high == count:
            return count
        low, high = high, min(count, high * 2)
    while low < high:
        mid = (low + high + 1) // 2
        if font.layout_bounds(sample(mid)).x > limit:
            high = mid - 1
        else:
            low = mid
    return low


def fit(font, text, width, *, number=False, middle_ellipsis=False, **options):
    """单行限宽，数字缩小字号，文本可选择省略中间或尾部"""
    line = Line(text, font)
    if width is None or line.width <= width:
        return line
    if number:
        min_size = options.get("min_size", 1)
        while font.size > min_size:
            font.size -= 1
            if line.width <= width:
                return line
        return Line("", font)
    if font.layout_bounds("…").x > width:
        return Line("", font)

    def sample(n):
        left = n // 2 if middle_ellipsis else n
        return text[:left] + "…" + text[len(text) - n + left:]

    return Line(sample(_prefix(font, width, len(text)-1, sample)), font)


_WORD = re.compile(r"[A-Za-z0-9_@./:+%\-]")


def _break_at(font, part, width, start):
    length = _prefix(font, width, len(part)-start, lambda n: part[start:start+n])
    end = start + length
    if end < len(part):
        if length > 1 and part[end] in "，。！？；：、）》】”":
            end -= 1
        if _WORD.match(part, end):
            pos = end
            while pos > start and _WORD.fullmatch(part[pos-1]):
                pos -= 1
            if pos > start:
                return pos
    return end


def split_lines(font, text, width, max_lines=None):
    """保留显式换行，在宽度允许时将连续的西文单词整体换行"""
    for part in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        start = 0
        while True:
            if max_lines == 1:
                yield part[start:], True
                return
            if max_lines is not None:
                max_lines -= 1
            end = _break_at(font, part, width, start)
            if end >= len(part):
                yield part[start:], False
                break
            # 单字也放不下时仍向前推进，是否显示由绘制端决定
            stop = max(start + 1, end)
            yield part[start:stop].rstrip(), end == start
            start = stop
            while start < len(part) and part[start].isspace():
                start += 1
            if start == len(part):
                break


def wrap(font, text, width, max_lines=None, middle_ellipsis=False):
    """给超宽字符留出行高，在行数受限时省略尾部"""
    for value, overflow in split_lines(font, text, width, max_lines):
        if overflow:
            yield fit(font, value, width, middle_ellipsis=middle_ellipsis)
        else:
            yield Line(value, font)


def wrap_items(font, items, width, separator=" "):
    """优先按完整条目换行，过长单项用省略号截断"""
    rows = []
    pending = ""
    for item in items:
        if isinstance(item, tuple):
            # 保留后缀，长名称从中间省略
            name, suffix = item
            available = width - font.layout_bounds(suffix).x
            item = fit(font, name, available, middle_ellipsis=True).text + suffix
        piece = fit(font, item, width).text
        candidate = separator.join((pending, piece)) if pending else piece
        if pending and font.layout_bounds(candidate).x > width:
            rows.append(pending)
            pending = piece
        else:
            pending = candidate
    if pending:
        rows.append(pending)
    return rows


class TextBlock(StyledString):
    """提前按行排版，测量和绘制共用断行结果"""

    def __init__(self, text, weight, size, **style):
        budget = style.pop("max_lines", None)
        middle = style.pop("middle_ellipsis", False)
        minimum = style.pop("min_size", None)
        super().__init__("", weight, size, **style)
        if minimum is not None:
            fit(self.font, text, self.max_width, number=True, min_size=minimum)
        self.lines = tuple(wrap(self.font, text, self.max_width, budget, middle))
        self.content = "\n".join(row.text for row in self.lines)
        self.line_height = int(self.font.default_line_height() * self.line_multiplier)
        self.height = self.padding_bottom + self.line_height * len(self.lines)


def draw_block(image, block, x, y):
    """绘制定高行并返回包含底部留白的下一个纵坐标"""
    for index, row in enumerate(block.lines):
        row.draw(image, x, y + block.line_height * index, block.font.paint.color)
    return y + block.height
