"""Makes plain markup into SVG that stands on its own.

A drawing in a chat leans on the page around it: ``currentColor``, ``width="100%"`` and
the page's font. It may also still use JSX's names, such as ``strokeWidth``.
"""

import re
from collections.abc import Iterable, Set
from dataclasses import dataclass

from genui_svg_render._entities import NAMED_CHARACTERS
from genui_svg_render._errors import ExprError, RefusalCode
from genui_svg_render._raw_sections import RawSections, read_doctype
from genui_svg_render._renderer import ATTRIBUTE_ESCAPES, kebab_case
from genui_svg_render._template import MAX_MARKUP, STARTS_TAG
from genui_svg_render._text import WHITESPACE
from genui_svg_render._text import WHITESPACE_CLASS as SPACE

# SVG attributes that really have capitals; any other such name is JSX's.
_ATTRIBUTES_WITH_CAPITALS = frozenset(
    {
        "viewBox",
        "preserveAspectRatio",
        "gradientUnits",
        "gradientTransform",
        "patternUnits",
        "patternContentUnits",
        "patternTransform",
        "markerWidth",
        "markerHeight",
        "markerUnits",
        "refX",
        "refY",
        "clipPathUnits",
        "maskUnits",
        "maskContentUnits",
        "spreadMethod",
        "startOffset",
        "textLength",
        "lengthAdjust",
        "pathLength",
        "stdDeviation",
        "baseFrequency",
        "numOctaves",
        "kernelMatrix",
        "kernelUnitLength",
        "tableValues",
        "filterUnits",
        "primitiveUnits",
        "attributeName",
        "attributeType",
        "calcMode",
        "keyTimes",
        "keySplines",
        "keyPoints",
        "repeatCount",
        "repeatDur",
        "diffuseConstant",
        "specularConstant",
        "specularExponent",
        "surfaceScale",
        "targetX",
        "targetY",
        "xChannelSelector",
        "yChannelSelector",
        "limitingConeAngle",
        "pointsAtX",
        "pointsAtY",
        "pointsAtZ",
        "edgeMode",
        "stitchTiles",
        "requiredExtensions",
        "systemLanguage",
        # In SVG 1.1 and SVG Tiny 1.2; SVG 2 dropped most of these.
        "baseProfile",
        "contentScriptType",
        "contentStyleType",
        "externalResourcesRequired",
        "filterRes",
        "glyphRef",
        "preserveAlpha",
        "requiredFeatures",
        "requiredFonts",
        "requiredFormats",
        "viewTarget",
        "zoomAndPan",
    }
)

# JSX names whose SVG name is not just the one with dashes.
_RENAMED = {
    "className": "class",
    "htmlFor": "for",
    "onDoubleClick": "ondblclick",
    "panose1": "panose-1",
    "xlinkActuate": "xlink:actuate",
    "xlinkArcrole": "xlink:arcrole",
    "xlinkHref": "href",
    "xlinkRole": "xlink:role",
    "xlinkShow": "xlink:show",
    "xlinkTitle": "xlink:title",
    "xlinkType": "xlink:type",
    "xmlBase": "xml:base",
    "xmlLang": "xml:lang",
    "xmlSpace": "xml:space",
    "xmlnsXlink": "xmlns:xlink",
}

# JSX names that HTML writes as one lowercase word, with no dash. SVG's elements share
# the first few; the others are for HTML in a <foreignObject>.
_ONE_WORD = frozenset(
    {
        "autoFocus",
        "crossOrigin",
        "fetchPriority",
        "hrefLang",
        "referrerPolicy",
        "tabIndex",
        "accessKey",
        "autoComplete",
        "autoPlay",
        "cellPadding",
        "cellSpacing",
        "colSpan",
        "contentEditable",
        "dateTime",
        "inputMode",
        "maxLength",
        "minLength",
        "noValidate",
        "playsInline",
        "readOnly",
        "rowSpan",
        "spellCheck",
        "srcDoc",
        "srcSet",
        "useMap",
    }
)

# The start of an event's name in JSX, such as onClick, which HTML and SVG write in
# small letters.
_EVENT_NAME = re.compile("on[A-Z]")

# A small letter followed by a capital, the sign of a JSX name.
_HAS_CAPITALS = re.compile("[a-z][A-Z]")

# An opening tag: its name, then the rest up to its end. A quoted value is taken whole,
# so that a ">" inside one does not end the tag. A closing tag has no attributes and
# does not match.
_TAG = re.compile(
    r"<([a-zA-Z][A-Za-z0-9_:-]*+)"
    r"""((?:[^<>"']++|"[^"]*+"|'[^']*+')*+)>"""
)

