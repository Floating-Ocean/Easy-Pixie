"""组件扩展、参数转发与模板资源的约定"""

import unittest
from operator import setitem
from pathlib import Path
from typing import ClassVar

from easy_pixie import Chart, Rect, Row, Shape, Spacer, Stack, Text, Views, inflate


class TestXmlComponents(unittest.TestCase):
    """自定义组件与内置组件共用绑定入口"""

    def test_container_subclasses(self):
        """容器可继承子项展开和通用样式，并独立定义属性"""
        class Overlay(Stack):
            """叠放一组内容"""

        class Ribbon(Row):
            """size 是预设名称，indent 是像素值"""
            xml_attributes: ClassVar = {"indent": int}

            def __init__(self, *items, size, indent, **style):
                super().__init__(Spacer(width=indent), *items, **style)
                self.size = size

        xml = """<Overlay><Ribbon indent="2" size="small" equal="false" gap="3" padding="0 4">
            <Spacer for="n in widths" width="@n"/>
        </Ribbon></Overlay>"""
        components = {"Overlay": Overlay, "Ribbon": Ribbon}
        overlay = inflate(xml, {"widths": [5, 7]}, components=components)
        row, = overlay.children
        self.assertEqual(row.size, "small")
        self.assertFalse(row.equal)
        self.assertEqual(overlay.measure().width, 2 + 5 + 7 + 2 * 3 + 2 * 4)

    def test_fonts_and_empty_text(self):
        """文字和图表子类继承模板字体，空文字沿用默认值"""
        class Title(Text):
            """复用主题字体的标题"""

        class Plot(Chart):
            """复用主题字体的图表"""

        views = Views("""<Views>
            <Resources><Font weights="M" src="medium.ttf"/></Resources>
            <View name="Example"><Row><Title/><Plot id="series" legend="false"/></Row></View>
        </Views>""")
        row = views.inflate("Example", {"series": {"x": [1]}},
                            components={"Title": Title, "Plot": Plot})
        title, plot = row.children
        self.assertEqual(title.value, "")
        self.assertEqual(title.options["custom_font_path"], str(Path("medium.ttf").resolve()))
        self.assertIs(plot.family, views.fonts)
        self.assertFalse(plot.chart.legend)

    def test_forwarded_literals_and_bound_values(self):
        """同一个 XML 参数按最终用途解析，绑定的 Python 对象保持原值"""
        class Tag(Spacer):
            """自定义属性支持转换函数"""
            xml_attributes: ClassVar = {"tag_value": int}

            def __init__(self, tag_value, **style):
                super().__init__(**style)
                self.value = tag_value

        views = Views("""<Views>
            <Component name="Inner">
                <Row margin="@inset">
                    <Tag tagValue="@code"/><Tag tagValue="@dynamic"/><Text id="code"/>
                </Row>
            </Component>
            <Component name="Outer">
                <Inner code="@size" dynamic="@value" inset="@padding"/>
            </Component>
            <View name="Demo"><Outer size="007" value="@field" padding="1 2 3 4"/></View>
        </Views>""")
        row = views.inflate("Demo", {"field": "007"}, components={"Tag": Tag})
        self.assertEqual(row.margin, (1, 2, 3, 4))
        self.assertEqual([child.value for child in row.children], [7, "007", "007"])

    def test_component_camel_case(self):
        """模板参数沿用 XML 名称，传到 Python 时再转换。"""
        views = Views("""<Views>
            <Component name="Badge"><Text id="displayName" maxLines="@lineCount"/></Component>
            <View name="Demo"><Badge displayName="@user.name" lineCount="2"/></View>
        </Views>""")
        label = views.inflate("Demo", {"user": {"name": "Alice"}})
        self.assertEqual(label.value, "Alice")
        self.assertEqual(label.options["max_lines"], 2)

    def test_bindings_are_per_call(self):
        """已缓存的语法树可再次绑定同名但构造方式不同的组件"""
        xml = '<Field size="small" width="12"/>'
        first = inflate(xml, components={"Field": lambda size, width: Spacer(width=width)})
        second = inflate(xml, components={"Field": lambda size, width: Spacer(width=len(size))})
        self.assertEqual((first.measure().width, second.measure().width), (12, 5))

    def test_condition_consumes_boolean_literals(self):
        """模板传入的 false 为假，数据源传入的非空字符串仍按 Python 判断"""
        views = Views("""<Views>
            <Component name="Item"><Row><Spacer if="@show" width="6"/></Row></Component>
            <View name="Demo">
                <Row><Item show="false"/><Item show="true"/><Item show="@field"/></Row>
            </View>
        </Views>""")
        self.assertEqual(views.inflate("Demo", {"field": "false"}).measure().width, 12)

    def test_builtin_literals_are_validated_at_load_time(self):
        """模板在加载时能发现内置参数错误，局部替换时使用新组件的属性类型"""
        with self.assertRaises(ValueError):
            Views('<View name="Demo"><Row gap="bad"/></View>')
        views = Views('<View name="Demo"><Text size="007"/></View>')
        custom = {"Text": lambda size: Spacer(width=len(size))}
        self.assertEqual(views.inflate("Demo", {}, components=custom).measure().width, 3)
        self.assertEqual(views.inflate("Demo", {}).size, 7)

    def test_shape_subclass(self):
        """图形和图元使用声明的参数类型，不依赖 XML 标签名"""
        class Icon(Shape):
            """组合图元"""

        components = {"Icon": Icon, "Bar": Rect}
        icon = inflate('<Icon viewBox="20 10"><Bar color="#fff" width="50%" x="2.5"/></Icon>',
                       components=components)
        rect, = icon.primitives
        self.assertEqual((icon.view_box, rect.width, rect.x), ((20, 10), "50%", 2.5))
        with self.assertRaises(ValueError):
            inflate("<Icon><Spacer/></Icon>", components=components)
        with self.assertRaises(ValueError):
            inflate('<Row><Bar color="#fff"/></Row>', components=components)

    def test_resources_are_read_only(self):
        """已编译的属性与公开资源始终来自同一份配置"""
        views = Views("""<Views>
            <Resources><Dimen name="width" value="48"/></Resources>
            <View name="Demo"><Spacer width="@dimen.width"/></View>
        </Views>""")
        with self.assertRaises(TypeError):
            setitem(views.resources, "dimen.width", "60")
        with self.assertRaises(TypeError):
            setitem(views.fonts.files, "M", "other.ttf")
        self.assertEqual(views.inflate("Demo", {}).measure().width, 48)
