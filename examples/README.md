# 用 XML 和 Python 排版

第一次使用可以先看[收据示例与布局架构](../docs/layout.md)，了解从数据绑定到绘制的完整流程。

在仓库根目录运行下面的命令，生成带有统计卡片、分时折线图和柱状图的 `dashboard.png`。

```sh
python -m examples.dashboard
```

[dashboard.xml](dashboard.xml) 描述布局，[dashboard.py](dashboard.py) 提供示例数据。两种写法共用同一组组件。下面是一个排名行。

```xml
<Row width="480" height="68" padding="0 16" gap="12" verticalAlign="center">
    <Text size="24" width="56">01</Text>
    <Text id="name" size="24" weight="1" overflow="ellipsis"/>
    <Text id="score" size="24" fontWeight="H"/>
</Row>
```

把这段 XML 保存为 `rank.xml`，然后绑定数据。用户名直接作为文本传入，里面的尖括号和 & 不会被当作 XML 标签。

```python
from pathlib import Path
from easy_pixie import inflate

xml = Path("rank.xml").read_text(encoding="utf-8")
view = inflate(xml, {"name": "李华 / Li Hua", "score": 123})
view.render().write_file("rank.png")
```

等价的 Python 写法如下。

```python
from easy_pixie import Row, Text

view = Row(
    Text("01", size=24, width=56),
    Text("李华 / Li Hua", size=24, weight=1, overflow="ellipsis"),
    Text(123, size=24, font_weight="H"),
    width=480, height=68, padding=(0, 16), gap=12, vertical_align="center",
)
```

## 尺寸与对齐

所有尺寸以像素为单位。宽高包含 padding，外部占用还要加上 margin。边距可以传一个值、上下和左右两个值，或按上右下左传四个值。XML 的多个值用空格分隔，属性名用小驼峰，Python 用下划线。

- 默认按内容测量。可显式指定 `wrap_content`、`match_parent` 或固定尺寸。父容器需要有可用尺寸才能填满。
- `Row` 和 `Column` 先给固定项和 gap 留空间，再按 weight 分配主轴剩余空间。主轴用 justify 指定 start、center、end、space_between。横排用 verticalAlign 控制上下位置，竖排用 align 控制左右位置。
- `Row equal="true"` 默认把余数分到各列。多张图表需要相同的像素比例尺时，可加 `roundMode="floor"`，每列宽度向下取整，余数留在行尾。按权重分配时，该选项对累计边界向下取整。
- `Text separator=" · " lineHeight="32"` 可绑定字符串列表，按完整条目折行。传入 `("Long name", " 42%")` 这样的二元组时，优先保留后缀并从名称中间省略。窄列中的 `Text` 可用 `maxWidth="25%"` 按可用宽度限制文本。
- `Grid` 用 columns 指定等宽列数，每行按最高项计算。`Flow` 在放不下下一个元素时换行。`Stack` 按声明顺序叠放。
- `Text` 可绑定 StyledString。默认折行，ellipsis 为单行省略。align 支持 left、center、right，verticalAlign 支持 top、center、bottom。固定高度不足时不自动裁切。
- `Image` 绑定 pixie.Image，fit 支持 contain、cover、fill。`Chart` 绑定序列名到非负数值列表的映射，序列和 labels 等长，kind 支持 line 和 bar。smooth 和 area 控制平滑和渐变填充。空序列或全零时显示 `emptyText`，设为 `""` 即可隐藏。
- `Spacer` 用于留白，`Divider` 用于分隔。所有组件都能设置 background、gradient 和 radius。x、y 移动绘制位置，xFraction、yFraction 指定内容区内的比例锚点，不改变相邻项的排版。

调用 `view.draw(image, x, y)` 画到现有图片。需要重复绘制时可以先用 `box = view.measure(width, height)` 完成排版，再多次调用 `box.draw(image, x, y)`。自定义组件继承 View，实现 content 方法并返回 Box。

`Row verticalAlign="baseline"` 按首行基线对齐不同字号的文字。没有文字基线的子项靠上排列。内外边距会占用分配给子项的空间，剩余宽度为零时不绘制内容。单个字符宽于整列时，`FontFamily.wrap_lines` 保留原文，换行组件在列内排版，避免覆盖相邻内容。

`BalancedColumns` 和 `ProgressGrid` 的 `columnGap` 只用于相邻列之间。末列之后的留白用容器的内边距指定。

同一个 `UniformGrid` 内需要同步字号的 `Text` 可以声明相同的 `sizeGroup`，例如 `<Text lineHeight="font" id="value" size="30" minSize="16" sizeGroup="prices"/>`。网格按组内最小的适配字号重新测量，未分组的文字各自排版。

## 直接绑定模型

把下面的布局保存为 `team.xml`。单个入口可以直接用 `<View name="MemberView">` 包住布局。多个入口放进 `<Views>`，共用资源和边框。组件参数按调用处的属性传递。

应用可以通过 `views.view_names` 发现 XML 中声明的 `View`。内部的 `Component` 和 `Import` 仍可按名称单独绘制。条件和循环写在根组件的子节点上，声明和根组件本身不接受 `if` 或 `for`。

```xml
<Views>
    <View name="RosterView">
        <Column gap="8">
            <MemberView for="user in users" if="@user.active" person="@user"/>
        </Column>
    </View>
    <View name="MemberView">
        <Row gap="12">
            <Text lineHeight="em" maxLines="1" id="person.name" weight="1"/>
            <Text lineHeight="em" maxLines="1" autoSize="true" id="person.rate" format=".2%" width="100" align="right"/>
        </Row>
    </View>
</Views>
```

