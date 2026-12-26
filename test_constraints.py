"""文本约束与网格余数分配的回归测试"""

import unittest
from unittest.mock import patch

import pixie

from easy_pixie import (Chart, FontFamily, Image, Row, Spacer, StyledString, Text,
                        draw_text, inflate)
from easy_pixie.lines import Line


class TestConstraints(unittest.TestCase):
    """检查实际绘制和两轮测量"""

    def test_stretch_width(self):
        """拉伸高度时，百分比仍以原始可用宽度计算。"""
        for options in ({}, {"equal": True}, {"vertical_align": "baseline"}):
            label = Text("ABC", size=24, max_width="50%", max_lines=1, height="match_parent")
            with self.subTest(options=options), patch.object(Line, "draw", autospec=True) as draw:
                Row(label, width=200, min_height=40, **options).render()
                self.assertEqual(draw.call_args.args[0].text, "ABC")

    def test_layer_alignment(self):
        """固定图层在内边距以内对齐内容。"""
        image = inflate("""<Layer width="100" height="100" padding="2"
                            align="right" verticalAlign="bottom">
            <Spacer width="10" height="10" background="#ff0000"/>
        </Layer>""").render()
        self.assertEqual(image.get_color(2, 2).a, 0)
        self.assertEqual(image.get_color(88, 88).r, 1)
        self.assertEqual(image.get_color(98, 98).a, 0)

    def test_explicit_line_ellipsis(self):
        """最后可见行即使能放下，也应提示有隐藏段落。"""
        for text, last in (("甲\n乙\n丙", "乙…"), ("甲\n乙", "乙"), ("甲\r\n\r\n丙", "…")):
            with self.subTest(text=text), patch.object(Line, "draw", autospec=True) as draw:
                Text(text, max_lines=2, overflow="ellipsis", line_height="em").render(160)
                self.assertEqual([c.args[0].text for c in draw.call_args_list], ["甲", last])

    def test_list_autosize(self):
        """缩小字号时按完整条目、后缀和分隔符测量。"""
        label = Text(["甲乙", ("丙", "丁")], size=30, min_size=10, auto_size=True,
                     separator="·", max_lines=1)
        with patch.object(Line, "draw", autospec=True) as draw:
            label.render(80)
        line = draw.call_args.args[0]
        self.assertEqual(line.text, "甲乙·丙丁")
        self.assertLess(line.font.size, 30)
        self.assertGreaterEqual(line.font.size, 10)

    def test_column_minimum_weight(self):
        """最小高度仅给权重项追加自然高度以上的空间。"""
        for minimum, total in ((100, 100), (30, 40)):
            column = inflate(f"""<Column minHeight="{minimum}" padding="2" gap="6">
                <Spacer height="10" weight="1"/>
                <Spacer width="10" height="20" background="#ff0000"/>
            </Column>""")
            image = column.render()
            self.assertEqual(image.height, total)
            self.assertTrue(image.get_color(2, total-3).r)
            self.assertFalse(image.get_color(2, total-23).a)

    def test_middle_paragraphs(self):
        """最后一行可容纳剩余段落时合并，超宽时保留结尾。"""
        for width, expected in ((160, "乙 丙"), (48, "…丙")):
            with patch.object(Line, "draw", autospec=True) as draw:
                Text("甲\n乙\n丙", max_lines=2, overflow="middle").render(width)
            self.assertEqual(draw.call_args.args[0].text, expected)

    def test_chart_single_zero(self):
        """非空图表也在基线上标记单点零值。"""
        chart = Chart({"A": [5], "B": [0]}, colors=["#f00", "#0f0"], legend=False)
        image = chart.render(160, 120)
        self.assertEqual(image.get_color(80, 91).g, 1)

    def test_chart_ticks(self):
        """补出的最后一个刻度不覆盖前一个标签。"""
        chart = Chart({"a": [1, 2, 3, 4]}, labels=["测试标签"]*4, legend=False)
        with patch.object(Line, "draw", autospec=True) as draw:
            chart.render(160, 120)
        right = float("-inf")
        self.assertGreaterEqual(len(draw.call_args_list), 2)
        for call in draw.call_args_list:
            line, _, x, _, _ = call.args
            self.assertGreaterEqual(x, right)
            right = x + line.width

    def test_list_middle(self):
        """中间省略保留超长项或跨行列表的末尾。"""
        for items in (["abcdefghij"], ["abc", "def", "hij"]):
            with patch.object(Line, "draw", autospec=True) as draw:
                Text(items, size=24, overflow="middle").render(72)
            value = draw.call_args.args[0].text
            self.assertIn("…", value)
            self.assertTrue(value.endswith("j"))

    def test_list_ellipsis(self):
        """条目超过可见行数时省略，恰好放下时保留末项。"""
        for items, expected in ((["甲", "乙", "丙"], "甲…"), (["甲"], "甲")):
            with patch.object(Line, "draw", autospec=True) as draw:
                Text(items, size=24, overflow="ellipsis").render(48)
            self.assertEqual(draw.call_args.args[0].text, expected)

    def test_zero_width(self):
        """零宽文字不占高度也不越过相邻列"""
        for maximum in ('', 'maxWidth="180"'):
            with self.subTest(maximum=maximum):
                row = inflate(f'''<Row width="120">
                    <Spacer width="60"/>
                    <Text lineHeight="font" weight="1" size="30" {maximum}>ABCDEFG</Text>
                    <Spacer width="60" height="48"/>
                </Row>''')
                with patch.object(Line, "draw") as draw:
                    image = row.render()
                draw.assert_not_called()
                self.assertEqual(image.height, 48)
        empty = inflate('<Text lineHeight="font" size="20" maxWidth="0">AB</Text>')
        self.assertEqual(empty.measure(80).height, 0)

    def test_narrow_column(self):
        """文字列无空间或不足一个字时均不能覆盖邻列"""
        for label in (Text("ABC", line_height="em", size=30, weight=1),
                      Text(StyledString("ABC", "M", 30), weight=1),
                      Text("ABC", line_height="font", size=30, weight=1)):
            with self.subTest(view=type(label)):
                row = Row(Spacer(width=60), label, Spacer(width=60, height=48))
                self.assertEqual(row.measure(120).height, 48)
                for width in (0, 1):
                    image = row.render(120 + width)
                    self.assertFalse(any(image.get_color(x, y).a for y in range(image.height)
                                         for x in range(60 + width, image.width)))
                self.assertGreater(label.measure(31).height, label.measure(120).height)

    def test_tight_padding(self):
        """内外边距不能挤占相邻列，单独断行仍保留原文"""
        self.assertEqual(FontFamily().wrap_lines(["中文A"], 1, 36), ["中", "文", "A"])
        for width in range(7):
            row = inflate(f'''<Row width="{120+width}">
                <Spacer width="60"/>
                <Text lineHeight="em" maxLines="1" weight="1" padding="2" margin="1" background="#ff0000">ABC</Text>
                <Spacer width="60" height="48" background="#00ff00"/>
            </Row>''')
            image = row.render()
            self.assertEqual(image.get_color(60+width, 1).g, 1)

    def test_empty_layers(self):
        """零宽面板和内容为空的图层不申请零尺寸图像"""
        view = inflate('''<Column width="120">
            <Row width="match_parent">
                <Spacer width="60"/>
                <Column weight="1" height="30" background="#000"/>
                <Spacer width="60" height="48"/>
            </Row>
            <Layer width="60"><Text lineHeight="em" maxLines="1" if="@show">ABC</Text></Layer>
        </Column>''', {"show": False})
        self.assertEqual(view.render().height, 48)

    def test_image_aspect_ratio(self):
        """高度自适应时，按受限宽度推导图像高度。"""
        for fit in ("contain", "fill", "cover"):
            source = pixie.Image(200, 100)
            with self.subTest(fit=fit):
                self.assertEqual(Image(source, fit=fit).measure(50).height, 25)
                self.assertEqual(Image(source, fit=fit, height=80).measure(50).height, 80)

    def test_empty_limits(self):
        """图片尊重非强制上限，文字兼顾显式最大宽度"""
        icon = Image(pixie.Image(20, 20))
        self.assertEqual(icon.measure(0).width, 0)
        self.assertEqual(icon.measure(height=0).height, 0)
        self.assertEqual(icon.measure().width, 20)
        self.assertEqual(Text("ABC", max_width=0).height, 0)
        for width in (0, 1, 12):
            text = StyledString("AVATAR" * 10, "M", 30, max_width=width)
            image = pixie.Image(80, 140)
            draw_text(image, text, 0, 0)
            self.assertFalse(any(image.get_color(x, y).a for y in range(image.height)
                                 for x in range(width, image.width)))

    def test_item_spacing(self):
        """条目列表和字符串遵循相同的显式行高"""
        for values in (["ABC"], ["ABC", "ABC"]):
            block = Text(values, size=30, line_multiplier=1.5)
            plain = Text("\n".join(values), size=30, line_multiplier=1.5)
            self.assertEqual(block.measure(100).height, plain.measure(100).height)

    def test_text_uses_tightest_limit(self):
        """内外限宽取较小值，并保留自然换行"""
        text = inflate('<Text lineHeight="font" size="20" maxWidth="80">ABCDEFG</Text>')
        narrow = text.measure(45)
        wide = text.measure(120)
        self.assertLessEqual(narrow.width, 45)
        self.assertLessEqual(wide.width, 80)
        self.assertGreater(narrow.height, wide.height)
        self.assertEqual(text.measure().height, wide.height)

    def test_remainder_with_gap_and_inset(self):
        """两行共享相同列边界，背景与实际测量都使用分配后的列宽"""
        grid = inflate('''<UniformGrid columns="2" gap="2" inset="1" fill="#ff0000">
            <Spacer for="n in rows" width="match_parent" height="4" background="#0000ff"/>
        </UniformGrid>''', {"rows": range(4)})
        image = grid.render(13)
        for y in (0, 6):
            pixels = [image.get_color(x, y) for x in range(13)]
            self.assertEqual([i for i, p in enumerate(pixels) if p.r], [0, 5, 8, 12])
            self.assertEqual([i for i, p in enumerate(pixels) if not p.a], [6, 7])

    def test_group_remeasures_each_column(self):
        """分组测量两次，每次都保留各列独立的限宽"""
        grid = inflate('''<UniformGrid columns="2" inset="3">
            <Text lineHeight="font" for="item in items" id="item" size="28" sizeGroup="value"/>
        </UniformGrid>''', {"items": ["A", "B"]})
        with (
            patch.object(grid.children[0], "measure", wraps=grid.children[0].measure) as left,
            patch.object(grid.children[1], "measure", wraps=grid.children[1].measure) as right,
        ):
            grid.measure(111)
        self.assertEqual([call.args[0] for call in left.call_args_list], [50, 50])
        self.assertEqual([call.args[0] for call in right.call_args_list], [49, 49])
