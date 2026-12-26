"""基础布局与 XML 的渲染回归"""

import os
import unittest
from collections import UserDict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from unittest.mock import Mock, patch

import pixie
from easy_pixie import (
    Art,
    Chart,
    Column,
    DataProvider,
    Divider,
    Flow,
    Grid,
    Image,
    Layout,
    Row,
    Shape,
    Spacer,
    Stack,
    StyledString,
    Text,
    View,
    Views,
    apply_tint,
    balanced_column_counts,
    inflate,
    template,
)
from easy_pixie.chart import _curve
from easy_pixie.lines import TextBlock, draw_block, fit, wrap_items

RED = "#ff0000"
BLUE = "#0000ff"


def pixels(image):
    """用可见像素比较两棵布局树"""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "image.png"
        image.write_file(str(path))
        return path.read_bytes()


class TestBinding(unittest.TestCase):
    """绑定数据与具名入口"""

    def test_shared_render_prepares_fresh_bindings(self):
        """只读数据每次重新绑定，准备资源时不改写原始字段"""
        views = Views('<View name="Example"><Spacer height="6" background="@ink"/></View>')
        fields = {"width": 17}
        calls = []

        def provide():
            calls.append("provide")
            return MappingProxyType(fields)

        class ExampleLayout(Layout):
            """动态宽度的单色块"""
            entry = "Example"
            width_key = "width"

            def prepare(self, data):
                calls.append("prepare")
                data["ink"] = "#ff0000"

        source = Mock(spec=DataProvider)
        source.provide.side_effect = provide
        view = ExampleLayout(views, source)
        with patch.object(view.views, "render", wraps=view.views.render) as draw:
            for width in (17, 39):
                fields["width"] = width
                image = view.render()
                self.assertEqual((image.width, image.height), (width, 6))
                self.assertEqual(image.get_color(0, 0).r, 1)
            self.assertEqual(draw.call_count, 2)
        self.assertEqual(calls, ["provide", "prepare"] * 2)
        self.assertNotIn("ink", fields)

    def test_layout_dimensions(self):
        """默认使用 XML 尺寸，显式指定的尺寸优先于绑定字段"""
        views = Views('<View name="Badge"><Spacer width="7" height="4"/></View>')

        class Badge(Layout):
            """由根组件决定默认尺寸"""
            entry = "Badge"

        source = Mock(spec=DataProvider)
        source.provide.return_value = {"width": 50, "rows": 9}
        layout = Badge(views, source)
        image = layout.render()
        self.assertEqual((image.width, image.height), (7, 4))
        layout.height_key = "rows"
        self.assertEqual(layout.render().height, 9)
        image = layout.render(width=10, height=8)
        self.assertEqual((image.width, image.height), (10, 8))

    def test_template_binding(self):
        """缓存的模板每次重新绑定组件、属性和动态子项"""
        xml = '<Row gap="@gap"><Badge id="tag"/><Slot id="rows"/></Row>'
        for gap, rows in ((1, [Spacer(width=3), Spacer(width=4)]), (2, Spacer(width=5))):
            data = {"gap": gap, "tag": 10, "rows": rows}
            view = inflate(xml, data, components={"Badge": lambda w: Spacer(width=w)})
            self.assertEqual(view.measure().width, 19 if gap == 1 else 17)

    def test_custom_component_arguments(self):
        """无内容时只传样式，显式文本和绑定值仍作为首个参数"""
        class Badge(Spacer):
            """沿用基类的纯样式构造函数"""

        components = {"Badge": Badge, "Tag": lambda value: Spacer(width=len(value))}
        xml = ('<Row><Badge width="5"/><Tag>abc</Tag><Tag id="value"/>'
               '<Tag text=""/><Text/></Row>')
        views = Views(f'<View name="Demo">{xml}</View>')
        data = {"value": "xy"}
        for view in (inflate(xml, data, components=components),
                     views.inflate("Demo", data, components=components)):
            self.assertEqual(view.measure().width, 10)

    def test_view_entries(self):
        """两个入口复用同一组件，按次绑定参数"""
        xml = """<Views>
            <View name="BoardView"><Row>
                <Group for="item in items">
                    <Spacer if="@item_index" width="2"/>
                    <Bar width="@item.width" color="@item.color"/>
                </Group>
            </Row></View>
            <View name="CardView"><Bar width="5" color="@accent"/></View>
            <Component name="Bar"><Spacer width="@width" height="4" background="@color"/></Component>
        </Views>"""
        with TemporaryDirectory() as folder:
            path = Path(folder) / "views.xml"
            path.write_text(xml, encoding="utf-8")
            views = Views.load(path)
        items = [{"width": 3, "color": RED}, {"width": 7, "color": BLUE}]
        image = views.render("BoardView", {"items": items})
        self.assertEqual(image.width, 12)
        self.assertEqual(image.get_color(4, 1).a, 0)
        self.assertEqual(image.get_color(5, 1).b, 1)
        self.assertEqual(views.render("CardView", {"accent": RED}).get_color(1, 1).r, 1)
        self.assertEqual(views.inflate("BoardView", {"items": []}).measure().width, 0)

    def test_mapping_bindings(self):
        """根作用域和循环项支持只读映射和自定义映射"""
        xml = '<Column><Text for="row in rows" id="row.title"/></Column>'
        expected = inflate(xml, {"rows": [{"title": "ABC"}]}).render()
        data = MappingProxyType({"rows": [UserDict(title="ABC")]})
        self.assertEqual(pixels(inflate(xml, data).render()), pixels(expected))

    def test_nested_scope(self):
        """循环变量不泄漏，隐藏分支不读取缺失属性"""
        xml = """<Column>
            <Row for="row in rows">
                <Spacer for="item in row" if="@item.show" width="@item.width" height="5"/>
            </Row>
            <Spacer if="!@visible" width="@item" height="2"/>
        </Column>"""
        rows = [[{"show": False}, {"show": True, "width": 7}], []]
        view = inflate(xml, {"rows": rows, "item": 9, "visible": False})
        self.assertEqual((view.measure().width, view.measure().height), (9, 7))

    def test_view_definition_errors(self):
        """拒绝重名或多根组件"""
        for content in ('<Component name="Row"><Text/></Component>',
                        '<Component name="A"><Text/><Row/></Component>',
                        '<Component name="A"><Row/></Component>' * 2):
            with self.assertRaises(ValueError):
                Views(f"<Views>{content}</Views>")


