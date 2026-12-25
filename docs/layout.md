# 从数据到 PNG

一张收据的宽度固定，商品名可能很长，价格要始终靠右。下面用同一份布局生成两张收据。商品名占满价格之外的空间，商品数量决定图片高度。

在包含布局系统的 Easy-Pixie 检出目录中，用 Python 3.10 或更高版本执行：

```sh
git submodule update --init --recursive
python -m pip install .
```

在一个空目录里保存下面的文件。示例只用本地数据，无需下载图片或配置字体。

## 先画一张

将布局保存为 `receipt.xml`。

```xml
<Views>
    <Resources>
        <Color name="accent" value="#146E60"/>
    </Resources>
    <Component name="Item">
        <Row gap="16" verticalAlign="baseline">
            <Text id="product.name" weight="1" size="24"/>
            <Text id="product.price" format=".2f" size="22" fontWeight="B"/>
        </Row>
    </Component>
    <View name="Receipt">
        <Column width="match_parent" padding="28" gap="18" background="#FFFDF7">
            <Text size="32" fontWeight="H" color="@color.accent">海边书店</Text>
            <Item for="book in books" product="@book"/>
            <Divider color="#BCD4CE"/>
            <Row verticalAlign="baseline" gap="16">
                <Text weight="1" size="22">合计（元）</Text>
                <Text id="total" format=".2f" size="32" color="@color.accent"/>
            </Row>
        </Column>
    </View>
</Views>
```

将下面的代码保存为 `receipt.py`，在同一目录运行 `python receipt.py`。

```python
from decimal import Decimal
from easy_pixie import template

views = template("receipt.xml")
books = [
    {"name": "潮汐手册", "price": Decimal("36.50")},
    {"name": "灯塔图志 Vol. 2", "price": Decimal("58.00")},
]
data = {"books": books, "total": sum(book["price"] for book in books)}
views.render("Receipt", data, width=480).write_file("receipt.png")
```

![两本书的收据](receipt.png)

`id="product.price"` 从数据里取值，`format=".2f"` 控制显示。循环中每个 `Item` 只接收调用处传入的 `product`。价格先按内容测量，书名用 `weight="1"` 分到余宽，长书名自然换行。换成对象列表时，字段路径也可以读取对象属性。

## 反复生成时再引入 Layout

如果调用方已有完整的展示数据，上一段就够了。多个入口共用取数逻辑时，可以把合计计算交给数据源。将下面的代码追加到 `receipt.py` 后重新运行。

```python
from easy_pixie import DataProvider, Layout

class ReceiptData(DataProvider):
    def __init__(self, items):
        self.items = items

    def provide(self):
        return {
            "books": self.items,
            "total": sum(item["price"] for item in self.items),
            "paper_width": 480,
        }

class ReceiptLayout(Layout):
    entry = "Receipt"
    width_key = "paper_width"

receipt = ReceiptLayout(views, ReceiptData(books))
books.append({"name": "沿海步道与岛屿观察笔记", "price": Decimal("27.00")})
receipt.render(width=320).write_file("narrow.png")
```

![窄版收据](narrow.png)

每次调用都会重新计算合计。显式的 320 覆盖数据源的 480。省略高度时，根组件按内容测量。若需要头像、二维码等图片，可在子类的 `prepare(self, data)` 中补充与 `<Image id="…"/>` 对应的 Pixie 图片。顶层字典是浅拷贝，嵌套对象仍与调用方共享。

## 已有画布时只取一个组件

将下面的代码继续追加到同一个文件。取出的 `Item` 可以单独测量。绘制位置改变时可以复用测量结果，宽度或数据变化时需要重新测量或绑定。

```python
import pixie

item = views.inflate("Item", {"product": books[0]})
box = item.measure(400, fill_x=True)
canvas = pixie.Image(440, box.height + 40)
canvas.fill(pixie.parse_color("#FFFDF7"))
box.draw(canvas, 20, 20)
canvas.write_file("item.png")
```

## 用 Python 定义子项的位置

例如把书目逐行缩进，价格仍然靠右。继续复用上面的 `Item`，只需给每行分配剩余宽度，在父容器内记录位置。