```python
from dataclasses import dataclass
from easy_pixie import Views

@dataclass
class User:
    name: str
    rate: float
    active: bool = True

views = Views.load("team.xml")
users = [User("李华", 0.3529), User("Li Hua", 0.5)]
roster = views.render("RosterView", {"users": users}, width=480)
member = views.render("MemberView", {"person": users[0]}, width=480)
```

`id` 绑定内容，`@` 在属性中引用数据。路径按映射键或对象属性逐层读取，也支持只读映射。循环内可用 `user_index` 访问从零开始的索引。用 `Group` 包裹多个同级项时不会产生额外的布局容器。

`Text` 默认自然换行。`maxLines="1"` 限制为单行，`overflow="middle"` 从中间省略。`autoSize="true"` 自动缩小字号，`minSize` 可指定缩小下限。`lineHeight` 可填像素值、`font`（字体行高）、`em`（指定字号）或 `ink`（默认，按可见字形收紧上下边界）。`inkAlign="top"` 或 `inkAlign="center"` 将首行字形的顶边或中心对齐到参考线。

`Row` 设置 `minGap` 后，空间不足时先收窄间距。`Shape` 内的 `Rect` 可按 `fraction` 填充。设置 `vertical="true"` 后从底部向上填充，`base` 是保留的最小长度。

自定义图形可用 `Art` 绑定绘图函数，依次接收图像、左上角坐标、宽和高。

多次渲染同一个文件时，可用 `from easy_pixie import template` 和 `views = template("team.xml")` 复用已编译的视图。`views.resources` 是只读的模板资源。修改 XML 或导入组件后，调用 `template.cache_clear()` 并重新获取模板。已有的 `views` 保留原来的内容。每次调用 `views.render()` 都可以传入新数据。画布尺寸由根组件或显式的 `width`、`height` 参数决定，数据里的同名字段只在 XML 引用时生效。

## 在 XML 中使用自定义组件

继承 `Row`、`Stack` 等容器会保留子项布局和已有的属性转换。下面的行在内容左侧放一条色带，`stripWidth` 由组件声明为整数。

```python
from easy_pixie import Row, Spacer, inflate

class Ribbon(Row):
    xml_attributes = {"strip_width": int}

    def __init__(self, *items, strip_width, **style):
        strip = Spacer(width=strip_width, height="match_parent", background="#146E60")
        super().__init__(strip, *items, **style)

row = inflate('<Ribbon stripWidth="6" gap="12"><Text>沿海书店</Text></Ribbon>',
              components={"Ribbon": Ribbon})
row.render().write_file("ribbon.png")
```

`components` 只对本次调用生效，也可传给 `views.inflate()` 和 `views.render()`。`xml_attributes` 使用 Python 参数名，子类可添加或覆盖转换函数。XML 字面量在传入最终组件时转换，通过 `@` 绑定的 Python 值保持原类型。自定义容器可以继承 `ViewGroup`，在 `content()` 中测量 `self.children` 并用 `Box.group()` 排列子项。

## 复用布局和数据源

沿用上面的 `team.xml` 和 `users`。需要反复从模型提取字段时，可以把取数放到 `DataProvider`，让 `Layout` 选定 XML 入口。

```python
from easy_pixie import DataProvider, Layout

class RosterData(DataProvider):
    def __init__(self, members):
        self.members = members

    def provide(self):
        return {"users": self.members}

class RosterLayout(Layout):
    entry = "RosterView"

layout = RosterLayout(views, RosterData(users))
image = layout.render(width=480)
```

每次调用 `render()` 都会重新取数，浅复制顶层映射，再调用 `prepare(data)`。需要补充头像等资源时，子类只需实现这个方法。随后 `Views.render()` 根据 XML 和数据创建视图树并绘图。

布局可用 `width_key`、`height_key` 指定提供画布尺寸的字段。显式传给 `render()` 的尺寸优先，未指定的维度由 XML 根组件决定。

## 用 Shape 画进度条

```xml
<Shape width="240" height="24">
    <Rect color="#1B2C42" radius="6"/>
    <Rect color="#52E5B7" radius="6" fraction="@progress"/>
</Shape>
```

传入 `{"progress": 0.65}`，第二个矩形就会覆盖底色宽度的 65%。`Shape` 按声明顺序绘制 `Rect`、`Circle`、`Path` 和 `Rays`。`Path` 的 `d` 使用 SVG 路径语法。固定比例的插图可以用 `viewBox="1200 328"` 指定设计稿宽高，再按布局尺寸缩放。

## 跨文件组件

把 `<Divider thickness="2" color="@ink"/>` 保存为同目录的 `rule.xml`。通过 `Views.load` 读取下面的视图文件，`Import` 相对于当前 XML 文件解析。组件只接收显式传入的属性。

```xml
<Views>
    <Import name="Rule" src="rule.xml"/>
    <Resources>
        <Color name="accent" value="#146E60"/>
    </Resources>
    <Frame padding="16" radius="24"/>
    <Component name="List">
        <Column background="#FFFFFF" padding="24" gap="12">
            <Group for="item in items">
                <Text lineHeight="em" maxLines="1" id="item.name"/>
                <Rule if="!@item_last" ink="@color.accent"/>
            </Group>
        </Column>
    </Component>
</Views>
```

`item_index` 从零开始，`item_last` 标记最后一项。`Frame` 在根组件绘制完成后裁切圆角并保留透明边距。图片需要居中裁成圆形时，可使用 `<Image id="avatar" fit="cover" width="96" height="96" clipRadius="48"/>`。
