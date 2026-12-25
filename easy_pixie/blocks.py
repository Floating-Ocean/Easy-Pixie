"""等高网格与连续分栏"""

import pixie

from .color import GradientColor
from .layout import Column, Row, _group, _shares, balanced_column_counts
from .shape import GradientDirection, Loc, draw_gradient_rect, draw_mask_rect, draw_rect
from .view import Box, _grid_sizes, parse_color


class _FixedColumns(Column):
    """列间距只计入相邻列的起点距离，末列之后不留间距"""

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

    accepts_children = True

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
        return _group(self.total, max(0, flush(y)-self.gap), positions)


class UniformGrid(Column):
    """单元格等高等宽，同组文本共享最小适配字号"""

    accepts_children = True

    def __init__(self, *children, columns, inset=0, fill=None, **style):
        self.cell_height = int(style.pop("cell_height", 0))
        super().__init__(*children, **style)
        if columns < 1:
            raise ValueError("columns 至少为 1")
        self.columns = columns
        self.inset = int(inset)
        self.fill = parse_color(fill)

    def _cells(self, widths):
        inner = [max(0, width-2*self.inset) for width in widths]

        def measure():
            return [v.measure(inner[i % self.columns]) for i, v in enumerate(self.children)]

        # 首次测量收集各组的最小字号，嵌套的网格各自维护一份
        sizes = {}
        token = _grid_sizes.set(sizes)
        try:
            boxes = measure()
            return measure() if sizes else boxes
        finally:
            _grid_sizes.reset(token)

    def content(self, horizontal, vertical):
        if not self.children:
            return _group(0, 0, [])
        total = horizontal.limit
        if total is None:
            width = max(v.outer_width for v in self.children) + 2*self.inset
            total = (width+self.gap)*self.columns-self.gap
        space = max(0, total-self.gap*(self.columns-1))
        widths = list(_shares(space, [1]*self.columns))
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

    accepts_children = True

    def __init__(self, *children, fraction, colors, dashed=False, **style):
        super().__init__(*children, **style)
        if not 1 <= len(children) <= 3:
            raise ValueError("ProgressRow 需要 1 至 3 个子组件，最后一个为条尾数值")
        self.fraction = fraction
        self.colors = [parse_color(color) for color in colors]
        self.key = tuple((c.r, c.g, c.b, c.a) for c in self.colors)
        self.dashed = dashed


class ProgressGrid(_FixedColumns):
    """纵向分栏的条形图，共享数值列预留宽度与缩放比例"""

    accepts_children = True

    def __init__(self, *children, **style):
        if any(not isinstance(row, ProgressRow) for row in children):
            raise ValueError("ProgressGrid 只接受 ProgressRow")
        self.bar_height = int(style.pop("bar_height"))
        self.bar_top = int(style.pop("bar_top"))
        self.range = (int(style.pop("bar_min")), int(style.pop("bar_max")))
        self.dashes = (int(style.pop("dash_length")), int(style.pop("dash_gap")))
        super().__init__(*children, **style)

    def _layout(self, row, tail, scale):
        low, high = self.range
        length = (low+(high-low)*row.fraction)*scale
        texts = []
        end = max(0, self.span-tail.width)
        limit = max(0, end-self.gap)
        dx = 0
        if len(row.children) == 3:
            left = row.children[0].measure(max(0, limit-row.gap))
            texts.append((left, 0, 0))
            dx = left.width + row.gap
        if len(row.children) >= 2:
            middle = row.children[-2].measure(max(0, limit-dx))
            texts.append((middle, dx, 0))
            dx += middle.width
        texts.append((tail, min(end, max(length, dx)+self.gap), 0))
        height = max(box.height for box, _, _ in texts)
        return length, _group(self.span, max(height, self.bar_top+self.bar_height), texts)

    def content(self, horizontal, vertical):
        tails = [row.children[-1].measure(self.span) for row in self.children]
        return self._columns(tails)

    def _columns(self, tails):
        depth = max(1, (len(tails)+self.columns-1)//self.columns)
        available = self.span - self.gap - max((b.width for b in tails), default=0)
        scale = min(1, max(0, available)/self.range[1])
        bars, positions = [], []
        y = height = 0
        for i, (row, tail) in enumerate(zip(self.children, tails)):
            if not i % depth:
                y = 0
            x = (i//depth)*self.step
            length, labels = self._layout(row, tail, scale)
            positions.append((labels, x, y))
            bars.append((row, x, y+self.bar_top, length))
            y += labels.height
            height = max(height, y)
        return self._combine(_group(self.total, height, positions), bars)

    def _combine(self, labels, bars):
        def draw(image, x, y):
            cache = {}
            for row, dx, dy, length in bars:
                if row.dashed and length >= 1:
                    self._dashes(image, x+dx, y+dy, length, row.colors[1])
            labels.draw(image, x, y)
            for row, dx, dy, length in bars:
                if row.dashed or length < 1:
                    continue
                width = int(length)
                key = width, row.key
                if key not in cache:
                    tile = pixie.Image(width, self.bar_height)
                    draw_gradient_rect(tile, Loc(0, 0, width, self.bar_height),
                                       GradientColor(row.colors, [0., .5, 1.], ""),
                                       GradientDirection.HORIZONTAL, min(width, self.bar_height)/2)
                    cache[key] = tile
                image.draw(cache[key], pixie.translate(x+dx, y+dy))

        return Box(labels.width, labels.height, draw)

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
