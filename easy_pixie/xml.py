"""从 XML 字符串构造组件树，数据通过 id 传入"""

import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

from . import axes, blocks, markers
from .brush import FontFamily, Frame
from .chart import Chart
from .layout import Column, Flow, Grid, Row, Stack
from .text import StyledString
from .vector import Circle, Path as VectorPath, Rays, Rect, Shape
from .view import Art, Divider, Image, Label, Spacer, Text, parse_color

__all__ = ["Views", "inflate", "template"]

_VIEWS = {cls.__name__: cls for cls in
          (Row, Column, Flow, Grid, Stack, Text, Image, Spacer, Divider, Chart, Label, Art)}


_CONTAINERS = (Row, Column, Flow, Grid, Stack, Shape)
_PRIMITIVES = {"Rect": Rect, "Circle": Circle, "Path": VectorPath, "Rays": Rays}
_VIEWS.update(_PRIMITIVES, Shape=Shape)
for module in (axes, blocks, markers):
    _VIEWS.update(module.COMPONENTS)
_PRIMITIVE_TYPES = tuple(_PRIMITIVES.values())


def _parse(key, value):
    if key in ("view_box", "center", "radii"):
        return tuple(map(int if key == "view_box" else float, value.split()))
    if value not in ("wrap_content", "match_parent") and key in (
            "clip_radius", "label_size", "tick_step", "line_height", "min_height", "width",
            "height", "size", "gap", "radius", "columns", "thickness", "count"):
        return int(value)
    if key in ("padding", "margin"):
        edges = tuple(map(int, value.split()))
        return edges[0] if len(edges) == 1 else edges
    if key in ("weight", "line_multiplier", "stroke_width", "x", "y", "fraction", "step", "start"):
        return float(value)
    if key in ("area", "smooth", "vertical", "legend", "equal", "dashed"):
        return {"true": True, "false": False}[value]
    return value.split() if key in ("colors", "labels") else value


def _text(value, options):
    size = options.pop("size", 24)
    weight = options.pop("font_weight", "M")
    color = options.pop("color", "#000000")
    multiplier = options.pop("line_multiplier", 1)
    family = options.pop("font_family", None)
    path = options.pop("custom_font_path", None)
    if not isinstance(value, StyledString):
        value = StyledString(str(value), weight, size, font_color=parse_color(color),
                             line_multiplier=multiplier,
                             custom_font_path=family.path(weight) if family else path)
    return Text(value, **options)


def _lookup(data, path):
    for field in path:
        data = data[field] if isinstance(data, Mapping) else getattr(data, field)
    return data


def _group(cls, items, options):
    for item in items:
        if (cls is Shape) != isinstance(item, _PRIMITIVE_TYPES):
            raise ValueError("图元只能放在 Shape 内，Shape 内只接受图元")
    return cls(*items, **options)


class _Node:
    """模板只保存静态属性和引用路径，不保留渲染数据"""

    def __init__(self, element):
        self.tag = element.tag
        self.children = tuple(map(_Node, element))
        attrs = dict(element.attrib)
        self.loop = attrs.pop("for", "").split(" in ") if "for" in attrs else None
        condition = attrs.pop("if", "")
        self.condition = ((condition.startswith("!"), condition.lstrip("!@").split("."))
                          if condition else None)
        self.key = attrs.pop("id").split(".") if "id" in attrs else None
        self.static, self.refs = {}, {}
        if element.text and element.text.strip():
            self.static["text"] = element.text.strip()
        for name, value in attrs.items():
            key = re.sub(r"([A-Z])", r"_\1", name).lower()
            if value.startswith("@"):
                self.refs[key] = value[1:].split(".")
            elif self.tag == "Rect" and key in ("x", "y", "center_x", "width", "height"):
                self.static[key] = value if value.endswith("%") else float(value)
            else:
                self.static[key] = _parse(key, value)

    def expand(self, data, views):
        """循环变量仅在当前子树可见，先展开循环再判断条件"""
        if self.loop:
            name, path = self.loop
            rows = _lookup(data, path.split("."))
            if not hasattr(rows, "__len__"):
                rows = tuple(rows)
            last = len(rows) - 1
            scopes = ({**data, name: row, name + "_index": i, name + "_last": i == last}
                      for i, row in enumerate(rows))
        else:
            scopes = (data,)
        for scope in scopes:
            if self.condition:
                negate, path = self.condition
                if bool(_lookup(scope, path)) == negate:
                    continue
            if self.tag == "Group":
                for child in self.children:
                    yield from child.expand(scope, views)
            elif self.tag == "Slot":
                value = _lookup(scope, self.key)
                yield from value if isinstance(value, (tuple, list)) else (value,)
            else:
                yield self.build(scope, views)

    def build(self, data, views):
        """组件调用只传递显式参数"""
        cls = views.get(self.tag)
        if cls is None:
            raise ValueError(f"未知组件 {self.tag}")
        options = self.static.copy()
        for key, path in self.refs.items():
            options[key] = _lookup(data, path)
        if cls in _CONTAINERS or getattr(cls, "accepts_children", False):
            items = [item for child in self.children for item in child.expand(data, views)]
            return _group(cls, items, options)
        if self.children:
            raise ValueError(f"{self.tag} 不支持子组件")
        if isinstance(cls, _Node):
            return cls.build(options, views)
        if cls in (Spacer, Divider) or self.tag in _PRIMITIVES:
            return cls(**options)
        value = options.pop("text", "")
        if self.key:
            value = _lookup(data, self.key)
        if (cls in (Label, axes.AnchoredLabel, blocks.BlockText, Text, Chart)
                and "custom_font_path" not in options):
            options.setdefault("font_family", views.get(FontFamily))
        if cls is Text:
            return _text(value, options)
        return cls(value, **options)


