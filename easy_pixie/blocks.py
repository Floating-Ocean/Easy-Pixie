"""定高行文本、等高网格与连续分栏"""

from contextvars import ContextVar

import pixie

from .brush import FontFamily, Painter
from .color import GradientColor
from .layout import Column, Row, _group, _shares, balanced_column_counts
from .lines import draw_block
from .shape import GradientDirection, Loc, draw_gradient_rect, draw_mask_rect, draw_rect
from .text import calculate_width
from .view import Box, View, font_baseline, paint, parse_color


_grid_sizes = ContextVar("grid_sizes", default=None)


class BlockText(View):
    """按字体默认行高排版，支持按词组折行、最小字号和墨迹顶边对齐"""

    def __init__(self, value, *, size, font_weight="M", **style):
        self.value, self.size, self.weight = value, size, font_weight
        self.family = style.pop("font_family", None) or FontFamily()
        self.options = {
            "font_color": parse_color(style.pop("color", "#000")),
            "max_lines": int(style.pop("max_lines", 0)) or None,
            "min_size": int(style.pop("min_size", 0)) or None,
            "middle_ellipsis": style.pop("overflow", "") == "middle",
            "line_multiplier": style.pop("line_multiplier", 1),
        }
        self.size_group = style.pop("size_group", None)
        if "max_width" in style:
            self.options["max_width"] = int(style.pop("max_width"))
        super().__init__(**style)

    def content(self, horizontal, vertical):
        options = self.options.copy()
        width = horizontal.limit
        if width is None:
            width = options.pop("max_width", 1024)
        else:
            width = min(width, options.pop("max_width", width))
        if width <= 0:
            return Box(0, 0, lambda *_: None)
        text = self.value
        sizes = _grid_sizes.get() if self.size_group else None
        size = self.size
        if sizes is not None and self.size_group in sizes:
            size = max(options["min_size"] or 1, min(size, sizes[self.size_group]))
        if isinstance(text, list):
            text = "\n".join(self.family.wrap_items(text, width, size, self.weight))
        block = self.family.styled(str(text), self.weight, size, max_width=width, **options)
        if sizes is not None:
            sizes[self.size_group] = min(sizes.get(self.size_group, size), int(block.font.size))
        return Box(calculate_width(block), block.height,
                   lambda img, x, y: draw_block(img, block, x, y), font_baseline(block.font))


class Panel(Column):
    """带独立蒙版或渐变背景的列，支持叠加半透明颜色"""

    accepts_children = True

    def __init__(self, *children, fill=None, gradient=None, **style):
        super().__init__(*children, **style)
        self.fill = fill if gradient else parse_color(fill)
        self.gradient = gradient

    def measure(self, *args, **kwargs):
        box = super().measure(*args, **kwargs)
        m = self.margin
        width, height = box.width - m.left - m.right, box.height - m.top - m.bottom
        if width <= 0 or height <= 0:
            return box

        def draw(img, x, y):
            loc = Loc(x + m.left, y + m.top, int(width), int(height))
            if self.gradient:
                draw_gradient_rect(img, loc, self.gradient,
                                   GradientDirection.DIAGONAL_LEFT_TO_RIGHT)
                Painter(img).rectangle((loc.x, loc.y, width, height), self.fill)
            elif self.fill:
                draw_mask_rect(img, loc, self.fill, min(self.style.radius, height // 2))
            box.draw(img, x, y)

        return Box(box.width, box.height, draw)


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


class FlexibleRow(Row):
    """当行宽不足时收窄间距"""

    accepts_children = True

    def __init__(self, *children, min_gap=0, **style):
        super().__init__(*children, **style)
        self.minimum = int(min_gap)

    def _spacing(self, lengths, main):
        count = len(lengths) - 1
        if count <= 0 or main.limit is None:
            return super()._spacing(lengths, main)
        gap = min(self.gap, max(self.minimum, (main.limit-sum(lengths))//count))
        return sum(lengths)+gap*count, 0, gap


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


class VerticalBar(View):
    """从底部向上填充，可设置可见底座高度"""

    def __init__(self, value, color, base=0, fraction=1, **style):
        super().__init__(**style)
        self.proportion = value
        self.base = int(base)
        self.fraction = fraction
        self.paint = paint(color)

    def content(self, horizontal, vertical):
        w, h = horizontal.size, vertical.size
        length = self.base + (h-self.base)*self.proportion*self.fraction
        return Box(w, h, lambda img, x, y: draw_rect(
            img, self.paint, Loc(x, y+h-length, w, length), self.style.radius))


COMPONENTS = {cls.__name__: cls for cls in (
    BlockText, Panel, BalancedColumns, FlexibleRow, UniformGrid, ProgressRow, ProgressGrid,
    VerticalBar)}
