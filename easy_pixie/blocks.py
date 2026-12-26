"""等高网格与连续分栏"""

from abc import ABC
from math import isfinite
from typing import ClassVar

import pixie

from .brush import parse_color
from .layout import Grid, Row, ViewGroup, balanced_column_counts
from .shape import Loc, draw_mask_rect, draw_rect
from .view import Box, measure_text_groups
from .xml_values import boolean, words


class _FixedColumns(ViewGroup, ABC):
    """列间距只计入相邻列的起点距离，末列之后不留间距"""

    xml_attributes: ClassVar = {"columns": int}

    def __init__(self, *children, columns, column_width, column_gap=0, **style):
        if columns < 1:
            raise ValueError("columns 至少为 1")
        super().__init__(*children, **style)
        self.columns = columns
        self.span = int(column_width)
        self.step = self.span + int(column_gap)

    @property
    def total(self):
        """含列间距的内容宽度"""
        return (self.columns-1)*self.step + self.span


class BalancedColumns(_FixedColumns):
    """连续的窄块按高度均衡分栏，宽块独占一行"""

    def content(self, horizontal, vertical):
        pending, positions = [], []

        def flush(y):
            counts = balanced_column_counts([b.height for b in pending], self.gap, self.columns)
            bottom = y
            for column, count in enumerate(counts):
                top = y
                for box in pending[:count]:
                    positions.append((box, column*self.step, top))
                    top += box.height + self.gap
                del pending[:count]
                bottom = max(bottom, top)
            return bottom

        y = 0
        for child in self.children:
            box = child.measure(self.span)
            if box.width > self.span:
                y = flush(y)
                positions.append((box, 0, y))
                y += box.height + self.gap
            else:
                pending.append(box)
        return Box.group(self.total, max(0, flush(y)-self.gap), positions)


