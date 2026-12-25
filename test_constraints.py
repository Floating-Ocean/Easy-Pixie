"""文本约束与网格余数分配的回归测试"""

import unittest
from unittest.mock import patch

import pixie

from easy_pixie import FontFamily, Image, Label, Row, Spacer, StyledString, Text, draw_text, inflate
from easy_pixie.axes import AnchoredLabel
from easy_pixie.blocks import BlockText
from easy_pixie.lines import Line


class TestConstraints(unittest.TestCase):
    """检查实际绘制和两轮测量"""

    def test_zero_width(self):
        """零宽文字不占高度也不越过相邻列"""
        for maximum in ('', 'maxWidth="180"'):
            with self.subTest(maximum=maximum):
                row = inflate(f'''<Row width="120">
                    <Spacer width="60"/>
                    <BlockText weight="1" size="30" {maximum}>ABCDEFG</BlockText>
                    <Spacer width="60" height="48"/>
                </Row>''')
                with patch.object(Line, "draw") as draw:
                    image = row.render()
                draw.assert_not_called()
                self.assertEqual(image.height, 48)
        empty = inflate('<BlockText size="20" maxWidth="0">AB</BlockText>')
        self.assertEqual(empty.measure(80).height, 0)

    def test_narrow_column(self):
        """文字列无空间或不足一个字时均不能覆盖邻列"""
        for label in (Label("ABC", fit="wrap", size=30, weight=1),
                      AnchoredLabel("ABC", fit="wrap", size=30, weight=1),
                      Text(StyledString("ABC", "M", 30), weight=1),
                      BlockText("ABC", size=30, weight=1)):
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
                <Label weight="1" padding="2" margin="1" background="#ff0000">ABC</Label>
                <Spacer width="60" height="48" background="#00ff00"/>
            </Row>''')
            image = row.render()
            self.assertEqual(image.get_color(60+width, 1).g, 1)

    def test_empty_layers(self):
        """零宽面板和内容为空的图层不申请零尺寸图像"""
        view = inflate('''<Column width="120">
            <Row width="match_parent">
                <Spacer width="60"/>
                <Panel weight="1" height="30" fill="#000"/>
                <Spacer width="60" height="48"/>
            </Row>
            <Layer width="60"><Label if="@show">ABC</Label></Layer>
        </Column>''', {"show": False})
        self.assertEqual(view.render().height, 48)

    def test_empty_limits(self):
        """图片尊重非强制上限，文字兼顾显式最大宽度"""
        icon = Image(pixie.Image(20, 20))
        self.assertEqual(icon.measure(0).width, 0)
        self.assertEqual(icon.measure(height=0).height, 0)
        self.assertEqual(icon.measure().width, 20)
        self.assertEqual(AnchoredLabel("ABC", max_width=0).height, 0)
        for width in (0, 1, 12):
            text = StyledString("AVATAR" * 10, "M", 30, max_width=width)
            image = pixie.Image(80, 140)
            draw_text(image, text, 0, 0)
            self.assertFalse(any(image.get_color(x, y).a for y in range(image.height)
                                 for x in range(width, image.width)))

    def test_item_spacing(self):
        """条目列表和字符串遵循相同的显式行高"""
        for values in (["ABC"], ["ABC", "ABC"]):
            block = BlockText(values, size=30, line_multiplier=1.5)
            plain = BlockText("\n".join(values), size=30, line_multiplier=1.5)
            self.assertEqual(block.measure(100).height, plain.measure(100).height)

    def test_text_uses_tightest_limit(self):
        """内外限宽取较小值，并保留自然换行"""
        text = inflate('<BlockText size="20" maxWidth="80">ABCDEFG</BlockText>')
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
            <BlockText for="item in items" id="item" size="28" sizeGroup="value"/>
        </UniformGrid>''', {"items": ["A", "B"]})
        with (
            patch.object(grid.children[0], "measure", wraps=grid.children[0].measure) as left,
            patch.object(grid.children[1], "measure", wraps=grid.children[1].measure) as right,
        ):
            grid.measure(111)
        self.assertEqual([call.args[0] for call in left.call_args_list], [50, 50])
        self.assertEqual([call.args[0] for call in right.call_args_list], [49, 49])
