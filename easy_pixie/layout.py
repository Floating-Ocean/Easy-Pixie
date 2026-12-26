"""组合布局，所有子元素都以含外边距的尺寸参与排版"""

from abc import ABC
from itertools import accumulate
from math import floor
from typing import ClassVar

from .view import Box, View
from .xml_values import boolean

__all__ = ["ViewGroup", "Row", "Column", "Stack", "Grid", "Flow", "balanced_column_counts"]


def _shares(total, weights, rounding=round):
    """按累计比例取整，避免余数在最后一列形成空隙"""
    amount = sum(weights)
    used = previous = 0
    last = max(i for i, weight in enumerate(weights) if weight)
    for i, weight in enumerate(weights):
        used += weight
        edge = total if i >= last else rounding(total * used / amount)
        yield edge - previous
        previous = edge


class ViewGroup(View, ABC):
    """子类在 content 中测量 children，返回排好位置的 Box。"""

    accepts_children = True
    xml_child_type = View
    xml_attributes: ClassVar = {"gap": int}

    def __init__(self, *children, gap=0, **style):
        super().__init__(**style)
        self.children = children
        self.gap = gap

    def _stretch_height(self, vertical, natural):
        """仅有拉伸子项时才在组内分配最小高度，否则由外盒对齐整组"""
        if vertical.size is None and self.style.min_height and any(
                child.style.height == "match_parent" for child in self.children):
            return max(natural, self.style.min_height - vertical.extra)
        return natural


