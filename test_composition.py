"""自定义容器与内置容器共用测量、绘图和 XML 入口。"""

import unittest
from unittest.mock import patch

import pixie

from easy_pixie import (
    Axis, Box, FontFamily, Image, ProgressGrid, ProgressRow, Row, Spacer, Stack, StyledString,
    Text, UniformGrid,
    ViewGroup, inflate, measure_text_groups,
)


class Cascade(ViewGroup):
    """每个子项在上一项的基础上向右下偏移。"""

    def content(self, horizontal: Axis, vertical: Axis, *, step=None):
        step = self.gap if step is None else step
        positions = []
        width = height = 0
        for i, child in enumerate(self.children):
            offset = i * step
            limit = None if horizontal.limit is None else max(0, horizontal.limit - offset)
            box = child.measure(limit)
            positions.append((box, offset, offset))
            width = max(width, offset + box.width)
            height = max(height, offset + box.height)
        return Box.group(width, height, iter(positions))


def progress(*children, width=70, **options):
    """控制条高、顶部和间隔，便于验证行的真实内容边界。"""
    return ProgressGrid(*children, columns=1, column_width=width, gap=4,
                        bar_min=0, bar_max=80, bar_top=2, bar_height=8,
                        dash_length=6, dash_gap=3, **options)


