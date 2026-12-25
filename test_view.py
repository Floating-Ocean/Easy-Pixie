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

    def test_item_lines(self):
        """按条目整体换行，长名称缩略后仍显示后缀"""
        xml = '<Label id="items" fit="items" size="24" separator=" · " lineHeight="32"/>'
        items = ["January", ("abcdefghij" * 5, " 42%")]
        view = inflate(xml, {"items": items})
        self.assertEqual(view.measure(148).height, 64)
        self.assertEqual(view.measure(2000).height, 32)
        self.assertEqual(inflate(xml, {"items": []}).measure().height, 0)
        rows = FontFamily().wrap_items(items, 148, 24, separator=" · ")
        self.assertTrue(rows[-1].endswith(" 42%"))
        self.assertIn("…", rows[-1])

    def test_fractional_label_limit(self):
        """相对宽度按可用空间计算"""
        xml = '<AnchoredLabel size="24" maxWidth="25%">abcdefghijklmno</AnchoredLabel>'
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
        with self.assertRaises(ValueError):
            Text(text, width=8, padding=4)
