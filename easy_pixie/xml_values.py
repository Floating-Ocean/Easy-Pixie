"""组件共用的 XML 字面量转换函数"""


def boolean(value):
    """布尔属性须显式填写 true 或 false"""
    if value not in ("true", "false"):
        raise ValueError(f"无效布尔值 {value!r}")
    return value == "true"


def dimension(value):
    """固定像素值或布局尺寸关键字"""
    return value if value in ("wrap_content", "match_parent") else int(value)


def edges(value):
    """将内外边距转换为单个值或一组值"""
    values = tuple(map(int, value.split()))
    return values[0] if len(values) == 1 else values


def words(value):
    """供已编译模板共用的只读颜色或标签序列"""
    return tuple(value.split())