# One attribute: the space before it, its name, and its value when it has one, in either
# quotes or none. Taking the value too means that nothing inside one is ever taken for
# an attribute.
_ATTRIBUTE = re.compile(
    rf"([{SPACE}]*+)([^{SPACE}=/\"'<>]++)"
    rf"(?:([{SPACE}]*+=[{SPACE}]*+)"
    rf"""(?:"([^"]*+)"|'([^']*+)'|([^{SPACE}=/"'<>]++)))?"""
)

# A name XML allows for an attribute, with the prefix before its ":" when it has one.
_XML_NAME = re.compile(
    "(?:([A-Za-z_][A-Za-z0-9_.-]*+):)?[A-Za-z_][A-Za-z0-9_.-]*+",
)

# Where markup says what a prefix stands for, as in xmlns:inkscape="…".
_PREFIX_DECLARATION = re.compile(
    rf"[{SPACE}]xmlns:([A-Za-z0-9_.-]++)[{SPACE}]*+=",
)

# The prefixes that need no declaration in the markup: XML's own, and the one that
# make_standalone adds.
_KNOWN_PREFIXES = frozenset({"xml", "xmlns", "xlink"})

# XML allows nothing before its declaration, not even an empty line.
_SPACE_BEFORE_DECLARATION = re.compile(rf"\A[{SPACE}]++(?=<\?xml[{SPACE}])")

# In a comment, a dash that another one or the comment's end follows.
_CROWDED_DASH = re.compile(r"-(?=-|\Z)")

# What can't start an attribute, with the space before it.
_STRAY_MARK = re.compile(rf"[{SPACE}]*+[\s\S]")

# What XML allows nowhere, not even as a "&#…;".
# The table is for str.translate(), which leaves out a character that stands for None.
_FORBIDDEN_IN_XML = dict.fromkeys(
    (*range(0x09), 0x0B, 0x0C, *range(0x0E, 0x20), 0xFFFE, 0xFFFF)
)

# One half of a surrogate pair without the other.
_HALF_CHARACTER = re.compile(
    "[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]"
)

# Shown in place of half a character, as a browser does.
_REPLACEMENT_CHARACTER = "\ufffd"

# An "&", with the rest of the "&#176;", "&#xb0;" or "&deg;" it starts, if it does.
_AMPERSAND = re.compile(
    r"&(?:#([0-9]++);|#x([0-9a-fA-F]++);|([A-Za-z_][A-Za-z0-9_.:-]*+);)?"
)

# The names every XML reader knows, which stay as they are.
_XML_NAMES = frozenset({"amp", "lt", "gt", "quot", "apos"})

# The name of a root, which may have a prefix, as in <svg:svg>.
_ROOT_NAME = re.compile(r"(?:.*:)?svg")

# A size in percent, which only meant something inside the chat's column.
_PERCENT = re.compile(rf"[{SPACE}]*+[0-9.]*+%[{SPACE}]*+")

_LAST_CODE_POINT = 0x10FFFF


@dataclass(frozen=True, kw_only=True)
class SvgOptions:
    """How a drawing on its own should look in place of the chat page.

    Attributes:
        ink: What ``currentColor`` stands for, the color of the page's text. The default
            is a dark gray, readable on white.
        font: The font for text that names none. The default is a list of system fonts,
            close to the chat page's; without one, SVG text falls back to a serif font.

    """

    ink: str = "#1f2937"
    font: str = (
        "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"
    )


@dataclass(frozen=True, slots=True)
class _Attribute:
    """One attribute, in the parts it is written from.

    Attributes:
        space: The space before it, kept so that a drawing keeps its layout.
        name: Its SVG name.
        equals: The ``=`` with any space around it.
        quote: The quote on both sides of its value.
        value: Its value, already as XML wants it.

    """

    space: str
    name: str
    equals: str
    quote: str
    value: str


@dataclass(frozen=True, slots=True)
class _Tag:
    """An opening tag.

    Attributes:
        name: Its name.
        attributes: Its attributes, by their SVG name.
        end: The space and ``/`` before its ``>``.

    """

    name: str
    attributes: dict[str, _Attribute]
    end: str

    def written(self) -> str:
        """Give the tag as markup.

        Returns:
            The whole tag, from its ``<`` to its ``>``.

        """
        attributes = "".join(
            f"{each.space}{each.name}{each.equals}{each.quote}{each.value}{each.quote}"
            for each in self.attributes.values()
        )
        return f"<{self.name}{attributes}{self.end}>"


