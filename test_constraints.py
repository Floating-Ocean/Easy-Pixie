"""文本约束与网格余数分配的回归测试"""

import unittest
from unittest.mock import patch

from easy_pixie import inflate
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
