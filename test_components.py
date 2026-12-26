"""检查 XML 的默认组件注册和实际绘制结果"""

import unittest

import pixie

from easy_pixie import inflate


class TestComponents(unittest.TestCase):
    """检查静态组件、比例坐标和分栏"""

    def test_layer_background(self):
        """内边距与图层内容共享一层半透明圆角背景，子项仍裁剪"""
        image = inflate("""
            <Layer width="24" height="24" padding="4" radius="8" background="#ff000080">
                <Spacer width="32" height="4" background="#0000ff"/>
            </Layer>""").render()
        self.assertEqual(image.get_color(0, 0).a, 0)
        for x, y in ((2, 12), (12, 12), (21, 6)):
            self.assertAlmostEqual(image.get_color(x, y).a, 0.5, delta=0.01)
        self.assertEqual(image.get_color(19, 6).b, 1)

    def test_divider_background(self):
        """分隔线允许显式背景覆盖默认颜色"""
        image = inflate('<Divider width="8" background="#ff0000"/>').render()
        self.assertEqual(image.get_color(4, 0).g, 0)

    def test_marker_layer(self):
        """相对位置只在局部图层内生效，图层边界裁剪越界的图形"""
        image = inflate("""
            <Stack width="40" height="24">
                <Layer width="20" height="20" margin="2 0 0 3">
                    <Marker color="#ff0000" xFraction="0.5" yFraction="0.5"
                            start="0" fraction="0.5" strokeWidth="4"/>
                    <Marker color="#00ff00" dot="4" x="20" y="10"/>
                    <Marker color="#0000ff" y="12">0 0 6 0 6 6 0 6</Marker>
                    <Marker color="#ff0000" strokeWidth="2">7 18 11 18 12 18 16 18</Marker>
                </Layer>
            </Stack>""").render()
        self.assertEqual(image.get_color(13, 5).r, 1)
        self.assertEqual(image.get_color(13, 10).a, 0)
        self.assertEqual(image.get_color(22, 12).g, 1)
        self.assertEqual(image.get_color(24, 12).a, 0)
        self.assertEqual(image.get_color(6, 16).b, 1)
        self.assertEqual(image.get_color(16, 20).r, 1)

    def test_anchored_label(self):
        """按行高折行，空白归一化保留原有行数"""
        view = inflate("""
            <Text size="16" lineHeight="22"
                           id="text" width="200" xFraction="0.5" align="center"/>
        """, {"text": "a   b\nc"})
        image = view.render()
        self.assertEqual(image.height, 44)
        for y in (0, 22):
            self.assertTrue(any(image.get_color(x, j).a for x in range(80, 120)
                                for j in range(y, y + 22)))

    def test_bar_height_bounds(self):
        """最小高度和覆盖色块都不能侵入上一行"""
        xml = """<Column width="20">
            <Spacer height="8"/>
            <Bars id="data" height="4" minimum="6" colors="#ff0000 #0000ff"/>
        </Column>"""
        for fraction in (0, 0.5, 1.5):
            image = inflate(xml, {"data": [(1, fraction)]}).render()
            self.assertEqual(image.get_color(10, 7).a, 0)
            self.assertEqual(image.get_color(10, 8).a, 1)
        image = inflate(xml.replace('minimum="6"', 'minimum="2"'),
                        {"data": [(10, 0), (1, 0)]}).render()
        self.assertEqual(image.get_color(15, 9).a, 0)
        self.assertEqual(image.get_color(15, 10).r, 1)

    def test_empty_layer_clips(self):
        """零高图层也不能在相邻行绘制。"""
        image = inflate("""<Column width="20">
            <Spacer height="10"/>
            <Layer width="20"><Marker dot="4" color="#ff0000" x="5"/></Layer>
            <Spacer height="10"/>
        </Column>""").render()
        self.assertEqual(image.height, 20)
        self.assertEqual(image.get_color(5, 10).a, 0)

    def test_bars_iterator(self):
        """一次性数据源在拉伸复测时仍可用。"""
        row = inflate("""<Row width="40">
            <Bars id="v" width="20" height="match_parent" colors="#ff0000 #0000ff"/>
            <Spacer height="20"/>
        </Row>""", {"v": iter([(1, 0.5)])})
        for _ in range(2):
            self.assertTrue(row.render().get_color(5, 5).r)

    def test_bars_snapshot(self):
        """复用测量盒时不读取已变更的数据。"""
        values = [[1, 0]]
        view = inflate('<Bars id="v" width="20" height="20" colors="#ff0000 #0000ff"/>',
                       {"v": values})
        box = view.measure()
        values[0][1] = 1
        values.append([1, 0])
        image = pixie.Image(40, 20)
        box.draw(image)
        self.assertEqual(image.get_color(5, 5).r, 1)
        self.assertEqual(image.get_color(30, 5).a, 0)

    def test_bars(self):
        """覆盖以单列高度为基准，空列不绘制"""
        image = inflate("""
            <Row>
                <Bars id="points" width="40" height="20" colors="#ff0000 #0000ff"/>
                <Shape width="10" height="20">
                    <Rect vertical="true" fraction="@fraction" base="4" color="#00ff00"/>
                </Shape>
            </Row>""", {"points": [(10, 0.5), (0, 0)], "fraction": 0.5}).render()
        self.assertEqual(image.get_color(10, 4).r, 1)
        self.assertEqual(image.get_color(10, 14).b, 1)
        self.assertEqual(image.get_color(30, 14).a, 0)
        self.assertEqual(image.get_color(45, 7).a, 0)
        self.assertEqual(image.get_color(45, 8).g, 1)

    def test_columns(self):
        """等高时两栏平分内容，间距由剩余宽度决定"""
        image = inflate("""
            <BalancedColumns columns="2" columnWidth="24" columnGap="2">
                <Column background="#ff0000" width="24" height="12"/>
                <Row gap="10" minGap="0">
                    <Spacer width="10" height="12"/>
                    <Spacer width="10" height="12" background="#0000ff"/>
                </Row>
            </BalancedColumns>""").render()
        self.assertEqual(image.height, 12)
        self.assertEqual(image.get_color(4, 6).r, 1)
        self.assertEqual(image.get_color(40, 6).b, 1)

    def test_uniform_grid(self):
        """等宽网格中的长短标签在同行显示"""
        image = inflate("""
            <UniformGrid width="120" columns="2" gap="4" fill="#ff0000">
                <Column for="item in items">
                    <Text lineHeight="font" id="item" size="24" minSize="10"/>
                </Column>
            </UniformGrid>""", {"items": ["ab", "123456"]}).render()
        self.assertEqual(image.width, 120)
        self.assertGreater(image.height, 0)
        self.assertEqual(image.get_color(60, 1).a, 0)

    def test_progress_colors(self):
        """同样长度与透明度的条形也能独立配色"""
        image = inflate("""
            <ProgressGrid columns="1" columnWidth="60" columnGap="0" barHeight="8"
                          barTop="0" barMin="10" barMax="30" dashLength="3" dashGap="1">
                <ProgressRow for="color in colors" fraction="1" colors="@color">
                    <Spacer/><Spacer/><Spacer height="10"/>
                </ProgressRow>
            </ProgressGrid>""", {"colors": [["#ff0000"] * 3, ["#0000ff"] * 3]}).render()
        self.assertEqual(image.get_color(12, 4).r, 1)
        self.assertEqual(image.get_color(12, 14).b, 1)

    def test_uniform_grid_mixed_cells(self):
        """独立标签、普通容器和空容器均按单元格布局"""
        image = inflate("""
            <UniformGrid columns="2" gap="4" inset="2">
                <Text lineHeight="em" maxLines="1" size="12">A</Text>
                <Column><Spacer width="30" height="16" background="#ff0000"/></Column>
                <Column/>
            </UniformGrid>""").render()
        self.assertEqual((image.width, image.height), (72, 36))
        self.assertTrue(any(image.get_color(x, y).a for x in range(34) for y in range(16)))
        self.assertEqual(image.get_color(40, 8).r, 1)

    def test_progress_optional_slots(self):
        """条尾数值始终在右侧，省略前缀时名称从左侧开始"""
        image = inflate("""
            <ProgressGrid columns="1" columnWidth="60" columnGap="0" barHeight="6"
                          barTop="6" barMin="10" barMax="30" dashLength="10" dashGap="6">
                <ProgressRow fraction="1" colors="#ff0000 #ff0000 #ff0000" dashed="false">
                    <Spacer width="6" height="12" background="#0000ff"/>
                </ProgressRow>
                <ProgressRow fraction="1" colors="#ff0000 #ff0000 #ff0000" dashed="true">
                    <Spacer width="6" height="4" background="#00ff00"/>
                    <Spacer width="6" height="12" background="#0000ff"/>
                </ProgressRow>
            </ProgressGrid>""").render()
        self.assertEqual(image.get_color(32, 2).b, 1)
        self.assertEqual(image.get_color(32, 14).b, 1)
        self.assertEqual(image.get_color(2, 14).g, 1)
        self.assertEqual(image.get_color(9, 9).r, 1)
        self.assertEqual(image.get_color(9, 21).a, 0)

    def test_progress_invalid_slots(self):
        """在构建阶段指出缺失数值或子组件过多"""
        for count in (0, 4):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "ProgressRow"):
                inflate(f"""
                    <ProgressRow fraction="1" colors="#ff0000 #ff0000 #ff0000">
                        {'<Spacer/>' * count}
                    </ProgressRow>""")