```python
from easy_pixie import Axis, Box, ViewGroup

class Steps(ViewGroup):
    def content(self, horizontal: Axis, vertical: Axis) -> Box:
        positions = []
        width = top = 0
        for index, child in enumerate(self.children):
            left = index * self.gap
            limit = horizontal.limit
            remaining = None if limit is None else max(0, limit - left)
            box = child.measure(remaining, fill_x=True)
            positions.append((box, left, top))
            width = max(width, left + box.width)
            top += box.height + self.gap
        return Box.group(width, max(0, top - self.gap), positions)

items = [views.inflate("Item", {"product": book}) for book in books]
steps = Steps(*items, gap=20, padding=28, background="#FFFDF7")
steps.render(width=480).write_file("steps.png")
```

`Axis.limit` 是扣除边距后的可用空间，`None` 表示该方向没有上限。`Box.group` 保存子盒和相对坐标，可反复绘制。容器的内外边距、背景和对齐由 `View.measure` 统一处理。需要向这一轮测量传递额外参数时，在子类的 `content` 中声明关键字参数，从父级的 `child.measure(...)` 传入即可。

若子树里的 `Text` 使用 `size_group`，自定义容器可用 `measure_text_groups(测量函数)` 统一适配字号。测量函数不接收参数，返回本轮的子盒。只有出现分组时才会再次调用，嵌套网格分别计算。

## 一次渲染经过哪些模块

```mermaid
flowchart TD
    P["DataProvider.provide()"] --> L["Layout.render() · prepare 与尺寸选择"]
    L --> R["Views.render()"]
    D["调用方提供的映射"] --> R
    R --> I["Views.inflate() · 绑定并展开 XML"]
    I --> V["View 组件树"]
    PY["Python 直接构造 Row、Text 等"] --> V
    V --> M["measure() · 约束向下，Box 向上"]
    M --> B["Box.draw() · 在 Pixie 画布绘制"]
    B --> F["从 Views.render() 进入时应用 Frame"]
```

| 代码 | 职责与边界 |
| --- | --- |
| [binding.py](../easy_pixie/binding.py) | `Layout` 选入口，按调用参数、数据字段、根布局的优先级决定尺寸。子类通过 `prepare` 补资源，沿用父类的 `render`。 |
| [xml.py](../easy_pixie/xml.py) | `template(path)` 缓存文件模板。每次绑定重新展开循环、条件和组件参数。`view_names` 只列出公开的 View，Component 和 Import 可按名称复用。 |
| [view.py](../easy_pixie/view.py) | Python 的 `View` 是组件基类。XML 的 `<View name="…">` 为一棵组件树命名。基类统一处理边距、尺寸、背景和偏移，子类的 `content` 返回内容盒。 |
| [layout.py](../easy_pixie/layout.py) · [blocks.py](../easy_pixie/blocks.py) | 父布局分配约束，按子项返回的宽高与基线安排位置。分栏平衡、组内统一字号等需要跨子项计算的逻辑放在组合布局中。 |
| [lines.py](../easy_pixie/lines.py) · [brush.py](../easy_pixie/brush.py) | `Text` 按字体与可用宽度断行、缩放或省略，绘制时沿用测量得到的行和坐标。字体文件可按字重替换。 |
| [vector.py](../easy_pixie/vector.py) · [chart.py](../easy_pixie/chart.py) | 图元和图表在分配到的区域内绘制。调用方决定序列含义和统计口径。 |

### 接入时容易混淆的地方

- 直接写一段 `<Row>…</Row>` 用 `inflate(xml, data)`。带命名入口的文件用 `template(path)` 或 `Views.load(path)`。修改文件或导入组件后，调用 `template.cache_clear()` 并重新获取模板。
- `measure(width)` 提供可用宽度，`fill_x=True` 要求占满这一轴。固定高度不会自动裁切溢出文字。外框 `Frame` 在 `Views.render()` 最后应用，单独取组件绘制不会自动加外框。
- XML 中的 `for` 先于 `if` 展开，循环索引和末项标记对应原始序列。数据通过字段绑定传入，模板和本地导入路径应由应用控制。
- 保留现有 `StyledString` 和直接绘图接口。将旧文字放进 `Text` 后会按组件约束重新排版，迁移时应核对窄列、显式换行和基线。

更多示例见[组件用法](../examples/README.md)和[图表布局](../examples/dashboard.xml)。