class TestComposition(unittest.TestCase):
    """父级只为当前测量分配空间，绘制可重复且与下一次测量无关。"""

    def test_custom_container_reuses_boxes(self):
        """可复用生成器组合的测量结果，并保留容器自己的边距。"""
        tree = inflate("""<Cascade padding="2" gap="6">
            <Spacer width="8" height="8" background="#ff0000"/>
            <Spacer width="match_parent" height="8" background="#0000ff"/>
        </Cascade>""", components={"Cascade": Cascade})
        first = tree.measure(24, step=4)
        second = tree.measure(24)
        self.assertEqual((first.width, first.height, second.height), (24, 16, 18))
        image = pixie.Image(48, 16)
        for x in (0, 24):
            self.assertEqual(first.draw(image, x), 16)
            self.assertEqual(image.get_color(x+2, 2).r, 1)
            self.assertEqual(image.get_color(x+6, 6).b, 1)
            self.assertEqual(image.get_color(x+21, 13).b, 1)
            self.assertEqual(image.get_color(x+22, 13).a, 0)

    def test_group_measurements_are_local(self):
        """分组字号在嵌套网格、失败重试和独立测量时互不影响。"""
        small = Text("123456", size=32, size_group="a", min_size=8, line_height="font")
        large = Text("A", size=32, size_group="a", min_size=8, line_height="font")
        grid = UniformGrid(small, columns=1)
        normal = large.measure(70).height
        nested, other = measure_text_groups(lambda: (grid.measure(70), large.measure(70)))
        self.assertLess(nested.height, normal)
        self.assertEqual(other.height, normal)

        def fail():
            small.measure(70)
            raise ValueError

        with self.assertRaises(ValueError):
            measure_text_groups(fail)
        self.assertEqual(large.measure(70).height, normal)
        small_box, large_box = measure_text_groups(lambda: (small.measure(70), large.measure(70)))
        self.assertEqual(small_box.height, large_box.height)
        self.assertLess(large_box.height, normal)

    def test_progress_gradient(self):
        """三色色标在水平方向依次出现。"""
        row = ProgressRow(Spacer(width=6), fraction=1, colors=["#f00", "#0f0", "#00f"])
        image = progress(row, width=90).render()
        self.assertGreater(image.get_color(4, 6).r, 0.85)
        self.assertEqual(image.get_color(5, 3).r, image.get_color(5, 6).r)
        self.assertGreater(image.get_color(40, 6).g, 0.95)
        self.assertGreater(image.get_color(75, 6).b, 0.85)

    def test_fixed_progress_label(self):
        """标签的固定宽度不能占用尾值和间距。"""
        label = Spacer(width=36, height=10, background="#ff0000")
        tail = Spacer(width=10, height=10, background="#0000ff")
        row = ProgressRow(label, tail, fraction=0, colors=["#ff0000"])
        image = progress(row, width=40).render()
        self.assertEqual(image.get_color(25, 5).r, 1)
        self.assertEqual(image.get_color(26, 5).a, 0)
        self.assertEqual(image.get_color(30, 5).b, 1)

    def test_progress_row_style_and_scale(self):
        """首行控制共享比例，内外边距、背景和高度由行处理。"""
        tail = Spacer(width=10, height=10, background="#0000ff")
        row = ProgressRow(tail, fraction=1, colors=["#ff0000"], margin=2, padding=3,
                          height=36, background="#00ff00")
        other = ProgressRow(tail, fraction=1, colors=["#ff0000"])
        self.assertEqual(row.measure(70).height, 40)
        first = progress(row, other).measure()
        narrow = progress(row, width=36).render()
        self.assertEqual((first.width, first.height, narrow.height), (70, 50, 40))
        self.assertEqual(narrow.get_color(30, 8).b, 1)
        image = pixie.Image(70, 50)
        first.draw(image)
        self.assertEqual(image.get_color(1, 10).a, 0)
        self.assertEqual(image.get_color(2, 10).g, 1)
        self.assertEqual(image.get_color(60, 10).b, 1)
        self.assertEqual(image.get_color(60, 38).a, 0)
        for x, y in ((5, 11), (0, 46)):
            self.assertEqual(image.get_color(x+44, y).r, 1)
            self.assertEqual(image.get_color(x+47, y).r, 0)
            self.assertEqual(image.get_color(x+50, y).b, 1)

    def test_stretched_image_width(self):
        """等比拉伸后按最终宽度排布后续项、分配权重。"""
        icon = Image(pixie.Image(10, 10), height="match_parent")
        label = Spacer(width=5, height=40, background="#ff0000")
        self.assertEqual(Row(icon, label).measure().width, 45)
        image = Row(icon, Spacer(weight=1), label, width=80).render()
        self.assertEqual(image.get_color(75, 0).r, 1)
        self.assertEqual(Row(icon, label).render().get_color(40, 0).r, 1)

    def test_stretched_image_reflow(self):
        """图片变宽使权重文字多换一行时，行高也随之增长。"""
        icon = Image(pixie.Image(10, 10), height="match_parent")
        for height in (None, "match_parent"):
            label = Text("甲"*9, size=20, line_height=20, weight=1, height=height)
            self.assertEqual(Row(icon, label, width=120).measure().height, 60)

    def test_progress_stretch_reflow(self):
        """尾图和标签同时拉伸时，按最终宽度测量文字所需高度。"""
        label = Text("甲"*9, size=20, line_height=20, height="match_parent")
        tail = Image(pixie.Image(10, 10), height="match_parent")
        row = ProgressRow(label, tail, fraction=0, colors=["#ff0000"])
        self.assertEqual(progress(row, width=124).measure().height, 60)

    def test_center_spacing(self):
        """中心起点只取整一次，子项之间没有空隙或覆盖。"""
        for tag in ("Row", "Column"):
            image = inflate(f"""<{tag} width="5" height="5" justify="center">
                <Spacer width="1" height="1" background="#ff0000"/>
                <Spacer width="1" height="1" background="#0000ff"/>
            </{tag}>""").render()
            first, second = ((2, 0), (3, 0)) if tag == "Row" else ((0, 2), (0, 3))
            self.assertTrue(image.get_color(*first).r)
            self.assertTrue(image.get_color(*second).b)

    def test_nested_baseline_cost(self):
        """同高嵌套基线行不会逐层重复测量整棵子树。"""
        leaf = Spacer(width=1, height=1)
        row = leaf
        for _ in range(10):
            row = Row(row, height="match_parent", vertical_align="baseline")
        with patch.object(leaf, "measure", wraps=leaf.measure) as measure:
            self.assertEqual(row.measure().height, 1)
            self.assertLessEqual(measure.call_count, 10)

    def test_box_translation(self):
        """平移测量盒不改变半像素对齐的取整方向。"""
        dot = Spacer(width=1, height=1, background="#ff0000")
        box = Stack(dot, width=2, height=2, align="center", vertical_align="center").measure()
        image = pixie.Image(5, 5)
        box.draw(image)
        box.draw(image, 3, 3)
        self.assertEqual(image.get_color(0, 0).r, 1)
        self.assertEqual(image.get_color(3, 3).r, 1)

    def test_stretched_tail(self):
        """先测量拉伸后的尾图，再为所有行计算统一比例。"""
        icon = Image(pixie.Image(10, 10), height="match_parent", background="#00ff00")
        row = ProgressRow(Spacer(height=40), icon, fraction=1, colors=["#ff0000"])
        other = ProgressRow(Spacer(width=10), fraction=1, colors=["#ff0000"])
        image = progress(row, other).render()
        self.assertEqual(image.get_color(30, 0).g, 1)
        self.assertEqual(image.get_color(35, 45).a, 0)

    def test_progress_stretch_width(self):
        """标签和尾部拉伸后仍按首次分配的空间计算百分比。"""
        for index in (0, 1):
            label = Text("ABC", height="match_parent", max_width="50%", max_lines=1)
            children = [Spacer(width=10, height=40)]
            children.insert(index, label)
            row = ProgressRow(*children, fraction=0, colors=["#ff0000"])
            with self.subTest(index=index), patch.object(
                    label, "measure", wraps=label.measure) as spy:
                progress(row, width=200).render()
                self.assertEqual(spy.call_args.args[0], spy.call_args_list[0].args[0])

    def test_progress_match_parent_height(self):
        """固定行和自适应行都要让标签与尾部填满内边距之间的空间。"""
        for height, middle, expected in ((24, 6, 20), (None, 18, 18), (None, 4, 10)):
            with self.subTest(height=height, middle=middle):
                row = ProgressRow(
                    Spacer(width=6, height="match_parent", background="#00ff00"),
                    Spacer(width="match_parent", height=middle),
                    Spacer(width=6, height="match_parent", background="#0000ff"),
                    padding=2, height=height, fraction=0, colors=["#ff0000"])
                image = progress(row).render()
                self.assertEqual(image.height, expected + 4)
                for x in (3, 64):
                    self.assertEqual(image.get_color(x, 1).a, 0)
                    self.assertEqual(image.get_color(x, expected+1).a, 1)
                    self.assertEqual(image.get_color(x, expected+2).a, 0)

    def test_progress_vertical_alignment(self):
        """固定高度和最小高度下，轨道与普通标签一起移动，拉伸标签填满内框"""
        for key in ("height", "min_height"):
            for align, offset in (("top", 0), ("center", 10), ("bottom", 20)):
                for stretch in (False, True):
                    with self.subTest(key=key, align=align, stretch=stretch):
                        labels = [Spacer(width=6, height=10, background="#0000ff")]
                        if stretch:
                            labels.insert(0, Spacer(width=6, height="match_parent",
                                                    background="#00ff00"))
                        row = ProgressRow(*labels, padding=2, fraction=1, colors=["#ff0000"],
                                          vertical_align=align, **{key: 34})
                        image = progress(row).render()
                        self.assertEqual(image.height, 34)
                        for x, start in ((65, 2), (30, 4)):
                            pixels = [y for y in range(34) if image.get_color(x, y).a]
                            self.assertEqual(pixels, list(range(start+offset, 12+offset)))
                        if stretch:
                            self.assertEqual(image.get_color(3, 2).a, 1)
                            self.assertEqual(image.get_color(3, 31).a, 1)

    def test_stretch_with_minimum_height(self):
        """横排与叠放的拉伸子项填满最小高度，普通子项仍按底边对齐"""
        for container in (Row, Stack):
            with self.subTest(container=container):
                view = container(Spacer(width=8, height="match_parent", background="#00ff00"),
                                 Spacer(width=4, height=10, background="#0000ff"),
                                 min_height=34, padding=2, vertical_align="bottom")
                image = view.render()
                self.assertEqual(image.get_color(8, 2).g, 1)
                self.assertEqual(image.get_color(8, 31).g, 1)
                x = 11 if container is Row else 3
                self.assertEqual(image.get_color(x, 21).b, 0)
                self.assertEqual(image.get_color(x, 22).b, 1)

    def test_progress_range(self):
        """极端比例仍给尾部留出空间，非法参数在绘图前报错。"""
        tail = Spacer(width=6, height=10, background="#0000ff")
        for dashed in (True, False):
            row = ProgressRow(tail, fraction=2, colors=["#ff0000"], dashed=dashed)
            image = progress(row, width=20).render()
            self.assertEqual(image.get_color(19, 6).b, 1)
            self.assertEqual(image.get_color(12, 6).a, 0)
        with self.assertRaises(ValueError):
            ProgressRow(tail, fraction=float("nan"), colors=["#ff0000"])
        with self.assertRaises(ValueError):
            ProgressRow(tail, fraction=0.5, colors=[])

    def test_brush_and_text_use_one_layout(self):
        """新接口不对空字符串做额外排版，旧接口仍可直接使用。"""
        fonts = FontFamily()
        with patch("easy_pixie.text.draw_text", side_effect=AssertionError):
            pen = fonts.brush("M", 20)
            block = fonts.styled("A", "M", 24)
            self.assertIsInstance(block, StyledString)
            self.assertEqual(block.font.typeface.ref, pen.typeface.ref)
            self.assertEqual(pen.size, 20)
            self.assertGreater(Text(block).render().height, 0)
        self.assertEqual(block.height, StyledString("A", "M", 24).height)
