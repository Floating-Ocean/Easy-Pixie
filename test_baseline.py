"""不同字号和文字组件共用首行基线"""

import unittest
from unittest.mock import patch

import pixie

from easy_pixie import inflate
from easy_pixie.lines import Line
from easy_pixie.view import font_baseline


class BaselineTests(unittest.TestCase):
    """以实际绘制坐标验证首行对齐"""

    def test_mixed_labels(self):
        """基线包含边距和字形顶部偏移，不改变折行间距"""
        row = inflate('''<Row verticalAlign="baseline" padding="5">
            <Label size="40" margin="3" fit="title">ABC</Label>
            <BlockText size="16" padding="2">XYZ</BlockText>
            <Label size="18" fit="wrap" lineHeight="36">A&#10;B</Label>
            <Spacer height="60"/>
        </Row>''')
        box = row.measure(500)
        with patch.object(Line, "draw", autospec=True) as draw:
            box.draw(pixie.Image(500, box.height))
        starts = [call.args[3] + font_baseline(call.args[0].font) for call in draw.call_args_list]
        self.assertEqual(starts, [box.baseline]*3 + [box.baseline + 36])
        self.assertGreaterEqual(box.height, starts[-1] + 5)

    def test_native_color(self):
        """原生颜色在模板里可以直接绑定"""
        red = pixie.Color(1, 0, 0, 1)
        row = inflate('''<Row verticalAlign="baseline">
            <Label size="32" color="@red">A</Label>
            <Text size="24" color="@red">B</Text>
        </Row>''', {"red": red})
        image = row.render()
        self.assertTrue(any(image.get_color(x, y).r for y in range(image.height)
                            for x in range(image.width)))

    def test_descenders_and_stretched_background(self):
        """下降部和拉伸背景均应位于行底以内"""
        row = inflate('''<Row verticalAlign="baseline">
            <Label size="40">gj</Label>
            <Label size="20" height="match_parent" background="#ff0000">qy</Label>
        </Row>''')
        box = row.measure()
        image = pixie.Image(box.width, box.height + 40)
        box.draw(image)
        self.assertGreater(box.height, 49)
        self.assertTrue(image.get_color(box.width-1, box.height-1).a)
        self.assertFalse(any(image.get_color(x, y).a for x in range(box.width)
                             for y in range(box.height, image.height)))
