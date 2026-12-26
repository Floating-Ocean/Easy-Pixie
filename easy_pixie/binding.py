"""将数据源绑定到 XML 视图"""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import final

import pixie

from .xml import Views


class DataProvider(ABC):  # pylint: disable=too-few-public-methods
    """只准备绑定字段，不加载模板或绘制图片"""

    @abstractmethod
    def provide(self) -> Mapping[str, object]:
        """返回当前模型对应的 XML 绑定数据"""


class Layout(ABC):
    """子类指定 XML 入口和数据源，按需补齐图片资源"""

    width_key: str | None = None
    height_key: str | None = None

    def __init__(self, views: Views, provider: DataProvider):
        self.views = views
        self.provider = provider

    @property
    @abstractmethod
    def entry(self) -> str:
        """子类用同名类属性指定 XML 入口"""

    def prepare(self, data: dict) -> None:
        """在本次渲染的字段中补充视图专用资源"""

    @final
    def render(self, *, width=None, height=None, components=None) -> pixie.Image:
        """每次渲染独立绑定，避免图片资源写回数据源"""
        data = dict(self.provider.provide())
        self.prepare(data)
        if width is None and self.width_key is not None:
            width = data[self.width_key]
        if height is None and self.height_key is not None:
            height = data[self.height_key]
        return self.views.render(self.entry, data, width=width, height=height,
                                 components=components)
