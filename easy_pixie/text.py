"""
有关文本的工具类 text.py
Copyright (c) 2025-2026 Floating Ocean. License under MIT.
"""

import os
import re

import pixie

from .color import decode_color_object

_MAX_WIDTH = 1024
_WEIGHTS = {"L": "Light", "R": "Regular", "M": "Medium", "B": "Bold", "H": "Black"}

# 字体缓存：路径 -> pixie.Typeface
_FONT_CACHE: dict[str, pixie.Typeface] = {}


def _get_font(font_path: str) -> pixie.Font:
    """从缓存中获取字体（每次返回独立的 Font，可安全修改字号/颜色）。"""
    if font_path not in _FONT_CACHE:
        try:
            _FONT_CACHE[font_path] = pixie.read_typeface(font_path)
        except IOError as e:
            raise IOError(f"无法加载字体文件: {font_path}") from e
    return _FONT_CACHE[font_path].new_font()


def _new_font(weight, size, path=None, color=(0, 0, 0, 255)):
    """仅缓存字形。每次测量使用独立的字号和颜色。"""
    path = path or get_default_font_path(weight)
    font = _get_font(path)
    font.size = size
    font.paint.color = decode_color_object(color)
    return font


def clear_font_cache(font_path: str | None = None):
    """
    清除字体缓存。

    :param font_path: 指定字体路径则只清除该字体的缓存；为 None 则清除全部缓存。
    在字体文件被替换/更新后调用，可强制下次加载时重新读取磁盘。
    """
    if font_path is None:
        _FONT_CACHE.clear()
    else:
        _FONT_CACHE.pop(font_path, None)


def get_default_font_path(font_weight: str) -> str:
    """
    获取默认字体的绝对路径
    :param font_weight: 字重 (必需, 可选: "L", "R", "M", "B", "H")
    :return: 字体路径
    """
    if font_weight not in _WEIGHTS:
        raise ValueError('font_weight must be "L", "R", "M", "B", "H"')

    return os.path.join(
        os.path.dirname(__file__),
        "data",
        "na1co-sans",
        "ttf",
        f'Na1coSans-{_WEIGHTS[font_weight]}.ttf'
    )


class StyledString:
    """包装类，打包文本绘制参数"""

    font: pixie.Font

    # 默认参数配置
    _DEFAULTS = {
        "font_color": pixie.Color(0, 0, 0, 1),
        "line_multiplier": 1.0,
        "padding_bottom": 0,
        "max_width": -1,
        "custom_font_path": None
    }

    def __init__(self, content: str, font_weight: str, font_size: int, **kwargs):
        """
        StyledString

        :param content: 文本内容（必需）
        :param font_weight: 字重 (必需, 可选: "L", "R", "M", "B", "H")
        :param font_size: 字号
        :param kwargs: 可选参数包括:
            - font_color: 颜色 (支持元组或 pixie.Color, 默认: 黑色)
            - line_multiplier: 行距倍数 (默认: 1.0)
            - padding_bottom: 底部间距 (默认: 0)
            - max_width: 最大宽度 (默认: -1, 指代 _MAX_WIDTH = 1024)
            - custom_font_path: 自定义字体路径, 留空则使用 Na1coSans (默认: None)
        """
        config = {**self._DEFAULTS, **kwargs}
        self.line_multiplier = config["line_multiplier"]
        self.padding_bottom = config["padding_bottom"]
        self.max_width = config["max_width"]
        if self.max_width == -1:
            self.max_width = _MAX_WIDTH
        self.font = _new_font(font_weight, font_size, config["custom_font_path"],
                              config["font_color"])
        self.content = content
        self._layout(**kwargs)

    def _layout(self, **_style):
        """保留直接绘制接口的断行规则，子类可独立计算文字布局。"""
        self.height = draw_text(None, self, 0, 0, draw=False)

    def __repr__(self) -> str:
        """调试用字符串表示"""
        return f"<StyledString: '{self.content[:15]}...'>"

    def set_font(self, font_path: str):
        """
        设置字体
        注意，设置字体后，字体大小和颜色信息会丢失
        """
        self.font = _get_font(font_path)

    def set_font_size(self, font_size: int):
        """设置字体大小"""
        self.font.size = font_size

    def set_font_color(self, font_color: pixie.Color):
        """设置字体颜色"""
        self.font.paint.color = font_color