def _require_static(element):
    if "for" in element.attrib or "if" in element.attrib:
        raise ValueError("条件和循环应放在组件内部")


def _root(element):
    _require_static(element)
    return _Node(element)


@lru_cache(maxsize=64)
def _template(xml):
    return _root(ElementTree.fromstring(xml))


def inflate(xml: str, data: Mapping | None = None, *, components=None):
    """通过 id 绑定内容，@ 引用属性值，Slot 插入动态子项"""
    return _template(xml).build(data or {}, {**_VIEWS, **(components or {})})


class Views:
    """view_names 列出 View 声明，entries 同时包含可单独绘制的组件"""

    def __init__(self, xml: str, *, directory=None):
        root = ElementTree.fromstring(xml)
        if root.tag not in ("Views", "View"):
            raise ValueError("需要 Views 或 View 根节点")
        self.entries = {}
        if root.tag == "Views":
            _require_static(root)
        self._load_resources(root, directory)
        names = set()
        self.frame = Frame()
        for item in (root,) if root.tag == "View" else root:
            _require_static(item)
            if item.tag == "Resources":
                continue
            for node in item.iter():
                for attr, value in node.items():
                    if value.startswith("@") and value[1:] in self.resources:
                        node.set(attr, self.resources[value[1:]])
            if item.tag == "Frame":
                self.frame = Frame(**{k: v if k == "color" else int(v) for k, v in item.items()})
            else:
                self._register(item, directory)
                if item.tag == "View":
                    names.add(item.attrib["name"])
        self.view_names = frozenset(names)

    def _load_resources(self, root, directory):
        self.resources = {}
        files = {}
        for resource in root.findall("Resources/*"):
            _require_static(resource)
            if resource.tag == "Font":
                path = (directory or Path()) / resource.attrib["src"]
                files.update(dict.fromkeys(resource.attrib["weights"].split(), str(path.resolve())))
                continue
            key = f"{resource.tag.lower()}.{resource.attrib['name']}"
            if key in self.resources:
                raise ValueError(f"重复资源 {key}")
            self.resources[key] = resource.attrib["value"]
        self.fonts = FontFamily(files)

    def _register(self, item, directory):
        name = item.get("name")
        if not name or name in self.entries or name in _VIEWS or name in ("Group", "Slot"):
            raise ValueError(f"组件名缺失或重复组件 {name}")
        if item.tag == "Import" and directory is not None:
            path = directory / item.attrib["src"]
            self.entries[name] = _template(path.read_text(encoding="utf-8"))
            return
        if item.tag not in ("View", "Component") or len(item) != 1:
            raise ValueError("View 或 Component 需要名称和一个根组件")
        self.entries[name] = _root(item[0])

    @classmethod
    def load(cls, path):
        """从文件读取并编译一次"""
        path = Path(path)
        return cls(path.read_text(encoding="utf-8"), directory=path.parent)

    def inflate(self, entry, data, *, components=None):
        """构建组件树，允许业务方自行测量和绘制"""
        views = {FontFamily: self.fonts, **_VIEWS, **self.entries, **(components or {})}
        return self.entries[entry].build(data, views)

    def render(self, entry, data, *, components=None, width=None, height=None):
        """直接绘制指定入口"""
        view = self.inflate(entry, data, components=components)
        return self.frame.apply(view.render(width, height))


@lru_cache
def template(path):
    """复用文件模板，修改文件后调用 template.cache_clear() 再次加载"""
    return Views.load(path)