def make_standalone(svg: str, ink: str, font: str) -> str:
    """Turn literal markup into SVG that needs nothing around it.

    CDATA, processing instructions and a document type are kept as they are, and a
    comment too, but for a space between two dashes. Tags that don't match each other,
    or whose names have a prefix nothing declares, are not repaired.

    Args:
        svg: The markup.
        ink: As in ``SvgOptions``.
        font: As in ``SvgOptions``.

    Returns:
        SVG that every XML reader accepts. JSX's names are SVG's, and each tag has a
        name only once. HTML's named characters are the character itself. Any other
        ``&``, a ``<`` that starts no tag, and a ``]]>`` in text are escaped. Characters
        XML forbids, attributes whose name it cannot read, and space before an XML
        declaration are gone. The root, the first ``<svg>``, has a namespace, a color, a
        font and no size in percent. A color or font the drawing chose itself stays. It
        can be a few times longer than the markup, since an ``&`` alone becomes five
        characters.

    Raises:
        ExprError: If the markup is too large.

    """
    if len(svg) > MAX_MARKUP:
        raise ExprError("The drawing is too large", RefusalCode.TOO_LARGE)
    source = _SPACE_BEFORE_DECLARATION.sub("", _only_xml_characters(svg))
    raw_sections = RawSections(source)
    declared: set[str] = set()
    prefixes = _KNOWN_PREFIXES.union(_PREFIX_DECLARATION.findall(source))
    pieces: list[str] = []
    # The root is finished at the end, once every tag has been seen.
    root: _Tag | None = None
    root_index = 0
    uses_xlink = False

    position = 0
    while position < len(source):
        if source[position] != "<":
            found = source.find("<", position)
            end = len(source) if found < 0 else found
            text = _with_xml_entities(source[position:end], declared)
            pieces.append(text.replace("]]>", "]]&gt;"))
            position = end
            continue

        end = raw_sections.end_of(position)
        if end > position:
            raw = source[position:end]
            if raw.startswith("<!DOCTYPE"):
                declared.update(read_doctype(raw, 0).entities)
            pieces.append(_xml_comment(raw) if raw.startswith("<!--") else raw)
            position = end
            continue

        match = _TAG.match(source, position)
        if match is None:
            # A closing tag, or one that never ends, is kept as it is. Any other "<" is
            # text.
            pieces.append("<" if STARTS_TAG.match(source, position) else "&lt;")
            position += 1
            continue
        position = match.end()
        name, inside = match.groups()
        # The space and "/" at the end stay after whatever is added.
        written = inside.removesuffix("/").rstrip(WHITESPACE)
        attributes = _read_attributes(written, declared, prefixes)
        tag = _Tag(name, attributes, inside[len(written) :])
        uses_xlink = uses_xlink or _uses_xlink(tag.attributes)
        if root is None and _ROOT_NAME.fullmatch(name):
            root, root_index = tag, len(pieces)
        pieces.append(tag.written())

    if root is not None:
        _complete_root(root.attributes, ink, font, uses_xlink=uses_xlink)
        pieces[root_index] = root.written()
    return "".join(pieces)


def _xml_comment(comment: str) -> str:
    """Write a comment as XML allows it.

    Args:
        comment: The whole comment. HTML and JSX allow dashes anywhere in it, so a
            heading such as ``<!-- ---- axes ---- -->`` is common.

    Returns:
        It with a space between two dashes, and after one at its end.

    """
    inside = comment.removeprefix("<!--").removesuffix("-->")
    return f"<!--{_CROWDED_DASH.sub('- ', inside)}-->"


def _uses_xlink(names: Iterable[str]) -> bool:
    """Say whether one of some attributes needs the xlink namespace.

    Args:
        names: Their names.

    Returns:
        Whether one does.

    """
    return any(name.startswith("xlink:") for name in names)


def _complete_root(
    attributes: dict[str, _Attribute], ink: str, font: str, *, uses_xlink: bool
) -> None:
    """Give the root what the drawing did not set itself, and take a size in percent.

    Args:
        attributes: The root's attributes, which this changes.
        ink: As in ``SvgOptions``.
        font: As in ``SvgOptions``.
        uses_xlink: Whether an attribute of the drawing needs the xlink namespace.

    """
    for size in ("width", "height"):
        if size in attributes and _PERCENT.fullmatch(attributes[size].value):
            del attributes[size]

    needed = {"xmlns": "http://www.w3.org/2000/svg"}
    if uses_xlink:
        needed["xmlns:xlink"] = "http://www.w3.org/1999/xlink"
    needed["color"] = ink.translate(ATTRIBUTE_ESCAPES)
    needed["font-family"] = font.translate(ATTRIBUTE_ESCAPES)
    for name, value in needed.items():
        attributes.setdefault(name, _Attribute(" ", name, "=", '"', value))


