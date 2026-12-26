"""文本容器的尺寸、对齐和换行测试"""

import unittest

import pixie

from easy_pixie import Text, StyledString, FontFamily, inflate


def ink(image):
    """读取实际绘制区域，右边和下边取开区间"""
    points = [(x, y) for y in range(image.height) for x in range(image.width)
              if image.get_color(x, y).a > 0.05]
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


class TestText(unittest.TestCase):
    """覆盖容器测量与实际绘制"""

    def test_text_entry_points(self):
        """两种 Python 输入与 XML 在反复测量时使用相同的字号与位置"""
        value = "李华 ABC 123"
        style = {"auto_size": True, "min_size": 12, "max_lines": 1, "line_height": "em"}
        views = (Text(value, **style), Text(StyledString(value, "M", 24), **style),
                 inflate('<Text autoSize="true" minSize="12" maxLines="1" '
                         'lineHeight="em">李华 ABC 123</Text>'))
        for width in (200, 60, 200):
            bounds = [ink(view.render(width)) for view in views]
            self.assertEqual(bounds, [bounds[0]] * 3)
            self.assertLessEqual(bounds[0][2], width)

    def test_shared_position(self):
        """子组件背景和内容一起偏移"""
        image = inflate('<Stack width="64" height="28">'
                        '<Spacer width="6" height="6" x="12" y="7" background="#ff0000"/>'
                        '</Stack>').render()
        self.assertEqual(ink(image), (12, 7, 18, 13))

    def test_gap_range(self):
        """空间不足时先缩短间距，保留最小值"""
        row = inflate('<Row gap="20" minGap="4"><Spacer width="10"/>'
                      '<Spacer width="10"/></Row>')
        self.assertEqual([row.measure(w).width for w in (60, 30, 20)], [40, 30, 24])

    def test_fractional_floor(self):
        """最后一个正权重项拿到剩余像素，即使末尾有零权重项。"""
        row = inflate("""<Row width="14" roundMode="floor">
            <Spacer weight="0.7" height="2" background="#ff0000"/>
            <Spacer width="2" height="2" background="#0000ff"/>
        </Row>""")
        image = row.render()
        self.assertEqual(image.get_color(11, 0).r, 1)
        self.assertEqual(image.get_color(13, 0).b, 1)

    def test_weighted_gap(self):
        """固定组件挤满空间时先收窄间距再分配余宽。"""
        row = inflate("""<Row gap="20" minGap="4" width="100">
            <Spacer width="85" height="10"/>
            <Spacer weight="1" height="match_parent" background="#ff0000"/>
        </Row>""")
        self.assertEqual(ink(row.render()), (89, 0, 100, 10))

    def test_removed_tags(self):
        """已合并的标签不再注册"""
        for tag in ("Label", "BlockText", "AnchoredLabel", "Panel", "FlexibleRow", "VerticalBar"):
            with self.assertRaisesRegex(ValueError, "未知组件 " + tag):
                inflate(f"<{tag}/>")

    def test_item_lines(self):
        """按条目整体换行，长名称缩略后仍显示后缀"""
        xml = '<Text id="items" size="24" separator=" · " lineHeight="32"/>'
        items = ["January", ("abcdefghij" * 5, " 42%")]
        view = inflate(xml, {"items": items})
        self.assertEqual(view.measure(148).height, 64)
        self.assertEqual(view.measure(2000).height, 32)
        self.assertEqual(inflate(xml, {"items": []}).measure().height, 0)
        rows = FontFamily().wrap_items(items, 148, 24, separator=" · ")
        self.assertTrue(rows[-1].endswith(" 42%"))
        self.assertIn("…", rows[-1])

    def test_suffix_at_rounding_boundary(self):
        """前缀与后缀分别取整会在部分宽度少算一个像素。"""
        fonts = FontFamily()
        suffix = " · 20"
        item = ("ABCDEFGHIJKLMNOPQRSTUVWXYZAB", suffix)
        for width in (454, 455, 456, 639, 716, 774):
            with self.subTest(width=width):
                rows = fonts.wrap_items([item], width, 36, "B")
                self.assertEqual(len(rows), 1)
                value = rows[0]
                self.assertTrue(value.endswith(suffix), value)
                self.assertLessEqual(fonts.layout(value, "B", 36).width, width)
        minimum = fonts.layout(suffix, "B", 36).width
        self.assertEqual(fonts.wrap_items([item], minimum, 36, "B"), [suffix])

    def test_fractional_label_limit(self):
        """相对宽度按可用空间计算"""
        xml = '<Text lineHeight="em" maxLines="1" size="24" maxWidth="25%">abcdefghijklmno</Text>'
        self.assertLessEqual(inflate(xml).measure(240).width, 60)

    def test_alignment(self):
        """同一个内容区域内分别检查三个方向的可见边界"""
        for align, vertical in (("left", "top"), ("center", "center"), ("right", "bottom")):
            for label in ("李华", "ÁÉ3", "35.29%"):
                with self.subTest(align=align, label=label):
                    image = pixie.Image(200, 110)
                    span = Text(StyledString(label, "M", 28), width=160, height=80,
                                padding=(8, 12, 14, 16), margin=(5, 9), align=align,
                                vertical_align=vertical)
                    self.assertEqual(span.draw(image, 3, 7), 97)
                    self.assertEqual((span.outer_width, span.outer_height), (178, 90))
                    x, y, right, bottom = ink(image)
                    actual = {"left": (x, y), "center": ((x+right)/2, (y+bottom)/2),
                              "right": (right, bottom)}[align]
                    expected = {"left": (28, 20), "center": (94, 49), "right": (160, 78)}
                    for a, b in zip(actual, expected[align]):
                        self.assertAlmostEqual(a, b, delta=1)

    def test_wrapping(self):
        """固定宽度扣除内边距后换行，不改变原文字样式"""
        text = StyledString("中文中文", "H", 28, line_multiplier=1.3, padding_bottom=7)
        before = text.max_width, text.height
        span = Text(text, width=68, padding=6, margin=(2, 3, 4, 5))
        line = Text(StyledString("中文", "H", 28))
        self.assertEqual(span.height, line.height + int(text.font.layout_bounds("A").y*1.3)+19)
        self.assertEqual((span.outer_width, span.outer_height), (76, span.height+6))
        self.assertEqual((text.max_width, text.height), before)

    def test_empty_and_narrow(self):
        """保留空行，单字比可用宽度大时也能结束分行"""
        blank = Text(StyledString("", "R", 24))
        self.assertEqual(blank.width, 0)
        self.assertEqual(Text(StyledString("\n", "R", 24)).height, 2*blank.height)
        text = StyledString("李华", "R", 24)
        self.assertGreater(Text(text, width=1).height, Text(text).height)
        self.assertEqual(Text(text, width=8, padding=4).height, 8)