class UniformGrid(Grid):
    """单元格等高等宽，同组文本共享最小适配字号"""

    def __init__(self, *children, columns, inset=0, fill=None, **style):
        self.cell_height = int(style.pop("cell_height", 0))
        super().__init__(*children, columns=columns, **style)
        self.inset = int(inset)
        self.fill = parse_color(fill)

    def _cells(self, widths):
        inner = [max(0, width-2*self.inset) for width in widths]

        def measure():
            return [v.measure(inner[i % self.columns]) for i, v in enumerate(self.children)]

        return measure_text_groups(measure)

    def content(self, horizontal, vertical):
        if not self.children:
            return Box.group(0, 0, [])
        total, widths = self._column_widths(horizontal.limit, self.inset)
        boxes = self._cells(widths)
        height = max(self.cell_height, max(b.height for b in boxes))
        rows = (len(boxes)+self.columns-1)//self.columns

        def draw(image, x, y):
            for i, box in enumerate(boxes):
                row, col = divmod(i, self.columns)
                if col == 0:
                    left = x
                top = y+row*(height+self.gap)
                width = widths[col]
                if self.fill and width and height:
                    rect = Loc(left, top, width, height)
                    draw_mask_rect(image, rect, self.fill, self.style.radius)
                box.draw(image, left+self.inset, top+(height-box.height)//2)
                left += width+self.gap

        return Box(total, rows*(height+self.gap)-self.gap, draw)


class ProgressRow(Row):
    """按前缀、名称、条尾数值排列。可从左侧依次省略前缀和名称"""

    xml_attributes: ClassVar = {"fraction": float, "colors": words, "dashed": boolean}

    def __init__(self, *children, fraction, colors, dashed=False, **style):
        super().__init__(*children, **style)
        if not 1 <= len(children) <= 3:
            raise ValueError("ProgressRow 需要 1 至 3 个子组件，最后一个为条尾数值")
        if not isfinite(fraction):
            raise ValueError("fraction 必须是有限值")
        self.fraction = min(1, max(0, fraction))
        self.colors = [parse_color(color) for color in colors]
        if len(self.colors) == 1:
            self.colors *= 2
        if len(self.colors) not in (2, 3):
            raise ValueError("ProgressRow 需要 1 至 3 个颜色")
        self.key = tuple((c.r, c.g, c.b, c.a) for c in self.colors)
        self.dashed = dashed

    @staticmethod
    def _bounded(label, width, height):
        box = label.measure(width, height)
        if box.width > width:
            return label.measure(width, height, fill_x=True)
        return box

    def measure_tail(self, width):
        """预先测量数值，报告扣除行内外边距和数值之后的可用宽度。"""
        inner = self._horizontal_axis(width, True).limit
        tail = self._bounded(self.children[-1], inner, self._vertical_axis(None, False).size)
        return tail, max(0, inner-tail.width)

    def _labels(self, width, height, tail_gap, *, reflow=False):
        tail = self._bounded(self.children[-1], width, height)
        needed = tail.height
        space = max(0, width-tail.width-tail_gap)
        positions = []
        dx = 0
        for index, label in enumerate(self.children[:-1]):
            gap = self.gap if index < len(self.children)-2 else 0
            available = max(0, space-dx-gap)
            box = self._bounded(label, available, height)
            if reflow and label.style.height == "match_parent":
                needed = max(needed, self._bounded(label, available, None).height)
            needed = max(needed, box.height)
            positions.append((box, dx))
            dx += box.width + gap
        positions.append((tail, dx))
        return positions, needed

    def measure_labels(self, width, track_height, tail_gap):
        """先确定行高和最终尾宽，再由网格分配共享轨道宽度。"""
        inner = self._horizontal_axis(width, True).limit
        vertical = self._vertical_axis(None, False)
        labels, needed = self._labels(inner, vertical.size, tail_gap)
        stretch = {i for i, child in enumerate(self.children)
                   if child.style.height == "match_parent"}
        height = vertical.size
        if stretch and height is None:
            for _ in range(8):
                needed = max(track_height, needed)
                if height is not None and needed <= height:
                    break
                height = self._stretch_height(vertical, needed)
                labels, needed = self._labels(inner, height, tail_gap, reflow=True)
        natural = max([track_height] + [b.height for i, (b, _) in enumerate(labels)
                                        if i not in stretch])
        if not stretch:
            height = natural
        offset = round((height - natural) * vertical.factor)
        positions = [(box, x, 0 if i in stretch else offset)
                     for i, (box, x) in enumerate(labels)]
        return (positions, height, offset), max(0, inner-labels[-1][0].width)

    def content(self, horizontal, vertical, *, labels=None, track=None, tail_gap=0):
        if track is None:
            return super().content(horizontal, vertical)
        items, height, offset = labels
        positions = list(items)
        tail, dx, y = positions[-1]
        end = max(0, horizontal.limit-tail.width)
        positions[-1] = (tail, min(end, max(track.width, dx)+tail_gap), y)
        # 虚线放在标签下方，实心渐变覆盖标签底部。
        positions.insert(0 if self.dashed else len(positions), (track, 0, offset))
        return Box.group(horizontal.limit, height, positions)


class ProgressGrid(_FixedColumns):
    """纵向分栏的条形图，共享数值列预留宽度与缩放比例"""

    def __init__(self, *children, **style):
        if any(not isinstance(row, ProgressRow) for row in children):
            raise ValueError("ProgressGrid 只接受 ProgressRow")
        self.bar_height = int(style.pop("bar_height"))
        self.bar_top = int(style.pop("bar_top"))
        self.range = (int(style.pop("bar_min")), int(style.pop("bar_max")))
        self.dashes = (int(style.pop("dash_length")), int(style.pop("dash_gap")))
        if self.bar_height <= 0 or not 0 <= self.range[0] <= self.range[1] or not self.range[1]:
            raise ValueError("进度条的高度和最大宽度须为正，最小宽度应在有效范围内")
        if self.dashes[0] <= 0 or self.dashes[1] < 0:
            raise ValueError("虚线长度须为正，间距不能为负")
        super().__init__(*children, **style)

    def _measure_labels(self):
        measured = [row.measure_labels(self.span, self.bar_top+self.bar_height, self.gap)
                    for row in self.children]
        room = min((space for _, space in measured), default=0)
        scale = min(1, max(0, room-self.gap)/self.range[1])
        return [labels for labels, _ in measured], scale

    def content(self, horizontal, vertical):
        # 只共享比例尺，行内的实际可用空间和标签排布由行自己决定。
        rows, scale = self._measure_labels()
        depth = max(1, (len(rows)+self.columns-1)//self.columns)
        cache, positions = {}, []
        y = height = 0
        for i, (row, labels) in enumerate(zip(self.children, rows)):
            if not i % depth:
                y = 0
            box = row.measure(self.span, fill_x=True, labels=labels, tail_gap=self.gap,
                              track=self._bar(row, scale, cache))
            positions.append((box, (i//depth)*self.step, y))
            y += box.height
            height = max(height, y)
        return Box.group(self.total, height, positions)

    def _bar(self, row, scale, cache):
        low, high = self.range
        length = (low+(high-low)*row.fraction)*scale
        width = int(length)

        def draw(image, x, y):
            if width < 1:
                return
            if row.dashed:
                self._dashes(image, x, y+self.bar_top, length, row.colors[1])
                return
            key = width, row.key
            if key not in cache:
                tile = pixie.Image(width, self.bar_height)
                gradient = pixie.Paint(pixie.LINEAR_GRADIENT_PAINT)
                for dx in (0, width):
                    gradient.gradient_handle_positions.append(pixie.Vector2(dx, 0))
                for i, color in enumerate(row.colors):
                    stop = i / (len(row.colors)-1)
                    gradient.gradient_stops.append(pixie.ColorStop(color, stop))
                draw_rect(tile, gradient, Loc(0, 0, width, self.bar_height),
                          min(width, self.bar_height)/2)
                cache[key] = tile
            image.draw(cache[key], pixie.translate(x, y+self.bar_top))

        return Box(round(length), self.bar_top+self.bar_height, draw)

    def _dashes(self, image, x, y, length, color):
        target, gap = self.dashes
        count = min(max(3, int(length//target)), int((length+gap)//(1+gap)))
        width = (length-gap*(count-1))/count
        brush = pixie.Paint(pixie.SOLID_PAINT)
        brush.color = color
        for index in range(count):
            loc = Loc(round(x+index*(width+gap)), y, round(width), self.bar_height)
            draw_rect(image, brush, loc, min(loc.width, loc.height)/2)


COMPONENTS = {cls.__name__: cls for cls in (
    BalancedColumns, UniformGrid, ProgressRow, ProgressGrid)}