def _text_size(content: str, font: pixie.Font) -> tuple[int, int]:
    """
    获取指定字体下文本的大小

    :return: [width, height]
    """
    bounds = font.layout_bounds(content)
    return bounds.x, bounds.y


def calculate_width(strings: list[StyledString | None] | StyledString) -> int:
    """
    计算多个文本的宽度。

    :param strings: 文本
    :return: 文本的总宽度（像素）
    """

    if isinstance(strings, StyledString):
        strings = [strings]

    width = 0
    for string in strings:
        if string:  # 允许传None，降低代码复杂度
            width += _text_size(string.content, string.font)[0]
    return width


def calculate_height(strings: list[StyledString | None] | StyledString) -> int:
    """
    计算多个文本的高度。

    :param strings: 文本
    :return: 文本的总高度（像素）
    """

    if isinstance(strings, StyledString):
        strings = [strings]

    height = 0
    for string in strings:
        if string:  # 允许传None，降低代码复杂度
            height += string.height
    return height


def _lines(text: StyledString, max_width: int):
    """按显式换行和可用宽度分行，保留空行"""
    def _split_long_token(current_line: str) -> list[str]:
        tokens: list[str] = re.findall(r'\s+\S+|\S+|\s+', current_line)  # 分割为单词，并把空格放在单词前面处理
        line_width = 0
        split_tokens = [""]
        for token in tokens:
            text_width = _text_size(token, font=text.font)[0]
            line_width += text_width

            if line_width <= max_width:
                split_tokens[-1] += token
            else:
                if len(split_tokens[-1]) > 0:
                    split_tokens.append("")  # 将该单词移到下一行

                if len(split_tokens) > 1:
                    token = token.lstrip()  # 保证除了第一行，每一行开头不是空格
                    text_width = _text_size(token, font=text.font)[0]

                while token and text_width > max_width:  # 简单的文本分割逻辑，一行塞不下就断开
                    n = text_width // max_width
                    cut_pos = max(1, int(len(token) // n))
                    split_tokens[-1] = token[:cut_pos]
                    draw_width = _text_size(split_tokens[-1], font=text.font)[0]

                    while draw_width > max_width and cut_pos > 1:  # 微调，保证不溢出
                        cut_pos -= 1
                        split_tokens[-1] = token[:cut_pos]
                        draw_width = _text_size(split_tokens[-1], font=text.font)[0]

                    if draw_width > max_width:
                        split_tokens[-1] = ""
                    split_tokens.append("")
                    token = token[cut_pos:]
                    text_width -= draw_width
                    if text_width <= max_width:  # 拆开字偶后，剩余文本的实际宽度可能改变
                        text_width = _text_size(token, text.font)[0]

                split_tokens[-1] = token
                line_width = text_width

        return [split for split in split_tokens if len(split) > 0]

    for line in text.content.split("\n"):
        if line.strip():
            yield from _split_long_token(line)
        else:
            yield ""


def draw_text(image: pixie.Image | None, text: StyledString, x: int, y: int,
              draw: bool = True) -> int:
    """
    绘制文本

    :param image            目标图片
    :param text             包装后的文本内容
    :param x                文本左上角的横坐标
    :param y                文本左上角的纵坐标
    :param draw             是否绘制
    :return                 文本基线的高度
    """

    if draw and image is None:
        raise RuntimeError('Image should not be None for drawing.')

    text.max_width = text.max_width if text.max_width != -1 else _MAX_WIDTH
    if text.max_width <= 0:
        return y + text.padding_bottom
    offset = 0

    step = int(text.font.layout_bounds("A").y * text.line_multiplier)
    for line in _lines(text, text.max_width):
        if line and draw and image:
            image.fill_text(text.font, line, pixie.translate(x, y + offset))
        offset += step

    return y + offset + text.padding_bottom