class TestLayout(unittest.TestCase):
    """检查父容器对子元素的约束和定位"""

    def test_curves_stay_ordered(self):
        """平滑曲线穿过原始数据点且不交叉、不越界"""
        def sample(values):
            with patch("easy_pixie.chart.pixie.Path") as path:
                _curve(list(enumerate(values)), True)
                calls = path.return_value.line_to.call_args_list
                return [values[0], *(call.args[1] for call in calls)]

        totals = [0, 10, 11, 20, 11, 0, 0, 6]
        passed = [0, 1, 11, 11, 9, 0, 0, 6]
        upper, lower = sample(totals), sample(passed)
        self.assertEqual(upper[::16], totals)
        self.assertEqual(lower[::16], passed)
        for i, (a, b) in enumerate(zip(upper, lower, strict=True)):
            self.assertLessEqual(b, a)
            for series, value in ((totals, a), (passed, b)):
                ends = series[i // 16 : i // 16 + 2]
                self.assertTrue(min(ends) <= value <= max(ends))

    def test_label_and_art(self):
        """文字换行撑高同行的自定义图形"""
        bounds = []
        xml = """<Row gap="4">
            <Art id="mark" width="9" height="match_parent"/>
            <Text id="body" lineHeight="32" weight="1"/>
        </Row>"""
        data = {"mark": lambda _, *box: bounds.append(box), "body": "甲\n乙\n丙"}
        image = inflate(xml, data).render(160)
        self.assertEqual(image.height, 96)
        self.assertEqual(bounds, [(0, 0, 9, 96)])
        self.assertEqual(Text("甲\n乙", line_height=30).measure().height, 60)

    def test_empty_chart(self):
        """空序列可指定提示语或禁用提示"""
        data = {"count": [0]}
        chart = inflate('<Chart id="stats" emptyText="No data" legend="false"/>',
                        {"stats": data})
        image = pixels(chart.render())
        self.assertEqual(image, pixels(Chart(data, empty_text="No data", legend=False).render()))
        self.assertNotEqual(image, pixels(Chart(data, legend=False).render()))
        blank = Chart(data, empty_text="", legend=False).render()
        self.assertEqual(pixels(blank), pixels(pixie.Image(blank.width, blank.height)))

    def test_size_group(self):
        """同组按实测宽度统一字号，支持嵌套容器且不修改原组件"""
        xml = """<UniformGrid columns="2">
            <Column><Spacer/><Stack><Text lineHeight="font" size="30" minSize="10" sizeGroup="score">A</Text></Stack></Column>
            <Text lineHeight="font" size="30" minSize="10" sizeGroup="score">123456</Text>
        </UniformGrid>"""
        grid = inflate(xml)
        narrow = grid.measure(130).height
        self.assertLess(narrow, inflate(xml.replace('sizeGroup="score"', '')).measure(130).height)
        self.assertEqual(grid.measure(640).height, inflate(xml).measure(640).height)
        self.assertEqual(grid.measure(130).height, narrow)

    def test_text_breaks(self):
        """多行文本与文字块都避免句末标点单独放在下一行"""
        text = StyledString("中文。", "M", 24)
        width = int(text.font.layout_bounds("中文").x)
        block = TextBlock(text.content, "M", 24, max_width=width)
        self.assertEqual(block.content, "中\n文。")
        explicit = Text(StyledString(block.content, "M", 24)).render(width)
        self.assertEqual(pixels(Text(text).render(width)), pixels(explicit))

    def test_equal_columns(self):
        """等宽列分摊余数，最小高度不截断内容"""
        row = Row(Spacer(height=12), Spacer(height=18), equal=True, gap=4)
        self.assertEqual(row.measure(105).width, 105)
        image = Row(Spacer(height=2, background=RED), Spacer(height=2, background=BLUE),
                    equal=True).render(11)
        self.assertEqual(image.get_color(5, 0).r, 1)
        self.assertEqual(image.get_color(10, 0).b, 1)
        self.assertEqual(Column(row, min_height=30).measure(105).height, 30)
        self.assertEqual(Column(row, min_height=10).measure(105).height, 18)

    def test_floor_columns(self):
        """严格等宽保留尾部余数，权重布局按累计宽度向下取整"""
        cells = (Spacer(height=2, background=RED), Spacer(height=2, background=BLUE))
        image = Row(*cells, equal=True, round_mode="floor").render(11)
        self.assertEqual(image.get_color(5, 0).b, 1)
        self.assertEqual(image.get_color(10, 0).a, 0)
        image = Row(Spacer(weight=2, height=2, background=RED),
                    Spacer(weight=3, height=2, background=BLUE), round_mode="floor").render(12)
        self.assertEqual(image.get_color(4, 0).b, 1)
        self.assertEqual(image.get_color(11, 0).b, 1)

    def test_format_and_shrink(self):
        """格式化后缩放，重复测量不改变原始字号"""
        label = Text(0.3529, size=50, auto_size=True, max_lines=1, line_height="em", format=".2%")
        self.assertEqual(label.value, "35.29%")
        expected = pixels(label.render(240))
        label.render(70)
        self.assertEqual(pixels(label.render(240)), expected)
        self.assertEqual(fit(StyledString("", "M", 36).font, "12345", 60,
                             number=True).text, "12345")

    def test_fixed_lines(self):
        """定高文字的断行、绘制和高度保持一致"""
        block = TextBlock("甲\n乙\n丙", "M", 25, max_lines=2, padding_bottom=6)
        self.assertEqual(block.content, "甲\n乙")
        self.assertEqual(block.height, 2 * block.line_height + 6)
        self.assertEqual(draw_block(pixie.Image(200, 150), block, 0, 5), block.height + 5)
        self.assertEqual(wrap_items(block.font, ["甲", "乙"], 30), ["甲", "乙"])

    def test_view_interface(self):
        """所有内置组件共享绘制入口"""
        for cls in (Art, Chart, Column, Divider, Flow, Grid, Image, Shape,
                    Row, Spacer, Stack, Text):
            self.assertTrue(issubclass(cls, View))

    def test_weight(self):
        """固定尺寸和间距优先，尾数不丢失"""
        row = Row(Spacer(width=10),
                  Spacer(weight=1, height="match_parent", background=RED),
                  Spacer(weight=2, height="match_parent", background=BLUE),
                  width=100, height=12, gap=3)
        image = row.render()
        self.assertEqual(image.get_color(12, 4).a, 0)
        self.assertEqual(image.get_color(13, 4).r, 1)
        self.assertEqual(image.get_color(40, 4).r, 1)
        self.assertEqual(image.get_color(44, 4).b, 1)
        self.assertEqual(image.get_color(99, 4).b, 1)

    def test_column(self):
        """纵向权重、分隔线与居中"""
        view = Column(Spacer(width=6, weight=1, background=RED), Divider(BLUE, 2),
                      Spacer(height=5), width=30, height=27, align="center")
        image = view.render()
        self.assertEqual(image.get_color(11, 19).a, 0)
        self.assertEqual(image.get_color(12, 19).r, 1)
        self.assertEqual(image.get_color(29, 21).b, 1)
        self.assertEqual(image.get_color(0, 22).a, 0)

    def test_grid_flow(self):
        """不完整末行、等宽分列与窄屏折行"""
        children = [Spacer(width=12, height=8, background=RED) for _ in range(3)]
        grid = Grid(*children, width=31, columns=2, gap=2).render()
        self.assertEqual(grid.height, 18)
        self.assertEqual(grid.get_color(30, 1).r, 1)
        self.assertEqual(grid.get_color(30, 17).a, 0)
        flow = Flow(*children, gap=2, align="right")
        self.assertEqual(flow.render(25).height, 28)
        self.assertEqual(flow.render(26).height, 18)
        self.assertEqual(flow.render(26).get_color(0, 17).a, 0)
        self.assertEqual(flow.render(40).height, 8)

    def test_stack_and_image(self):
        """图片缩放、居中与叠放顺序"""
        src = pixie.Image(8, 4)
        src.fill(pixie.parse_color(RED))
        stack = Stack(Image(src, fit="cover", width=20, height=20),
                      Spacer(width=4, height=4, background=BLUE),
                      align="center", vertical_align="center")
        result = stack.render()
        self.assertEqual(result.get_color(10, 10).b, 1)
        self.assertEqual(result.get_color(1, 1).r, 1)
        self.assertEqual(Image(src, width=20).height, 10)
        with patch("easy_pixie.view.apply_tint", wraps=apply_tint) as tint:
            icon = Image(src, fit="fill", tint=BLUE).render(5, 5)
            scaled = tint.call_args.args[0]
            self.assertEqual((scaled.width, scaled.height), (5, 5))
            self.assertEqual(icon.get_color(2, 2).b, 1)
            self.assertEqual(src.get_color(2, 2).r, 1)

    def test_xml_matches_python(self):
        """绑定时不把用户名当作 XML，宽度不足时只省略中间一列"""
        name = "<李华 & Li Hua>" * 4
        xml = """<Row gap="6" height="40" verticalAlign="center">
            <Text size="20">01</Text>
            <Text size="20" id="name" weight="1" overflow="ellipsis"/>
            <Text size="20">98</Text>
        </Row>"""
        view = Row(Text(StyledString("01", "M", 20)),
                   Text(StyledString(name, "M", 20), weight=1, overflow="ellipsis"),
                   Text(StyledString("98", "M", 20)), gap=6, height=40, vertical_align="center")
        for width in (70, 180, 320):
            actual = inflate(xml, {"name": name}).render(width)
            self.assertEqual(pixels(actual), pixels(view.render(width)))

    def test_shape_layers_and_bindings(self):
        """图元使用局部坐标，分数随绑定更新，图层顺序和透明度生效"""
        xml = """<Shape width="40" height="20" margin="4 0 0 5">
            <Rect color="#ff000080" fraction="@value"/>
            <Circle x="6" y="5" radius="3" color="#0000ff"/>
            <Path d="M25 2h10v10h-10Z" color="#00ff00"/>
        </Shape>"""
        image = inflate(xml, {"value": 0.5}).render()
        self.assertEqual(image.get_color(0, 0).a, 0)
        self.assertAlmostEqual(image.get_color(6, 8).a, 128/255)
        self.assertEqual(image.get_color(11, 9).b, 1)
        self.assertEqual(image.get_color(34, 10).g, 1)
        self.assertEqual(image.get_color(31, 20).a, 0)
        self.assertEqual(inflate(xml, {"value": 0}).render().get_color(6, 8).a, 0)

    def test_shape_scale_and_ticks(self):
        """设计画布内的径向刻度随整个图形缩放"""
        xml = """<Shape width="80" height="80" viewBox="40 40">
            <Rays center="20 20" radii="5 15" start="0" step="90"
                  count="4" color="#ffffff" strokeWidth="4"/>
        </Shape>"""
        image = inflate(xml).render()
        self.assertEqual(image.get_color(40, 40).a, 0)
        for point in ((40, 20), (60, 40), (40, 60), (20, 40)):
            self.assertGreater(image.get_color(*point).a, 0.9)
        with self.assertRaises(ValueError):
            inflate('<Shape><Spacer/></Shape>')
        with self.assertRaises(ValueError):
            inflate('<Row><Rect color="#ffffff"/></Row>')

    def test_balanced_columns(self):
        """连续项目保序，布局计算包含间距和空栏"""
        self.assertEqual(balanced_column_counts([], 5, 3), [0, 0, 0])
        self.assertEqual(balanced_column_counts([5, 1, 3], 1, 2), [1, 2])
        self.assertEqual(balanced_column_counts([5, 0, 0], 0, 3), [3, 0, 0])
        self.assertEqual(balanced_column_counts([1, 1, 1], 1, 2), [1, 2])

    def test_chart_native_colors(self):
        """渐变、实线和柱形接受相同的原生颜色和字符串"""
        def render(color, **options):
            chart = Chart({"A": [1, 3, 2]}, colors=[color], **options)
            return pixels(chart.render(200, 120))

        for options in ({}, {"area": False}, {"kind": "bar"}):
            self.assertEqual(render(RED, **options), render(pixie.parse_color(RED), **options))
        self.assertNotEqual(render(RED), render(RED, area=False))
        transparent = pixie.Color(1, 0, 0, 0)
        self.assertEqual(render(transparent), render(transparent, area=False))

    def test_chart(self):
        """折线、渐变与柱状共用数据，覆盖混合数值、单点与全零"""
        expected = pixels(Chart({"A": [1, 2]}).render())
        for values in ([Decimal("1"), Decimal("2")], [Decimal("1"), 2.0]):
            self.assertEqual(pixels(Chart({"A": values}).render()), expected)

        data = {"提交": [1, 5, 2], "通过": [0, 4, 1]}
        view = inflate('<Chart id="hourly" labels="00 12 23"/>', {"hourly": data})
        image = view.render(200, 120)
        def render(**options):
            return pixels(Chart(data, labels=["00", "12", "23"], **options).render(200, 120))

        self.assertEqual(pixels(image), render())
        self.assertNotEqual(pixels(image), render(smooth=False))
        self.assertNotEqual(pixels(image), render(kind="bar"))
        for values in ([], [0, 0], [5]):
            self.assertEqual(Chart({"提交": values}).render(160).width, 160)
        with self.assertRaises(ValueError):
            Chart({"提交": [1], "通过": [0, 1]})
        with self.assertRaises(ValueError):
            Chart({"提交": [-2]})


class TestTemplateResources(unittest.TestCase):
    """共享组件、局部资源与输出边框"""

    def test_root_conditions(self):
        """独立和具名入口都需要单个无条件根组件"""
        for attr in ('if="@show"', 'for="item in items"'):
            xml = f'<Spacer {attr}/>'
            with self.assertRaisesRegex(ValueError, "组件内部"):
                inflate(xml)
            with self.assertRaisesRegex(ValueError, "组件内部"):
                Views(f'<View name="Demo">{xml}</View>')

    def test_relative_template(self):
        """同名相对路径在不同工作目录下指向不同模板。"""
        self.addCleanup(template.cache_clear)
        original = Path.cwd()
        for width in (3, 7):
            with TemporaryDirectory() as directory:
                try:
                    os.chdir(directory)
                    xml = f'<View name="Demo"><Spacer width="{width}"/></View>'
                    Path("team.xml").write_text(xml, encoding="utf-8")
                    self.assertEqual(template("team.xml").render("Demo", {}).width, width)
                finally:
                    os.chdir(original)

    def test_refresh_import(self):
        """清除模板缓存后重新读取主文件及导入组件"""
        self.addCleanup(template.cache_clear)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "views.xml"
            part = path.with_name("part.xml")
            path.write_text('<Views><Import name="Badge" src="part.xml"/>'
                            '<View name="Demo"><Badge/></View></Views>', encoding="utf-8")
            part.write_text('<Spacer width="3"/>', encoding="utf-8")
            first = template(path)
            self.assertEqual(first.render("Demo", {}).width, 3)
            part.write_text('<Spacer width="7"/>', encoding="utf-8")
            self.assertIs(template(path), first)
            template.cache_clear()
            self.assertEqual(template(path).render("Demo", {}).width, 7)

    def test_imported_component(self):
        """导入文件的组件只接收显式参数"""
        with TemporaryDirectory() as folder:
            root = Path(folder)
            rule = '<Divider color="@ink" thickness="2"/>'
            (root / "rule.xml").write_text(rule, encoding="utf-8")
            path = root / "demo.xml"
            path.write_text("""<Views>
                <Resources><Color name="accent" value="#ff0000"/></Resources>
                <Import name="Rule" src="rule.xml"/>
                <Frame padding="2" top="1" color="@color.accent"/>
                <Component name="Demo">
                    <Column>
                        <Group for="row in rows">
                            <Spacer height="3"/>
                            <Rule ink="@color.accent" if="!@row_last"/>
                        </Group>
                    </Column>
                </Component>
            </Views>""", encoding="utf-8")
            views = Views.load(path)
        image = views.render("Demo", {"rows": iter([1, 2])}, width=10)
        self.assertEqual((image.width, image.height), (14, 13))
        self.assertEqual(image.get_color(2, 2).r, 1)
        self.assertEqual(image.get_color(2, 6).r, 1)
        self.assertEqual(image.get_color(2, 9).a, 0)
        self.assertEqual(views.render("Demo", {"rows": [1]}, width=10).height, 8)

    def test_duplicate_resources(self):
        """重复的静态资源在编译期报错"""
        with self.assertRaises(ValueError):
            Views("""<Views><Resources>
                <Color name="ink" value="#000"/><Color name="ink" value="#fff"/>
            </Resources></Views>""")

    def test_import_font_scope(self):
        """共享组件使用调用主题的字体，局部字体优先"""
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "label.xml").write_text('<Text fontWeight="B">A</Text>', encoding="utf-8")
            xml = """<Views>
                <Resources><Font weights="B H" src="heavy.ttf"/></Resources>
                <Import name="Item" src="label.xml"/>
                <Component name="Custom"><Text fontWeight="B" customFontPath="local.ttf"/></Component>
            </Views>"""
            first = Views(xml, directory=root)
            other = Views(xml.replace("heavy.ttf", "other.ttf"), directory=root)
            self.assertIsNone(first.fonts.path("M"))
            for theme, file in [(first, "heavy.ttf"), (other, "other.ttf")]:
                item = theme.inflate("Item", {})
                self.assertEqual(item.options["custom_font_path"], str((root/file).resolve()))
            custom = first.inflate("Custom", {})
            self.assertEqual(custom.options["custom_font_path"], "local.ttf")

    def test_relative_rect(self):
        """居中坐标和百分比尺寸使用局部画布"""
        mark = inflate('''<Shape>
            <Rect centerX="25%" width="4" y="25%" height="50%" color="#ffffff"/>
        </Shape>''')
        for size in (40, 80):
            image = mark.render(size, size)
            x = size // 4
            self.assertEqual(image.get_color(x - 2, x).a, 1)
            self.assertEqual(image.get_color(x + 2, x).a, 0)
            self.assertEqual(image.get_color(x, x * 3).a, 0)

    def test_view_roots(self):
        """同一份单视图定义可以独立加载，也可以放进视图集合"""
        item = '<View name="Badge"><Spacer width="20" height="8"/></View>'
        for source in (item, f"<Views>{item}</Views>"):
            image = Views(source).render("Badge", {})
            self.assertEqual((image.width, image.height), (20, 8))
