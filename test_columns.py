"""固定列宽容器的间距、跨栏和可用空间"""

import unittest

import pixie

from easy_pixie import inflate
from easy_pixie.blocks import BalancedColumns


def progress(columns, tail=6, colors=("#ff0000",)*3):
    """列内用背景色标出名称和尾部数值占用的空间"""
    return inflate(f"""
        <ProgressGrid columns="{columns}" columnWidth="40" columnGap="10" gap="4"
                      barHeight="4" barTop="8" barMin="2" barMax="18" dashLength="4" dashGap="3">
            <ProgressRow for="i in rows" fraction="1" colors="@colors">
                <Spacer width="match_parent" height="8" background="#00ff00"/>
                <Spacer width="{tail}" height="12" background="#0000ff"/>
            </ProgressRow>
        </ProgressGrid>""", {"rows": range(columns), "colors": colors})


class TestColumns(unittest.TestCase):
    """栏间距只存在于相邻两栏之间"""

    def test_span(self):
        """多出一像素也要跨栏，跨栏前后的区块独立均衡"""
        image = inflate("""
            <BalancedColumns columns="2" columnWidth="40" columnGap="10" gap="3">
                <Spacer width="40" height="8"/>
                <Spacer width="41" height="8" background="#ff0000"/>
                <Spacer width="40" height="8"/>
                <Spacer width="40" height="8" background="#00ff00"/>
            </BalancedColumns>""").render()
        self.assertEqual((image.width, image.height), (90, 30))
        self.assertEqual(image.get_color(40, 11).r, 1)
        self.assertEqual(image.get_color(89, 22).g, 1)

    def test_nested_progress_grid(self):
        """单栏恰好容纳一组，双栏占据整行，前后两组各自平分"""
        layout = BalancedColumns(progress(1), progress(1), progress(2), progress(1), progress(1),
                                 columns=2, column_width=40, column_gap=10, gap=2)
        image = layout.render()
        self.assertEqual((image.width, image.height), (90, 40))
        for y in (0, 14, 28):
            self.assertEqual(image.get_color(39, y).b, 1)
            self.assertEqual(image.get_color(40, y).a, 0)
            self.assertEqual(image.get_color(89, y).b, 1)

    def test_name_width(self):
        """单栏和多栏都有 30 像素名称、4 像素空白和 6 像素尾部"""
        for columns in (1, 2, 3):
            image = progress(columns).render()
            self.assertEqual(image.width, 40*columns+10*(columns-1))
            for left in range(0, image.width, 50):
                self.assertEqual(image.get_color(left+29, 0).g, 1)
                self.assertEqual(image.get_color(left+30, 0).a, 0)
                self.assertEqual(image.get_color(left+34, 0).b, 1)
                self.assertEqual(image.get_color(left+39, 0).b, 1)

    def test_no_space_for_bars(self):
        """尾部占满列宽时不画进度条或挤出尾部"""
        image = progress(2, tail=40).render()
        self.assertEqual(image.get_color(0, 10).b, 1)
        self.assertEqual(image.get_color(40, 10).a, 0)

    def test_native_colors(self):
        """原生颜色和字符串使用同一套进度条缓存"""
        image = progress(2, colors=[pixie.Color(1, 0, 0, 1)]*3).render()
        for x in (9, 59):
            self.assertEqual(image.get_color(x, 10).r, 1)