def _only_xml_characters(text: str) -> str:
    """Take out the characters XML forbids, and replace half characters.

    Args:
        text: Any text, as UTF-16 units.

    Returns:
        Text that XML accepts, and that can be written as UTF-8.

    """
    if text.isprintable():
        return text
    allowed = text.translate(_FORBIDDEN_IN_XML)
    return _HALF_CHARACTER.sub(_REPLACEMENT_CHARACTER, allowed)


def _is_allowed_in_xml(digits: str, radix: int) -> bool:
    """Say whether XML allows the character with a code.

    Args:
        digits: The code, as the drawing wrote it.
        radix: 10 or 16.

    Returns:
        Whether it does.

    """
    significant = digits.lstrip("0") or "0"
    # The last code has seven digits. Python refuses to read thousands of them.
    if len(significant) > len(str(_LAST_CODE_POINT)):
        return False
    code = int(significant, radix)
    return code <= _LAST_CODE_POINT and _only_xml_characters(chr(code)) == chr(code)


def _with_xml_entities(text: str, declared: Set[str]) -> str:
    """Make every ``&`` in some text or an attribute value right for XML.

    Args:
        text: The text, as the markup has it.
        declared: The names the drawing's own document type declares.

    Returns:
        The text. HTML's named characters, which JSX allows, are the character itself.
        An ``&`` that starts nothing XML knows is escaped, and a number XML forbids is
        left out.

    """

    def replace(match: re.Match[str]) -> str:
        """Write one ``&`` with whatever it starts.

        Args:
            match: A match of ``_AMPERSAND``.

        Returns:
            What to put in its place.

        """
        whole = match.group()
        decimal, hexadecimal, name = match.groups()
        if decimal or hexadecimal:
            is_allowed = _is_allowed_in_xml(
                decimal or hexadecimal, 10 if decimal else 16
            )
            return whole if is_allowed else ""
        if name in _XML_NAMES or name in declared:
            return whole
        return NAMED_CHARACTERS.get(name) or f"&amp;{whole[1:]}"

    return _AMPERSAND.sub(replace, text)


def _read_attributes(
    source: str, declared: Set[str], prefixes: Set[str]
) -> dict[str, _Attribute]:
    """Read a tag's attributes, with SVG names and values XML accepts.

    Args:
        source: What the tag has between its name and its end.
        declared: The names the drawing's own document type declares.
        prefixes: The prefixes an attribute may have.

    Returns:
        The attributes by their SVG name. One without a value means true, as in JSX.
        When two have the same name, which XML forbids, the last wins, also as in JSX;
        but the old ``xlinkHref`` never replaces an ``href``, as SVG 2 says. One whose
        name XML cannot read is left out: a single ``5="a"``, ``@click`` or prefix that
        nothing declares would keep every reader from opening the whole file, and none
        of them means anything in SVG.

    """
    attributes: dict[str, _Attribute] = {}
    position = 0
    while position < len(source):
        match = _ATTRIBUTE.match(source, position)
        if match is None:
            # A stray mark, such as a quote with no name: it can't be kept in XML. The
            # space before it goes too, or it would be read again for each character.
            stray = _STRAY_MARK.match(source, position)
            position = stray.end() if stray else len(source)
            continue
        position = match.end()
        space, written_as, equals, double, single, bare = match.groups()
        name = _svg_name(written_as)
        xml_name = _XML_NAME.fullmatch(name)
        if xml_name is None or (xml_name[1] or "xml") not in prefixes:
            continue
        value = next((v for v in (double, single, bare) if v is not None), "true")
        earlier = attributes.get(name)
        if earlier is not None and written_as == "xlinkHref":
            continue
        attributes[name] = _Attribute(
            # One written right after another's value needs the space XML asks for.
            earlier.space if earlier else space or " ",
            name,
            equals or "=",
            '"' if single is None else "'",
            # A "<" in a quoted value is fine in JSX and HTML but not in XML.
            _with_xml_entities(value, declared).replace("<", "&lt;"),
        )
    return attributes


def _svg_name(name: str) -> str:
    """Give the SVG name of an attribute.

    Args:
        name: The name in the markup, which may be JSX's.

    Returns:
        The SVG name. One with a prefix, such as an editor's
        ``inkscape:connectorCurvature``, belongs to another format and stays.

    """
    if name in _RENAMED:
        return _RENAMED[name]
    if name in _ONE_WORD or _EVENT_NAME.match(name):
        return name.lower()
    is_svg = name in _ATTRIBUTES_WITH_CAPITALS or ":" in name
    return name if is_svg or not _HAS_CAPITALS.search(name) else kebab_case(name)
