"""检查 XML 入口与内部组件的边界"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from easy_pixie import Views


class TestDeclarations(unittest.TestCase):
    """入口发现只公开 View，组件仍可参与布局"""

    def test_only_views_are_discovered(self):
        """内部和导入的组件可继续绘制，但不会被应用识别为页面"""
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "rule.xml").write_text('<Spacer height="2" width="4"/>', encoding="utf-8")
            views = Views("""<Views>
                <Import name="Rule" src="rule.xml"/>
                <Component name="Header"><Rule/></Component>
                <View name="First"><Column><Header/><Rule/></Column></View>
                <View name="Second"><Spacer width="5"/></View>
            </Views>""", directory=root)
        self.assertEqual(views.view_names, {"First", "Second"})
        self.assertEqual(views.render("First", {}).height, 4)
        self.assertEqual(views.render("Header", {}).width, 4)
        self.assertEqual(views.render("Rule", {}).height, 2)

    def test_single_view(self):
        """单入口内部仍允许条件和循环"""
        views = Views("""<View name="List"><Column>
            <Spacer for="row in rows" if="@row" height="3"/>
        </Column></View>""")
        self.assertEqual(views.view_names, {"List"})
        self.assertEqual(views.render("List", {"rows": [1, 0, 2]}).height, 6)

    def test_no_dynamic_declarations(self):
        """静态声明不应无声忽略条件或循环"""
        for declaration in (
            '<View name="One" {}><Spacer/></View>',
            '<Views {}><View name="One"><Spacer/></View></Views>',
            '<Views><View name="One" {}><Spacer/></View></Views>',
            '<Views><Component name="One" {}><Spacer/></Component></Views>',
            '<Views><Import name="One" src="rule.xml" {}/></Views>',
            '<Views><Frame {}/></Views>',
            '<Views><Resources {} /></Views>',
            '<Views><Resources><Dimen name="gap" value="2" {}/></Resources></Views>',
        ):
            for attribute in ('if="@show"', 'for="item in items"'):
                xml = declaration.format(attribute)
                with self.subTest(xml=xml), self.assertRaisesRegex(ValueError, "条件和循环"):
                    Views(xml)