class _Linear(ViewGroup):
    equal = False
    vertical = False
    align_baseline = False
    min_gap = None

    def __init__(self, *children, justify="start", round_mode="nearest", **style):
        super().__init__(*children, **style)
        self.justify = justify
        self.round_side = {"nearest": round, "floor": floor}[round_mode]

    def _remaining(self, space, used):
        gaps = max(0, len(self.children)-1)
        gap = self.gap
        if self.min_gap is not None and space - used <= gap * gaps:
            gap = min(gap, self.min_gap)
        return max(0, space - used - gap * gaps)

    def _stretch_boxes(self, boxes, horizontal, height, baseline):
        def stretch(child, box, width, fill):
            target = height - box.baseline_shift(baseline)
            if child.style.height != "match_parent" or (
                    target == box.height and not box.extra_descent):
                return box
            return child.measure(width, target, fill_x=fill,
                                 _baseline=box.baseline if self.align_baseline else None)

        weights = [child.style.weight for child in self.children]
        distribute = horizontal.limit is not None and not self.equal and any(weights)
        for i, child in enumerate(self.children):
            if child.style.height != "match_parent" or (distribute and weights[i]):
                continue
            box = boxes[i]
            if horizontal.limit is not None and self.equal:
                boxes[i] = stretch(child, box, box.width, True)
            else:
                boxes[i] = stretch(child, box, horizontal.limit, False)
        needed = 0
        if distribute:
            used = sum(box.width for box, weight in zip(boxes, weights) if not weight)
            shares = _shares(self._remaining(horizontal.limit, used), weights, self.round_side)
            for i, share in enumerate(shares):
                if not weights[i]:
                    continue
                child, box = self.children[i], boxes[i]
                if share != box.width:
                    box = child.measure(share, fill_x=True)
                    needed = max(needed, box.height + box.baseline_shift(baseline))
                boxes[i] = stretch(child, box, share, True)
        return needed

    def _boxes(self, horizontal, vertical):
        main = vertical if self.vertical else horizontal
        weights = [v.style.weight for v in self.children]
        if min(weights, default=0) < 0:
            raise ValueError("weight 不能为负")
        space = main.size
        if space is None and any(weights):
            space = main.limit
        if space is None or not any(weights):
            return [v.measure(horizontal.limit, vertical.size) for v in self.children]

        boxes = [None if v.style.weight else v.measure(horizontal.limit, vertical.size)
                 for v in self.children]
        used = sum(b.height if self.vertical else b.width for b in boxes if b)
        remaining = self._remaining(space, used)
        for i, share in enumerate(_shares(remaining, weights, self.round_side)):
            if weights[i]:
                view = self.children[i]
                boxes[i] = (view.measure(horizontal.limit, share, fill_y=True) if self.vertical
                            else view.measure(share, vertical.size, fill_x=True))
        return boxes

    def _cross_size(self, boxes, vertical):
        if self.vertical:
            return max((b.width for b in boxes), default=0), None
        baseline = None
        if self.align_baseline:
            baseline = max((b.baseline for b in boxes if b.baseline is not None), default=None)
        if baseline is None:
            size = max((b.height for b in boxes), default=0)
        else:
            size = max(b.height + b.baseline_shift(baseline) + b.extra_descent for b in boxes)
        return self._stretch_height(vertical, size), baseline

    def _measure_children(self, horizontal, vertical):
        boxes = self._boxes(horizontal, vertical._replace(size=None)
                            if self.align_baseline else vertical)
        size, baseline = self._cross_size(boxes, vertical)
        if not self.vertical and (self.align_baseline or vertical.size is None) and any(
                child.style.height == "match_parent" for child in self.children):
            # 图片变宽可能使相邻文字增加行数，限制自定义组件相互依赖时的复测次数。
            for _ in range(8):
                height = size if vertical.size is None else vertical.size
                natural = self._stretch_boxes(boxes, horizontal, height, baseline)
                needed, guide = self._cross_size(boxes, vertical)
                needed = max(needed, natural)
                if guide == baseline and (vertical.size is not None or needed <= size):
                    break
                size, baseline = max(size, needed), guide
        return boxes, size, baseline

    def content(self, horizontal, vertical):
        boxes, size, baseline = self._measure_children(horizontal, vertical)
        lengths = [b.height if self.vertical else b.width for b in boxes]
        length, offset, gap = self._spacing(lengths, vertical if self.vertical else horizontal)
        positions = []
        for i, box in enumerate(boxes):
            if self.vertical:
                side = self.round_side((size - box.width) * horizontal.factor)
                positions.append((box, side, round(offset)))
            else:
                side = self.round_side((size - box.height) * vertical.factor)
                positions.append((box, round(offset), side + box.baseline_shift(baseline)))
            offset += lengths[i] + gap
        if self.vertical:
            return Box.group(size, length, positions)
        return Box.group(length, size, positions, baseline)

    def _spacing(self, lengths, main):
        gaps = max(0, len(lengths) - 1)
        gap = self.gap
        if self.min_gap is not None and gaps and main.limit is not None:
            gap = min(gap, max(self.min_gap, (main.limit-sum(lengths))//gaps))
        length = sum(lengths) + gap*gaps
        minimum = self.style.min_height - main.extra if self.vertical else 0
        extra = max(0, (main.size if main.size is not None else minimum) - length)
        offsets = {"start": 0, "center": self.round_side(extra/2), "end": extra, "space_between": 0}
        offset = offsets[self.justify]
        if gaps and self.justify == "space_between":
            gap += extra/gaps
        return length + extra, offset, gap


class Row(_Linear):
    """横排，weight 按比例分配剩余宽度，verticalAlign="baseline" 对齐首行基线"""

    xml_attributes: ClassVar = {"equal": boolean}

    def __init__(self, *children, equal=False, min_gap=None, **style):
        self.min_gap = None if min_gap is None else int(min_gap)
        self.align_baseline = style.get("vertical_align") == "baseline"
        if self.align_baseline:
            del style["vertical_align"]
        super().__init__(*children, **style)
        self.equal = equal

    def _boxes(self, horizontal, vertical):
        if not self.equal or not self.children or horizontal.limit is None:
            return super()._boxes(horizontal, vertical)
        count = len(self.children)
        space = self._remaining(horizontal.limit, 0)
        # 向下取整保持严格等宽，适用于共享比例尺的相邻图表
        widths = [space // count] * count if self.round_side is floor else _shares(space, [1]*count)
        return [child.measure(width, vertical.size, fill_x=True)
                for child, width in zip(self.children, widths)]


class Column(_Linear):
    """竖排，weight 按比例分配剩余高度"""
    vertical = True

    def _boxes(self, horizontal, vertical):
        boxes = super()._boxes(horizontal, vertical)
        if vertical.limit is not None or not self.style.min_height:
            return boxes
        weights = [child.style.weight for child in self.children]
        used = sum(box.height for box in boxes) + self.gap * (len(boxes)-1)
        extra = self.style.min_height - vertical.extra - used
        if extra > 0 and any(weights):
            for i, share in enumerate(_shares(extra, weights, self.round_side)):
                if share:
                    height = boxes[i].height + share
                    boxes[i] = self.children[i].measure(horizontal.limit, height, fill_y=True)
        return boxes


class Stack(ViewGroup):
    """按声明顺序叠放，后声明的组件在上层"""

    def content(self, horizontal, vertical):
        boxes = [v.measure(horizontal.limit, vertical.size) for v in self.children]
        height = max((b.height for b in boxes), default=0)
        height = self._stretch_height(vertical, height)
        if vertical.size is None:
            for i, child in enumerate(self.children):
                if child.style.height == "match_parent" and boxes[i].height != height:
                    boxes[i] = child.measure(horizontal.limit, height)
        width = max((b.width for b in boxes), default=0)
        return Box.group(width, height, [
            (b, round((width-b.width)*horizontal.factor), round((height-b.height)*vertical.factor))
            for b in boxes
        ])


class Grid(ViewGroup):
    """等宽网格，按行高最大的单元格决定行高"""

    xml_attributes: ClassVar = {"columns": int}

    def __init__(self, *children, columns=2, **style):
        super().__init__(*children, **style)
        if columns < 1:
            raise ValueError("columns 至少为 1")
        self.columns = columns

    def _column_widths(self, width, inset=0):
        gaps = self.gap * (self.columns-1)
        if width is None:
            cell = max((v.outer_width for v in self.children), default=0) + 2*inset
            width = cell*self.columns + gaps
        return width, list(_shares(max(0, width-gaps), [1]*self.columns))

    def content(self, horizontal, vertical):
        width, widths = self._column_widths(horizontal.limit)
        positions = []
        y = 0
        for start in range(0, len(self.children), self.columns):
            x = height = 0
            for child, w in zip(self.children[start:start+self.columns], widths):
                box = child.measure(w, fill_x=True)
                positions.append((box, x, y))
                x += w + self.gap
                height = max(height, box.height)
            y += height + self.gap
        return Box.group(width, max(0, y-self.gap), positions)


class Flow(ViewGroup):
    """按可用宽度自动换行，每行可单独居中或右对齐"""

    def content(self, horizontal, vertical):
        lines = []
        boxes = []
        width = 0
        for view in self.children:
            box = view.measure(horizontal.limit)
            if (boxes and horizontal.limit is not None and
                    width+self.gap+box.width > horizontal.limit):
                lines.append((width, boxes))
                boxes, width = [], 0
            width += box.width + (self.gap if boxes else 0)
            boxes.append(box)
        lines.append((width, boxes))
        width = max(w for w, _ in lines)
        positions = []
        y = 0
        for length, row in lines:
            x = round((width-length)*horizontal.factor)
            height = max((b.height for b in row), default=0)
            for box in row:
                positions.append((box, x, y + round((height-box.height)*vertical.factor)))
                x += box.width + self.gap
            y += height + self.gap
        return Box.group(width, y-self.gap, positions)


def balanced_column_counts(heights, gap, columns):
    """保持输入顺序并最小化最高栏的高度，等高时优先用更少的栏"""
    if columns < 1:
        raise ValueError("至少需要一栏")
    total = len(heights)
    if total == 0:
        return [0] * columns
    prefix = list(accumulate((h + gap for h in heights), initial=0))
    # 保存每种前缀的最小高度和分栏结果，同高度时取最靠前的切分点
    previous = {0: (0, [])}
    candidates = []
    for count in range(1, min(total, columns) + 1):
        current = {}
        for end in range(count, total + 1):
            height, cut = min(
                (max(previous[i][0], prefix[end] - prefix[i] - gap), i)
                for i in range(count - 1, end) if i in previous
            )
            current[end] = (height, previous[cut][1] + [end-cut])
        candidates.append(current[total])
        previous = current
    _, groups = min(candidates, key=lambda pair: pair[0])
    return groups + [0] * (columns - len(groups))
