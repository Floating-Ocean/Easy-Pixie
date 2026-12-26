"""不同字号和文字组件共用首行基线"""

import unittest
from unittest.mock import patch

import pixie

from easy_pixie import Box, Image, Row, Text, View, inflate
from easy_pixie.lines import Line
from easy_pixie.view import font_baseline


class BaselineTests(unittest.TestCase):
    """以实际绘制坐标验证首行对齐"""

    def test_fixed_baseline_after_shrink(self):
        """图片缩小后才获得宽度的大字参与最终基线计算。"""
        icon = Image(pixie.Image(160, 160), height="match_parent")
        large = Text("A", size=32, weight=1, line_height="font")
        small = Text("B", width=30, size=12, line_height="font")
        row = Row(icon, large, small, width=160, height=48, vertical_align="baseline")
        box = row.measure()
        self.assertEqual(box.baseline, large.measure(82).baseline)
        with patch.object(Line, "draw", autospec=True) as draw:
            box.draw(pixie.Image(160, 48))
        for call in draw.call_args_list:
            self.assertGreaterEqual(call.args[3], 0)
            self.assertEqual(call.args[3]+font_baseline(call.args[0].font), box.baseline)

    def test_draw_offset(self):
        """绘制偏移不参与相邻文字的基线计算。"""
        row = inflate("""<Row verticalAlign="baseline">
            <Text y="10">A</Text><Text>A</Text>
        </Row>""")
        with patch.object(Line, "draw", autospec=True) as draw:
            row.render()
        first, second = draw.call_args_list
        self.assertEqual(first.args[3] - second.args[3], 10)

    def test_bottom_stretch(self):
        """基线约束作用于内容，拉伸背景不越过行框。"""
        row = inflate("""<Row height="60" verticalAlign="baseline">
            <Text height="match_parent" verticalAlign="bottom" lineHeight="20"
                  background="#ff0000">A</Text>
            <Text lineHeight="20">A</Text>
        </Row>""")
        image = pixie.Image(100, 100)
        with patch.object(Line, "draw", autospec=True) as draw:
            row.measure().draw(image, 0, 40)
        first, second = draw.call_args_list
        self.assertEqual(first.args[3], second.args[3])
        self.assertFalse(image.get_color(1, 39).a)
        self.assertTrue(image.get_color(1, 99).a)

    def test_mixed_labels(self):
        """基线包含边距和字形顶部偏移，不改变折行间距"""
        row = inflate('''<Row verticalAlign="baseline" padding="5">
            <Text lineHeight="em" maxLines="1" inkAlign="top" autoSize="true" size="40" margin="3">ABC</Text>
            <Text lineHeight="font" size="16" padding="2">XYZ</Text>
            <Text size="18" lineHeight="36">A&#10;B</Text>
            <Spacer height="60"/>
        </Row>''')
        box = row.measure(500)
        with patch.object(Line, "draw", autospec=True) as draw:
            box.draw(pixie.Image(500, box.height))
        starts = [call.args[3] + font_baseline(call.args[0].font) for call in draw.call_args_list]
        self.assertEqual(starts, [box.baseline]*3 + [box.baseline + 36])
        self.assertGreaterEqual(box.height, starts[-1] + 5)

    def test_min_height_descent(self):
        """只有内容下方新增的空间能抵消下降部余量"""
        class LabelBox(View):
            """固定基线位置，避免依赖具体字体"""

            def content(self, horizontal, vertical):
                return Box(10, 10, lambda *_: None, baseline=8, extra_descent=4)

        for minimum, align, height in ((1, "top", 14), (12, "top", 14), (18, "top", 18),
                                       (12, "center", 15), (12, "bottom", 16)):
            label = LabelBox(min_height=minimum, vertical_align=align)
            self.assertEqual(Row(label, vertical_align="baseline").height, height)
        self.assertEqual(Row(LabelBox(height=10), vertical_align="baseline").height, 10)

    def test_native_color(self):
        """原生颜色在模板里可以直接绑定"""
        red = pixie.Color(1, 0, 0, 1)
        row = inflate('''<Row verticalAlign="baseline">
            <Text lineHeight="em" maxLines="1" size="32" color="@red">A</Text>
            <Text size="24" color="@red">B</Text>
        </Row>''', {"red": red})
        image = row.render()
        self.assertTrue(any(image.get_color(x, y).r for y in range(image.height)
                            for x in range(image.width)))

    def test_descenders_and_stretched_background(self):
        """下降部和拉伸背景均应位于行底以内"""
        row = inflate('''<Row verticalAlign="baseline">
            <Text lineHeight="em" maxLines="1" size="40">gj</Text>
            <Text lineHeight="em" maxLines="1" size="20" height="match_parent" background="#ff0000">qy</Text>
        </Row>''')
        box = row.measure()
        image = pixie.Image(box.width, box.height + 40)
        box.draw(image)
        self.assertGreater(box.height, 49)
        self.assertTrue(image.get_color(box.width-1, box.height-1).a)
        self.assertFalse(any(image.get_color(x, y).a for x in range(box.width)
                             for y in range(box.height, image.height)))
