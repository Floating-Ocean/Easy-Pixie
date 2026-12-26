"""从 XML 字符串构造组件树，数据通过 id 传入"""

import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from xml.etree import ElementTree

from . import blocks, markers
from .brush import FontFamily, Frame
from .chart import Bars, Chart
from .layout import Column, Flow, Grid, Row, Stack
from .vector import Circle, Rays, Rect, Shape
from .vector import Path as VectorPath
from .view import Art, Divider, Image, Spacer, Text, View

__all__ = ["Views", "inflate", "template"]

_VIEWS = {cls.__name__: cls for cls in
          (Row, Column, Flow, Grid, Stack, Text, Image, Spacer, Divider, Chart, Bars, Art,
           Shape, Rect, Circle, VectorPath, Rays)}
for module in (blocks, markers):
    _VIEWS.update(module.COMPONENTS)


class _Literal(str):
    """组件间可能多次转发参数，交给最终接收方解析，调用方绑定的值保持原样。"""


@lru_cache(maxsize=128)
def _attributes(cls):
    parsers = {}
    for base in reversed(cls.__mro__):
        parsers.update(vars(base).get("xml_attributes", {}))
    return parsers


@lru_cache(maxsize=256)
def _python_name(name):
    return re.sub(r"([A-Z])", r"_\1", name).lower()


def _parse(cls, options):
    parsers = (_attributes(cls) if isinstance(cls, type)
               else getattr(cls, "xml_attributes", View.xml_attributes))
    for key, value in options.items():
        if isinstance(value, _Literal):
            literal = str(value)
            options[key] = parsers[key](literal) if key in parsers else literal


def _lookup(data, path):
    for field in path:
        data = data[field] if isinstance(data, Mapping) else getattr(data, field)
    return data


def _group(cls, items, options):
    expected = getattr(cls, "xml_child_type", object)
    if any(not isinstance(item, expected) for item in items):
        raise ValueError(f"{cls.__name__} 不支持此类子组件")
    return cls(*items, **options)


class _Node:  # pylint: disable=too-many-instance-attributes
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
        self.literals, self.refs = {}, {}
        if element.text and element.text.strip():
            self.literals["text"] = _Literal(element.text.strip())
        for key, value in attrs.items():
            if value.startswith("@"):
                self.refs[key] = value[1:].split(".")
            else:
                self.literals[key] = _Literal(value)
        # 内置组件在加载时校验。单次绑定可替换组件，仍需保留原始参数。
        self.static = self.literals
        if self.tag in _VIEWS:
            self.static = {_python_name(k): v for k, v in self.literals.items()}
            _parse(_VIEWS[self.tag], self.static)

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
                flag = _lookup(scope, path)
                if isinstance(flag, _Literal) and flag in ("true", "false"):
                    flag = flag == "true"
                if bool(flag) == negate:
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
        if isinstance(cls, _Node):
            options = self.literals.copy()
            options.update({k: _lookup(data, path) for k, path in self.refs.items()})
            if self.children:
                raise ValueError(f"{self.tag} 不支持子组件")
            return cls.build(options, views)
        options = (self.static.copy() if cls is _VIEWS.get(self.tag) else
                   {_python_name(k): v for k, v in self.literals.items()})
        for key, path in self.refs.items():
            options[_python_name(key)] = _lookup(data, path)
        container = getattr(cls, "accepts_children", False)
        if self.children and not container:
            raise ValueError(f"{self.tag} 不支持子组件")
        if getattr(cls, "uses_font_family", False) and "custom_font_path" not in options:
            options.setdefault("font_family", views.get(FontFamily))
        if self.key and not container:
            options["text"] = _lookup(data, self.key)
        _parse(cls, options)
        if container:
            items = [item for child in self.children for item in child.expand(data, views)]
            return _group(cls, items, options)
        if "text" in options:
            return cls(options.pop("text"), **options)
        return cls(**options)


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
        resources = {}
        files = {}
        for resource in root.findall("Resources/*"):
            _require_static(resource)
            if resource.tag == "Font":
                path = (directory or Path()) / resource.attrib["src"]
                files.update(dict.fromkeys(resource.attrib["weights"].split(), str(path.resolve())))
                continue
            key = f"{resource.tag.lower()}.{resource.attrib['name']}"
            if key in resources:
                raise ValueError(f"重复资源 {key}")
            resources[key] = resource.attrib["value"]
        self.resources = MappingProxyType(resources)
        self.fonts = FontFamily(MappingProxyType(files))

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


_load_template = lru_cache()(Views.load)


def template(path):
    """复用文件模板，修改文件后调用 template.cache_clear() 再次加载"""
    return _load_template(Path(path).absolute())


template.cache_clear = _load_template.cache_clear
template.cache_info = _load_template.cache_info
