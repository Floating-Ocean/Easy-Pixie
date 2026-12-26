"""按字体实际宽度截断、缩放和断行"""

import re
from dataclasses import dataclass
from math import ceil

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
    suffix = options.get("suffix", "")
    line = Line(text + suffix, font)
    if width is None or line.width <= width:
        return line
    if number:
        min_size = options.get("min_size", 1)
        while font.size > min_size:
            font.size -= 1
            if line.width <= width:
                return line
        return Line("", font)
    if font.layout_bounds("…" + suffix).x > width:
        return fit(font, suffix, width) if suffix else Line("", font)

    def sample(n):
        left = n // 2 if middle_ellipsis else n
        return text[:left] + "…" + text[len(text) - n + left:] + suffix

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


def split_lines(font, text, width, max_lines=None, *, overflow="wrap"):
    """保留显式换行，在宽度允许时将连续的西文单词整体换行"""
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for index, part in enumerate(parts):
        start = 0
        while True:
            if max_lines == 1:
                last = part[start:]
                if index + 1 < len(parts):
                    if overflow == "middle":
                        last = " ".join([last, *parts[index+1:]])
                    elif overflow == "ellipsis":
                        last += "…"
                yield last, True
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


def wrap(font, text, width, max_lines=None, middle_ellipsis=False, **options):
    """给超宽字符留出行高，在行数受限时省略尾部"""
    mode = "middle" if middle_ellipsis else "ellipsis" if options.get("ellipsis") else "wrap"
    for value, needs_fit in split_lines(font, text, width, max_lines, overflow=mode):
        if needs_fit:
            yield fit(font, value, width, middle_ellipsis=middle_ellipsis)
        else:
            yield Line(value, font)


def wrap_items(font, items, width, separator=" ", *, middle=False):
    """优先按完整条目换行，过长单项用省略号截断"""
    rows = []
    pending = ""
    for item in items:
        if isinstance(item, tuple):
            # 每轮测量完整候选行，避免分开测量后因字距和取整丢失后缀。
            name, suffix = item
            piece = fit(font, name, width, middle_ellipsis=True, suffix=suffix).text
        else:
            piece = fit(font, item, width, middle_ellipsis=middle).text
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
    """一次排版得到各行的字形、行高和绘制位置"""

    def __init__(self, text, weight, size, **style):
        super().__init__(content=text, font_weight=weight, font_size=size, **style)

    def _shrink_items(self, separator, budget, minimum):
        pieces = ["".join(item) if isinstance(item, tuple) else item for item in self.content]
        while self.font.size > minimum:
            if all(self.font.layout_bounds(piece).x <= self.max_width for piece in pieces):
                rows = wrap_items(self.font, pieces, self.max_width, separator)
                if not budget or len(rows) <= budget:
                    return
            self.font.size -= 1

    def _layout(self, **style):
        text, size = self.content, self.font.size
        budget = style.pop("max_lines", None)
        middle = style.pop("middle_ellipsis", False)
        minimum = style.pop("min_size", None)
        separator = style.pop("separator", " ")
        spacing = style.pop("line_height", "font")
        guide = style.pop("ink_align", None)
        factor = style.pop("factor", 0)
        if isinstance(text, (list, tuple)):
            if minimum:
                self._shrink_items(separator, budget, minimum)
            items = wrap_items(self.font, text, self.max_width, separator, middle=middle)
            if budget and len(items) > budget and middle:
                rest = separator.join(items[budget-1:])
                items[budget-1] = fit(self.font, rest, self.max_width, middle_ellipsis=True).text
            elif budget and len(items) > budget and style.get("ellipsis"):
                last = items[budget-1].removesuffix("…") + "…"
                items[budget-1] = fit(self.font, last, self.max_width).text
            self.lines = tuple(Line(value, self.font) for value in items[:budget])
        else:
            if budget == 1:
                text = " ".join(text.split())
            if minimum:
                fit(self.font, text, self.max_width, number=True, min_size=minimum)
            self.lines = tuple(wrap(self.font, text, self.max_width, budget, middle,
                                    ellipsis=style.pop("ellipsis", False)))
        self.content = "\n".join(row.text for row in self.lines)
        step = size if spacing == "em" else self.font.default_line_height()
        self.line_height = (spacing if isinstance(spacing, int)
                            else int(step * self.line_multiplier))
        self.height = self.padding_bottom + self.line_height * len(self.lines)
        self.width = 0
        self.positions = []

        if self.lines:
            self._place(factor, spacing, guide)

    def _place(self, factor, spacing, guide):
        """按墨迹或行框测量，所有行共用同一横向对齐方式"""
        if spacing == "ink" and not guide:
            boxes = [self.font.typeset(row.text).compute_bounds() for row in self.lines]
            step = self.line_height
            top = min(i*step + b.y for i, b in enumerate(boxes))
            end = max(i*step + b.y + (b.h or step) for i, b in enumerate(boxes))
            self.height = ceil(end-top) + self.padding_bottom
            self.width = ceil(max(b.w for b in boxes))
            self.positions = [((self.width-b.w)*factor-b.x, i*step-top)
                              for i, b in enumerate(boxes)]
            return
        widths = [row.width for row in self.lines]
        self.width = round(max(widths))
        top = (self.line_height-self.font.size)/2 if spacing == "em" else 0
        if guide:
            top, end = self.lines[0].align_ink(0, center=guide == "center")
            if guide == "top":
                self.height = end + self.padding_bottom + (len(widths)-1)*self.line_height
        self.positions = [((self.width-width)*factor, top+i*self.line_height)
                          for i, width in enumerate(widths)]


def draw_block(image, block, x, y):
    """复用测量时确定的坐标，返回包含底部留白的纵坐标"""
    for row, (dx, dy) in zip(block.lines, block.positions):
        row.draw(image, x+dx, y+dy, block.font.paint.color)
    return y + block.height
