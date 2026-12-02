"""Minimal YAML reader for Unity's serialized text assets.

Unity writes YAML with a small, predictable subset: block mappings, block
sequences, flow mappings/sequences, quoted scalars and scalars.  PyYAML is not
bundled with Blender, so this module implements just that subset and keeps
Unity's 32 character GUIDs as strings.

The parser is intentionally read-only and never executes anything from the
project being inspected.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable


class YamlError(ValueError):
    """Raised when a Unity YAML document cannot be parsed."""


_HEADER_RE = re.compile(r"^--- !u!(\d+) &(-?\d+)(?: stripped)?\s*$", re.MULTILINE)
_GUID_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(
    r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$"
)


@dataclass(frozen=True)
class Document:
    class_id: int
    file_id: int
    type_name: str
    data: dict[str, Any]

    @property
    def body(self) -> dict[str, Any]:
        value = self.data.get(self.type_name)
        return value if isinstance(value, dict) else {}


def parse_file(path: str, class_ids: Iterable[int] | None = None) -> list[Document]:
    with open(path, "rb") as probe:
        head = probe.read(16)
    if b"\x00" in head:
        raise YamlError(
            "资源采用 Unity 二进制序列化，无法读取；请在 Unity 的 "
            "Project Settings > Editor > Asset Serialization 中改为 Force Text。"
        )
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        return parse_text(handle.read(), class_ids=class_ids)


def parse_text(text: str, class_ids: Iterable[int] | None = None) -> list[Document]:
    """Parse all ``--- !u!<class> &<fileID>`` documents in *text*.

    When *class_ids* is given only those Unity classes are parsed; the others
    are skipped without touching their bodies.  This keeps large prefabs fast.
    """
    wanted = set(class_ids) if class_ids is not None else None
    matches = list(_HEADER_RE.finditer(text))
    if not matches:
        # Metadata files have no document header.  Return one synthetic doc.
        data = _parse_mapping_text(text)
        if not data:
            return []
        type_name = next(iter(data))
        return [Document(0, 0, type_name, data)]

    documents: list[Document] = []
    for index, match in enumerate(matches):
        class_id = int(match.group(1))
        if wanted is not None and class_id not in wanted:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body_text = text[match.end():end]
        data = _parse_mapping_text(body_text)
        if not data:
            continue
        type_name = next(iter(data))
        documents.append(Document(class_id, int(match.group(2)), type_name, data))
    return documents


def parse_meta(path: str) -> dict[str, Any]:
    """Parse a ``.meta`` file into a plain dictionary (no document headers)."""
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        return _parse_mapping_text(handle.read())


def read_meta_guid(path: str) -> str:
    """Read the GUID from a .meta file without parsing the whole importer block."""
    try:
        with open(path, "rb") as handle:
            chunk = handle.read(4096)
        text = chunk.decode("utf-8-sig", errors="ignore")
        match = re.search(r"^guid:\s*([0-9a-fA-F]{32})\s*$", text, re.MULTILINE)
        if match:
            return match.group(1).lower()
    except OSError:
        return ""
    # Some importers put other data before the guid; fall back to a full read.
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            match = re.search(
                r"^guid:\s*([0-9a-fA-F]{32})\s*$", handle.read(), re.MULTILINE
            )
        return match.group(1).lower() if match else ""
    except OSError:
        return ""


def _parse_mapping_text(text: str) -> dict[str, Any]:
    lines = _prepare_lines(text)
    if not lines:
        return {}
    value, index = _parse_mapping(lines, 0, lines[0][0])
    # Ignore trailing malformed content instead of failing a whole asset.
    return value


def _prepare_lines(text: str) -> list[tuple[int, str, int]]:
    lines: list[tuple[int, str, int]] = []
    for number, raw in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
        if not raw.strip():
            continue
        expanded = raw.expandtabs(8)
        stripped = expanded.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("%YAML") or stripped.startswith("%TAG"):
            continue
        if stripped.startswith("---"):
            # A stray document header inside the body: stop at it.
            break
        indent = len(expanded) - len(stripped)
        lines.append((indent, _strip_comment(stripped).rstrip(), number + 1))
    lines = [line for line in lines if line[1].strip()]
    return _join_flow_continuations(lines)


def _flow_balance(text: str) -> int:
    """Count unclosed ``{`` / ``[`` outside quoted strings."""
    depth = 0
    quote = ""
    escaped = False
    for char in text:
        if quote == '"':
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quote = ""
            continue
        if quote == "'":
            if char == "'":
                quote = ""
            continue
        if char in {'"', "'"}:
            quote = char
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
    return depth


def _join_flow_continuations(
    lines: list[tuple[int, str, int]]
) -> list[tuple[int, str, int]]:
    """Unity wraps long ``{fileID: ..., guid: ...}`` mappings over lines.

    Join those physical lines before parsing.  Block mappings/sequences are not
    touched because they have no unclosed flow bracket.
    """
    result: list[tuple[int, str, int]] = []
    index = 0
    total = len(lines)
    while index < total:
        indent, content, number = lines[index]
        depth = _flow_balance(content)
        if depth > 0:
            parts = [content]
            next_index = index + 1
            while next_index < total and depth > 0:
                next_indent, next_content, _ = lines[next_index]
                if next_indent <= indent:
                    break
                parts.append(next_content)
                depth += _flow_balance(next_content)
                next_index += 1
            content = " ".join(parts)
            index = next_index
        else:
            index += 1
        result.append((indent, content, number))
    return result


def _strip_comment(text: str) -> str:
    quote = ""
    escaped = False
    for index, char in enumerate(text):
        if quote == '"':
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quote = ""
            continue
        if quote == "'":
            if char == "'":
                quote = ""
            continue
        if char in {'"', "'"}:
            quote = char
            continue
        if char == "#" and (index == 0 or text[index - 1].isspace()):
            return text[:index]
    return text


def _parse_mapping(
    lines: list[tuple[int, str, int]], index: int, indent: int
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    total = len(lines)
    while index < total:
        line_indent, content, line_number = lines[index]
        if line_indent < indent:
            break
        if line_indent > indent:
            # Belongs to a value we already consumed; be tolerant.
            index += 1
            continue
        if content == "-" or content.startswith("- "):
            break
        pair = _split_pair(content)
        if pair is None:
            index += 1
            continue
        key, rest = pair
        index += 1
        if rest == "":
            child, index = _parse_child(lines, index, indent, line_number)
            result[key] = child
        elif rest in {"|", "|-", "|+", ">", ">-", ">+"}:
            child, index = _parse_block_scalar(lines, index, indent, rest)
            result[key] = child
        else:
            result[key] = _parse_value(rest, line_number)
    return result, index


def _parse_child(
    lines: list[tuple[int, str, int]], index: int, parent_indent: int, line_number: int
) -> tuple[Any, int]:
    total = len(lines)
    while index < total:
        line_indent, content, _ = lines[index]
        is_sequence = content == "-" or content.startswith("- ")
        if line_indent < parent_indent:
            return None, index
        # Unity commonly writes "indentless" sequences: the dash is aligned with
        # the key that owns it (m_TexEnvs: followed by "- _BumpMap:" at the same
        # indentation).
        if line_indent == parent_indent and not is_sequence:
            return None, index
        if is_sequence:
            return _parse_sequence(lines, index, line_indent)
        return _parse_mapping(lines, index, line_indent)
    return None, index


def _parse_sequence(
    lines: list[tuple[int, str, int]], index: int, indent: int
) -> tuple[list[Any], int]:
    result: list[Any] = []
    total = len(lines)
    while index < total:
        line_indent, content, line_number = lines[index]
        if line_indent < indent:
            break
        if line_indent != indent or not (content == "-" or content.startswith("- ")):
            break
        rest = content[1:]
        stripped = rest.lstrip(" ")
        content_indent = indent + 1 + (len(rest) - len(stripped))
        index += 1
        if not stripped:
            child, index = _parse_child(lines, index, indent, line_number)
            result.append(child)
            continue

        if stripped[0] in "{[":
            result.append(_parse_value(stripped, line_number))
            continue

        pair = _split_pair(stripped)
        if pair is None:
            result.append(_parse_value(stripped, line_number))
            continue

        key, value_text = pair
        item: dict[str, Any] = {}
        if value_text == "":
            child, index = _parse_child(lines, index, content_indent, line_number)
            item[key] = child
        elif value_text in {"|", "|-", "|+", ">", ">-", ">+"}:
            child, index = _parse_block_scalar(lines, index, content_indent, value_text)
            item[key] = child
        else:
            item[key] = _parse_value(value_text, line_number)

        # Remaining keys of this sequence item are indented to the key column.
        while index < total:
            next_indent, next_content, next_number = lines[index]
            if next_indent < content_indent:
                break
            if next_indent > content_indent:
                index += 1
                continue
            if next_content == "-" or next_content.startswith("- "):
                break
            next_pair = _split_pair(next_content)
            if next_pair is None:
                index += 1
                continue
            next_key, next_rest = next_pair
            index += 1
            if next_rest == "":
                child, index = _parse_child(lines, index, content_indent, next_number)
                item[next_key] = child
            elif next_rest in {"|", "|-", "|+", ">", ">-", ">+"}:
                child, index = _parse_block_scalar(lines, index, content_indent, next_rest)
                item[next_key] = child
            else:
                item[next_key] = _parse_value(next_rest, next_number)
        result.append(item)
    return result, index


def _split_pair(text: str) -> tuple[str, str] | None:
    quote = ""
    escaped = False
    for index, char in enumerate(text):
        if quote == '"':
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quote = ""
            continue
        if quote == "'":
            if char == "'":
                quote = ""
            continue
        if char in {'"', "'"}:
            quote = char
            continue
        if char == ":":
            key = text[:index].strip()
            if not key:
                return None
            return key, text[index + 1:].strip()
    return None


def _parse_value(text: str, line_number: int = 0) -> Any:
    text = text.strip()
    if not text:
        return None
    if text[0] in "{[":
        parser = _FlowParser(text, line_number)
        value = parser.parse_value()
        parser.skip_spaces()
        if parser.index != len(text):
            raise YamlError(
                f"无法解析第 {line_number} 行的内联 YAML：{text!r}"
            )
        return value
    if text[0] == '"':
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return _unescape_double_quoted(text, line_number)
    if text[0] == "'":
        if len(text) < 2 or text[-1] != "'":
            raise YamlError(f"第 {line_number} 行的单引号字符串未闭合")
        return text[1:-1].replace("''", "'")
    return _parse_scalar(text)


def _parse_scalar(text: str) -> Any:
    value = text.strip()
    if value in {"~", "null", "Null", "NULL"}:
        return None
    if value in {"true", "True", "TRUE"}:
        return True
    if value in {"false", "False", "FALSE"}:
        return False
    if _GUID_RE.match(value):
        return value.lower()
    if _INT_RE.match(value):
        try:
            return int(value, 10)
        except ValueError:
            return value
    if _FLOAT_RE.match(value) and any(char in value for char in ".eE"):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def _parse_block_scalar(
    lines: list[tuple[int, str, int]], index: int, parent_indent: int, style: str
) -> tuple[str, int]:
    collected: list[str] = []
    total = len(lines)
    while index < total:
        line_indent, content, _ = lines[index]
        if line_indent <= parent_indent:
            break
        collected.append(content)
        index += 1
    separator = "\n" if style.startswith("|") else " "
    text = separator.join(collected)
    if not style.endswith("-"):
        text += "\n"
    return text, index


def _unescape_double_quoted(text: str, line_number: int) -> str:
    if len(text) < 2 or not text.endswith('"'):
        raise YamlError(f"第 {line_number} 行的双引号字符串未闭合")
    body = text[1:-1]
    try:
        return body.encode("utf-8").decode("unicode_escape")
    except UnicodeDecodeError as exc:
        raise YamlError(f"第 {line_number} 行的字符串转义无效：{exc}") from exc


class _FlowParser:
    def __init__(self, text: str, line_number: int = 0):
        self.text = text
        self.length = len(text)
        self.index = 0
        self.line_number = line_number

    def error(self, message: str) -> YamlError:
        return YamlError(f"第 {self.line_number} 行：{message}（{self.text!r}）")

    def skip_spaces(self) -> None:
        while self.index < self.length and self.text[self.index].isspace():
            self.index += 1

    def parse_value(self) -> Any:
        self.skip_spaces()
        if self.index >= self.length:
            return None
        char = self.text[self.index]
        if char == "{":
            return self.parse_mapping()
        if char == "[":
            return self.parse_sequence()
        if char == '"':
            return self.parse_double_quoted()
        if char == "'":
            return self.parse_single_quoted()
        return self.parse_bare()

    def parse_mapping(self) -> dict[str, Any]:
        self.index += 1  # {
        result: dict[str, Any] = {}
        self.skip_spaces()
        if self.index < self.length and self.text[self.index] == "}":
            self.index += 1
            return result
        while self.index < self.length:
            key = self.parse_key()
            self.skip_spaces()
            if self.index >= self.length or self.text[self.index] != ":":
                raise self.error(f"内联映射缺少冒号：{key!r}")
            self.index += 1
            result[key] = self.parse_value()
            self.skip_spaces()
            if self.index < self.length and self.text[self.index] == ",":
                self.index += 1
                self.skip_spaces()
                if self.index < self.length and self.text[self.index] == "}":
                    self.index += 1
                    return result
                continue
            if self.index < self.length and self.text[self.index] == "}":
                self.index += 1
                return result
            raise self.error("内联映射未闭合")
        raise self.error("内联映射未闭合")

    def parse_sequence(self) -> list[Any]:
        self.index += 1  # [
        result: list[Any] = []
        self.skip_spaces()
        if self.index < self.length and self.text[self.index] == "]":
            self.index += 1
            return result
        while self.index < self.length:
            result.append(self.parse_value())
            self.skip_spaces()
            if self.index < self.length and self.text[self.index] == ",":
                self.index += 1
                self.skip_spaces()
                if self.index < self.length and self.text[self.index] == "]":
                    self.index += 1
                    return result
                continue
            if self.index < self.length and self.text[self.index] == "]":
                self.index += 1
                return result
            raise self.error("内联序列未闭合")
        raise self.error("内联序列未闭合")

    def parse_key(self) -> str:
        self.skip_spaces()
        if self.index >= self.length:
            raise self.error("缺少键")
        if self.text[self.index] == '"':
            return str(self.parse_double_quoted())
        if self.text[self.index] == "'":
            return str(self.parse_single_quoted())
        start = self.index
        while self.index < self.length and self.text[self.index] not in ":,{}[]":
            self.index += 1
        return self.text[start:self.index].strip()

    def parse_double_quoted(self) -> str:
        if self.text[self.index] != '"':
            raise self.error("不是双引号字符串")
        start = self.index
        self.index += 1
        escaped = False
        while self.index < self.length:
            char = self.text[self.index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                self.index += 1
                raw = self.text[start:self.index]
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return _unescape_double_quoted(raw, self.line_number)
            self.index += 1
        raise self.error("双引号字符串未闭合")

    def parse_single_quoted(self) -> str:
        if self.text[self.index] != "'":
            raise self.error("不是单引号字符串")
        self.index += 1
        parts: list[str] = []
        while self.index < self.length:
            char = self.text[self.index]
            if char == "'":
                if self.index + 1 < self.length and self.text[self.index + 1] == "'":
                    parts.append("'")
                    self.index += 2
                    continue
                self.index += 1
                return "".join(parts)
            parts.append(char)
            self.index += 1
        raise self.error("单引号字符串未闭合")

    def parse_bare(self) -> Any:
        start = self.index
        while self.index < self.length and self.text[self.index] not in ",}]":
            self.index += 1
        return _parse_scalar(self.text[start:self.index].strip())
