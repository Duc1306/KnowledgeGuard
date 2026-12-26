"""Đọc thẻ XML của Word, dùng chung cho các module đọc `.docx`."""

from xml.etree.ElementTree import Element


def name(node: Element) -> str:
    """Tên thẻ không kèm không gian tên, vì Word có hai bộ không gian tên cho cùng một định dạng."""
    return node.tag.rpartition("}")[2] if isinstance(node.tag, str) else ""


def child(node: Element | None, *path: str) -> Element | None:
    for step in path:
        node = next((item for item in node if name(item) == step), None) if node is not None else None
    return node


def attribute(node: Element | None, wanted: str) -> str | None:
    if node is None:
        return None
    return next((value for key, value in node.attrib.items() if key.rpartition("}")[2] == wanted), None)


def value(node: Element | None, *path: str) -> str | None:
    return attribute(child(node, *path), "val")


def is_on(node: Element | None, wanted: str) -> bool | None:
    """Thuộc tính bật tắt của Word. None nghĩa là không ghi."""
    flag = child(node, wanted)
    return None if flag is None else attribute(flag, "val") not in ("0", "false", "off")


def characters(node: Element) -> str:
    match name(node):
        case "t":
            return node.text or ""
        case "tab":
            return " "
        case "noBreakHyphen":
            return "-"
        case "br" | "cr":
            return "" if attribute(node, "type") in ("page", "column") else "\n"
    return ""
