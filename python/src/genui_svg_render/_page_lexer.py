"""Tells text from markup in the tags and braces of a page.

Around the drawings of an answer stand parts of a page, such as ``<Card title="…">`` and
``{rows.map(row => <p>{row}</p>)}``. Their texts in quotes, template literals, regular
expressions and comments can hold anything, an ``<svg>`` or a brace included, and none
of it means what it says elsewhere. This module finds those parts, so that the reader of
an answer (``_answer.py``) can pass over them.

It reads the words and signs of JavaScript, JSX and Svelte, and knows just enough of
their grammar to tell where a value can stand. That serves two purposes. It tells a text
from an apostrophe and a regular expression from a division. And it tells an expression
from a sentence: an answer is text, in which a person writes ``{`` or ``<`` for other
reasons, and there two words stand side by side, which in an expression they never do.
Such a brace or tag is given up, and everything in it counts as the plain text it is.

So most mistakes here leave a drawing in the list. One can also take a drawing out, when
a sentence happens to be right code: in ``Type '{' <svg>…</svg> and '}' after it.`` the
brace holds the text ``' <svg>…</svg> and '``.

Time: one try goes over each character a few times at most. A pattern here takes what it
matched, or it fails within a few characters. Those that could read far and then fail
are built so that they can't: each says how. But a try that fails as a whole was for
nothing, and the next one may start right after its first character. So every try is
charged to the answer's ``LookAhead``, up to the last character it has looked at.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

from genui_svg_render._look_ahead import LookAhead
from genui_svg_render._text import LINE_BREAK_CLASS, WHITESPACE_CLASS


@dataclass(slots=True)
class _Code:
    """Code in brackets, or in the ``${…}`` of a template literal.

    Attributes:
        start: Where its bracket is.
        closer: The bracket that ends it.
        is_body: Whether it can hold statements or the keys of an object: a ``{`` inside
            an expression can, and one of the page can't.
        is_head: Whether it is the head of a statement, as in ``if (…)``. What follows
            it is the next statement, and not something that goes on with a value.
        questions: How many ``?`` in it still wait for their ``:``.

    """

    start: int
    closer: str
    is_body: bool
    is_head: bool = False
    questions: int = 0


@dataclass(frozen=True, slots=True)
class _Template:
    """The text of a template literal.

    Attributes:
        start: Where its backtick is.

    """

    start: int


@dataclass(slots=True)
class _Tag:
    """A tag, from its name to its ``>``.

    Attributes:
        name: Its name.
        is_separated: Whether the next attribute may start here: space stands before it.
        has_value: Whether an attribute with a value came already.

    """

    name: str
    is_separated: bool = False
    has_value: bool = False


@dataclass(frozen=True, slots=True)
class _Children:
    """What stands between a tag and its closing one.

    Attributes:
        name: The name of both; empty for ``<>``.

    """

    name: str


# A bracket or piece of markup that is open, with what has to be known to go on once
# what is inside it has ended.
type _Frame = _Code | _Template | _Tag | _Children


class _Expected(Enum):
    """What may come next in code.

    Attributes:
        START: A value, or the end of the bracket, as after a ``(`` or a comma.
        VALUE: A value and nothing else, as after a ``+``.
        NAME: The name of a property, as after a dot.
        SIGN: Anything that goes on with a value or ends it, but no other value.
        AFTER_PARENTHESIS: The same, or the body of a function or an ``if``.
        AFTER_BODY: The same, or the next statement.

    """

    START = auto()
    VALUE = auto()
    NAME = auto()
    SIGN = auto()
    AFTER_PARENTHESIS = auto()
    AFTER_BODY = auto()


# Space in code and in tags.
_SPACE = re.compile(f"[{WHITESPACE_CLASS}]+")

# What ends a line in JavaScript.
_LINE_BREAK = re.compile(f"[{LINE_BREAK_CLASS}]")

# A name, a word of JavaScript or the digits of a number. Everything outside ASCII
# counts as a letter, except for space. Listed are all signs of ASCII that no name can
# have.
_WORD = re.compile(
    rf"[^\x00-#%&'()*+,\-./:;<=>?@\[\\\]^`{{|}}~\x7f{WHITESPACE_CLASS}]+"
)

# The words after which a value or a statement follows, or nothing.
_WORDS_BEFORE_VALUE = frozenset(
    (
        "await case catch const delete do else finally for function if let new "
        "return switch throw try typeof var void while yield"
    ).split()
)

# The words whose "(…)" is the head of a statement. Only there does a slash after the
# ")" start a regular expression, as in "if (a) /b/.test(c)". After any other it
# divides, as in "(a + b) / 2".
_WORDS_BEFORE_HEAD = frozenset(("for", "if", "while"))

# The words that a "*" belongs to when it follows them.
_WORDS_BEFORE_STAR = frozenset(("function", "yield"))

# The words that can stand before a name or alone, as in "async x => …",
# "{get size() {…}}" and "break outer". Some are ordinary names elsewhere, as in
# "async = true".
_WORDS_BEFORE_NAME = frozenset(("async", "break", "continue", "get", "set"))

# The words that stand between two values.
_WORDS_BETWEEN_VALUES = frozenset(("as", "in", "instanceof", "of"))

# A sign between two values. The longest must come first.
_SIGN_BETWEEN = re.compile(
    r"=>|[=!]==?|\*\*=?|&&=?|\|\|=?|\?\?=?|<<=?|>>>?=?|[<>]=?|[-+*/%&|^]=?|="
)

# A sign before a value. With a "=" after it, it stands between two.
_SIGN_BEFORE = re.compile(r"\.\.\.|\+\+|--|[-+!](?!=)|~")

# A sign after a value, which goes on: "i++", and the "!" of TypeScript.
_SIGN_AFTER = re.compile(r"\+\+|--|!(?!=)")

# The dots before a property: "a.b" and "a?.b". The second is none before a digit, as in
# "a?.5:1".
_DOT = re.compile(r"\.|\?\.(?![0-9])")

# The dot of a number such as ".5".
_DECIMAL_POINT = re.compile(r"\.(?=[0-9])")

# What can end a text in quotes, for each kind, or hide its end.
_IN_TEXT = {'"': re.compile(r'["\\\n\r]'), "'": re.compile(r"['\\\n\r]")}

# The same in a template literal.
_IN_TEMPLATE = re.compile(r"[`\\]|\$\{")

# The same in a regular expression, where brackets hide a slash.
_IN_PATTERN = re.compile(rf"[/\\\[\]{LINE_BREAK_CLASS}]")

# The letters that can stand behind a regular expression, as in "/a/gi".
_FLAGS = frozenset("dgimsuvy")

# What matters between a tag and its closing one.
_IN_CHILDREN = re.compile("[{<]")

# The start of a drawing.
_DRAWING = re.compile(f"<svg(?=[{WHITESPACE_CLASS}/>])")

# The start of any other tag. A name can have dots, as in <Card.Title>. What follows it
# is checked apart, so that the length of a name that starts no tag is known, and
# charged.
_TAG = re.compile(r"<([A-Za-z][\w.:-]*)", re.ASCII)

# What can follow a tag's name.
_AFTER_NAME = re.compile(rf"[{WHITESPACE_CLASS}/>]|\Z")

# What an element in code or between tags starts with.
_ELEMENT = re.compile("<[A-Za-z>]")

# A closing tag. Its name ends before a "<" or "{", where the reading would stop next
# anyway. Otherwise each "</" of a long row of them would be read on to the row's end,
# only to find no ">".
_CLOSING_TAG = re.compile(rf"</([^{WHITESPACE_CLASS}<>{{]*)[{WHITESPACE_CLASS}]*>")

# The name of an attribute, with what Svelte adds to one, as in "on:click|once". HTML
# allows nearly every sign in a name. Nobody uses that, and in a sentence after a "<" it
# would let signs pass that stand in no tag.
_ATTRIBUTE = re.compile(r"[A-Za-z_$:@-][\w$.:@|-]*", re.ASCII)

# What stands between an attribute and its value. Where it finds space but no "=", that
# space is passed over next.
_EQUALS = re.compile(f"[{WHITESPACE_CLASS}]*=[{WHITESPACE_CLASS}]*")

# A value without quotes.
_BARE_VALUE = re.compile(rf"[^{WHITESPACE_CLASS}\"'=<>`{{}}]+")

# The elements that HTML never closes.
_NEVER_CLOSED = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)

# How a brace of the page starts when it holds a tag of Svelte: "{#if", "{:else" or
# "{@const". Where it finds only space, that is passed over next.
_SVELTE_TAG = re.compile(rf"\{{[{WHITESPACE_CLASS}]*[#:@][A-Za-z]*")

# The same for a closing tag such as "{/if}", up to its "}". It is one only when that
# follows, since a regular expression starts with a slash, too. Space after the slash is
# a mistake, but it must not make the rest of the line one.
_SVELTE_END = re.compile(
    rf"\{{[{WHITESPACE_CLASS}]*/[{WHITESPACE_CLASS}]*[A-Za-z]+[{WHITESPACE_CLASS}]*"
)

# The same with a space after the word of a block. What follows is a mistake, as in
# "{/if note}", and isn't read as code: a regular expression could reach into a tag
# further on, and hide the drawings before that.
_MISTAKEN_END = re.compile(
    rf"/[{WHITESPACE_CLASS}]*(?:each|if|await)[{WHITESPACE_CLASS}]"
)


class PageLexer:
    """Finds the texts and comments in the tags and braces of an answer.

    The reader shows it each tag and each ``{`` of the page that it comes to, from front
    to back. It reads that to its end, with everything inside, and notes what is to be
    passed over. What is inside was then read already and is not read again. Once the
    answer's ``LookAhead`` is used up it reads nothing more, and all that follows counts
    as plain text.

    Attributes:
        hidden: What to pass over, in order: where each part starts, and the place after
            it.
        comment_ends: The comments among these: where each ends, by where it starts.
        comment_starts: The same the other way around.

    """

    def __init__(
        self,
        text: str,
        ahead: LookAhead,
        end_of_drawing: Callable[[int], int | None],
    ) -> None:
        """Start at the beginning of an answer.

        Args:
            text: The answer, as UTF-16 units.
            ahead: Counts what is read.
            end_of_drawing: Finds where the drawing ends whose ``<svg`` is at a place;
                None when it never does, for which it may have read to the end.

        """
        self._text = text
        self._ahead = ahead
        self._end_of_drawing = end_of_drawing
        self.hidden: list[tuple[int, int]] = []
        self.comment_ends: dict[int, int] = {}
        self.comment_starts: dict[int, int] = {}
        # Where each "{" ends that was read, by its place.
        self._closed: dict[int, int] = {}
        # Up to where the last tag or brace went that was read to its end.
        self._known_until = 0

    def read(self, start: int) -> int | None:
        """Read a tag or a brace of the page.

        Args:
            start: Where its ``<`` or ``{`` is, never before that of an earlier call.

        Returns:
            The place after a tag's ``>``, or that of the ``}`` which closes a brace.
            None for one that is only text, and for a tag in something that was read
            before.

        """
        if start < self._known_until:
            return self._closed.get(start)
        if self._ahead.is_used_up:
            return None

        reading = _Reading(self._text, start, self._end_of_drawing)
        is_read = reading.run()
        self._ahead.charge(start, max(reading.position, reading.reached))
        if not is_read:
            return None
        self.hidden += reading.hidden
        for comment_start, end in reading.comments:
            self.comment_ends[comment_start] = end
            self.comment_starts[end] = comment_start
        self._closed.update(reading.braces)
        self._known_until = reading.position
        return self._closed.get(start, reading.position)


class _Reading:
    """One try to read a tag or a brace to its end.

    It takes one word or sign at a time and keeps what is open in a list, so that no
    nesting can fill the call stack. Each step says whether what it found can stand
    there; the first that can't ends the try.

    Attributes:
        position: The place reached so far, which is also how far a failed try has read.
        reached: The end of what was looked at past ``position``. Only the search for
            the end of a closing tag such as ``{/if}`` looks further than what it takes.
        hidden: What to pass over, in order; none inside another.
        comments: The comments among these.
        braces: The braces that were closed: where each is, and its ``}``.

    """

    def __init__(
        self, text: str, start: int, end_of_drawing: Callable[[int], int | None]
    ) -> None:
        """Start at a tag or a brace.

        Args:
            text: The answer.
            start: Where its ``<`` or ``{`` is.
            end_of_drawing: As for ``PageLexer``.

        """
        self._text = text
        self._end_of_drawing = end_of_drawing
        self.position = start
        self.reached = start
        self.hidden: list[tuple[int, int]] = []
        self.comments: list[tuple[int, int]] = []
        self.braces: list[tuple[int, int]] = []
        # What is open, the innermost last, and how many of it are template literals.
        self._open: list[_Frame] = []
        self._templates = 0
        # What may come next, while code is read, and whether a line ended since the
        # last word or sign of it.
        self._expected = _Expected.START
        self._is_new_line = False
        # Whether the last word of code waits for the head of its statement.
        self._is_before_head = False
        # Whether the last word of code may have a name after it, as "async" may.
        self._is_before_name = False
        # Whether the last word of code may have a "*" after it, as "yield" may.
        self._is_before_star = False

    def run(self) -> bool:
        """Read to the end.

        Returns:
            Whether it is a tag or a brace with an end.

        """
        is_brace = self._text.startswith("{", self.position)
        can_go_on = self._open_brace() if is_brace else self._open_tag()
        while can_go_on and self._open:
            match self._open[-1]:
                case _Code() as code:
                    can_go_on = self._read_code(code)
                case _Template(start):
                    can_go_on = self._read_template(start)
                case _Tag() as tag:
                    can_go_on = self._read_tag(tag)
                case _Children(name):
                    can_go_on = self._read_children(name)
        return can_go_on

    def _fail_at_end(self) -> bool:
        """Give up because something never ends.

        Returns:
            False, with the whole rest counted as read.

        """
        self.position = len(self._text)
        return False

    def _hide(self, start: int, end: int) -> None:
        """Note something to pass over, and go on after it.

        What is inside a template literal is passed over with it.

        Args:
            start: Where it starts.
            end: The place after it.

        """
        if not self._templates:
            self.hidden.append((start, end))
        self.position = end

    def _read_comment(self) -> bool:
        """Pass over a comment of JavaScript, which starts here.

        One with a line break in it counts as one, as JavaScript has it: the next
        statement can start after it without a ``;``.

        Returns:
            Whether it ends. One of a line always does.

        """
        start = self.position
        if self._text.startswith("//", start):
            line_break = _LINE_BREAK.search(self._text, start)
            end = len(self._text) if line_break is None else line_break.start()
        else:
            close = self._text.find("*/", start + len("/*"))
            if close < 0:
                return self._fail_at_end()
            end = close + len("*/")
            if _LINE_BREAK.search(self._text[start:end]):
                self._is_new_line = True
        if not self._templates:
            self.comments.append((start, end))
        self._hide(start, end)
        return True

    def _open_brace(self) -> bool:
        """Open a brace of the page: a child, an attribute, or the value of one.

        A tag of Svelte starts with a word of its own, and what follows that is read
        like any other code. The text in an ``{@html …}`` is the exception: the page
        shows that as markup, so a drawing in it is a drawing, and nothing may be
        hidden.

        Returns:
            Whether it can be read. The end of a block with more than its word can't.

        """
        start = self.position
        tag = _SVELTE_TAG.match(self._text, start)
        end = _SVELTE_END.match(self._text, start)
        if end is not None:
            self.reached = max(self.reached, end.end())
            if self._text.startswith("}", end.end()):
                tag = end
            elif not self._open and _MISTAKEN_END.search(end.group()):
                return False
        self.position = start + 1 if tag is None else tag.end()
        self._open_code(start, "}")
        return tag is None or not tag.group().endswith("@html")

    def _open_code(
        self, start: int, closer: str, *, is_body: bool = False, is_head: bool = False
    ) -> None:
        """Start to read code in brackets.

        Args:
            start: Where its bracket is.
            closer: The bracket that ends it.
            is_body: Whether it can hold statements or an object's keys.
            is_head: Whether it is the head of a statement.

        """
        self._open.append(_Code(start, closer, is_body, is_head))
        self._expected = _Expected.START
        self._is_new_line = False

    def _open_tag(self) -> bool:
        """Open the tag here.

        Returns:
            Whether it is one. A ``<`` before a number or a space is not.

        """
        tag = _TAG.match(self._text, self.position)
        if tag is None:
            self.position += 1
            return False
        self.position = tag.end()
        if _AFTER_NAME.match(self._text, tag.end()) is None:
            return False
        self._open.append(_Tag(tag[1]))
        return True

    def _open_element(self) -> bool:
        """Read an element that starts here.

        That is a drawing as a whole, and of any other its tag, or the ``<>`` that
        groups several.

        Returns:
            Whether one starts here and, for a drawing, ends.

        """
        if _DRAWING.match(self._text, self.position):
            end = self._end_of_drawing(self.position)
            if end is None:
                return self._fail_at_end()
            self.position = end
            self._end_element()
            return True
        if not self._text.startswith("<>", self.position):
            return self._open_tag()
        self.position += len("<>")
        self._open.append(_Children(""))
        return True

    def _end_element(self) -> None:
        """Go on after an element. In code it is a value like any other."""
        if self._open and isinstance(self._open[-1], _Code):
            self._expected = _Expected.SIGN

    def _read_code(self, code: _Code) -> bool:
        """Read the next word or sign of code.

        What may stand here depends on what came before. So two values side by side are
        no code, except where a new statement can start: in a body, on a new line or
        after a ``)`` or ``}``.

        Args:
            code: The brackets around it.

        Returns:
            Whether it can stand here.

        """
        text = self._text
        space = _SPACE.match(text, self.position)
        if space is not None:
            self.position = space.end()
            if _LINE_BREAK.search(space.group()):
                self._is_new_line = True
        position = self.position
        if text.startswith(("//", "/*"), position):
            return self._read_comment()

        expected = self._expected
        is_before_head = self._is_before_head
        is_before_name = self._is_before_name
        is_before_star = self._is_before_star
        self._is_before_head = False
        self._is_before_name = False
        self._is_before_star = False
        is_value = expected in (_Expected.START, _Expected.VALUE)
        is_statement = code.is_body and (
            expected in (_Expected.AFTER_PARENTHESIS, _Expected.AFTER_BODY)
            or (expected is _Expected.SIGN and self._is_new_line)
        )
        self._is_new_line = False

        word = _WORD.match(text, position)
        if word is not None:
            self.position = word.end()
            return self._read_word(
                word.group(),
                is_value=is_value or is_statement or is_before_name,
                is_body=code.is_body,
                is_before_head=is_before_head,
            )
        match text[position : position + 1]:
            case "":
                return False
            case '"' | "'" as quote:
                # A text can also be the name of a getter, in an object.
                is_name = is_before_name and code.is_body
                can_stand = is_value or is_statement or is_name
                return can_stand and self._read_text(quote)
            case "`":
                # After a value it is the text of a tag function, such as css`…`.
                if expected is _Expected.NAME:
                    return False
                self._open.append(_Template(position))
                self._templates += 1
                self.position += 1
                return True
            case "*" if is_before_star:
                # What follows is the same as after the word alone.
                self.position += 1
                return True
            case "(" | "[" as bracket:
                # After a name's dot it can only be that of "?.".
                self.position += 1
                closer = ")" if bracket == "(" else "]"
                is_head = bracket == "(" and is_before_head
                self._open_code(position, closer, is_head=is_head)
                return True
            case "{":
                can_be_body = expected is _Expected.AFTER_PARENTHESIS
                if not (is_value or is_statement or can_be_body):
                    return False
                self.position += 1
                self._open_code(position, "}", is_body=True)
                return True
            case ")" | "]" | "}" as bracket:
                return bracket == code.closer and self._close_code(code)
            case "<" if is_value:  # after a value it means "less than"
                return self._open_element()
            case "/" if is_value or (code.is_body and expected is _Expected.AFTER_BODY):
                # After a "}" in a body the next statement starts. That an object is
                # divided there makes no sense, so nobody writes it.
                return self._read_pattern()
            case "#" if expected is _Expected.NAME:
                # The "#" of a private name, as in "this.#count".
                self.position += 1
                return True
        return self._read_sign(code, is_value=is_value, is_statement=is_statement)

    def _read_word(
        self, word: str, *, is_value: bool, is_body: bool, is_before_head: bool
    ) -> bool:
        """Take a word of code.

        Args:
            word: The word.
            is_value: Whether a value can stand here.
            is_body: Whether the brackets around it can hold statements.
            is_before_head: Whether the word before it waits for the head of its
                statement. Only the ``await`` of ``for await (…)`` can stand between the
                two.

        Returns:
            Whether it can stand here.

        """
        if self._expected is _Expected.NAME:
            # Any word can name a property, "of" and "default" too.
            self._expected = _Expected.SIGN
            return True
        if word in _WORDS_BETWEEN_VALUES:
            self._expected = _Expected.START
            return True
        if not is_value:
            return False
        self._is_before_head = is_body and (
            word in _WORDS_BEFORE_HEAD or (is_before_head and word == "await")
        )
        # All but "async" stand in an object or a body only.
        can_have_name = is_body or word == "async"
        self._is_before_name = can_have_name and word in _WORDS_BEFORE_NAME
        is_before_value = word in _WORDS_BEFORE_VALUE
        self._expected = _Expected.START if is_before_value else _Expected.SIGN
        self._is_before_star = word in _WORDS_BEFORE_STAR
        return True

    def _read_sign(self, code: _Code, *, is_value: bool, is_statement: bool) -> bool:
        """Take a sign of code that is no bracket.

        Args:
            code: The brackets around it.
            is_value: Whether a value must or can stand here.
            is_statement: Whether a new statement can start here.

        Returns:
            Whether it can stand here.

        """
        text, position = self._text, self.position
        if self._expected is _Expected.NAME:
            return False
        if is_value or is_statement:
            # After a body it could as well stand between two values, which comes to the
            # same.
            before = _SIGN_BEFORE.match(text, position)
            if before is not None:
                return self._take(before.end(), _Expected.VALUE)
        if is_value:
            # The dot of ".5" stands before a value, and that of "a.b" after one.
            if _DECIMAL_POINT.match(text, position):
                return self._take(position + 1, _Expected.NAME)
            # Only a list, a body and the head of a loop can have an empty place.
            if self._expected is _Expected.VALUE:
                return False

        character = text[position]
        if character == "," or (
            # It ends a statement, or a part of "for (…; …; …)".
            character == ";" and (code.is_body or code.closer == ")")
        ):
            return self._take(position + 1, _Expected.START)
        if character == ":":
            return self._read_colon(code)
        if is_value:
            return False

        dot = _DOT.match(text, position)
        if dot is not None:
            return self._take(dot.end(), _Expected.NAME)
        after = _SIGN_AFTER.match(text, position)
        if after is not None:
            return self._take(after.end(), _Expected.SIGN)
        between = _SIGN_BETWEEN.match(text, position)
        if between is not None:
            return self._take(between.end(), _Expected.VALUE)
        if character != "?":
            return False
        code.questions += 1
        return self._take(position + 1, _Expected.VALUE)

    def _take(self, end: int, expected: _Expected) -> bool:
        """Go on after a sign that can stand where it does.

        Args:
            end: The place after it.
            expected: What may come next.

        Returns:
            True.

        """
        self.position = end
        self._expected = expected
        return True

    def _read_colon(self, code: _Code) -> bool:
        """Take a ``:``, which belongs to the last ``?`` if one is open.

        Otherwise it stands after an object's key or a ``case``, or before a type in the
        parameters of TypeScript. A brace of the page has none of these: there it is a
        sentence, or a rule of CSS.

        Args:
            code: The brackets around it.

        Returns:
            Whether it can stand here.

        """
        if code.questions:
            code.questions -= 1
            return self._take(self.position + 1, _Expected.VALUE)
        self._take(self.position + 1, _Expected.START)
        return code.is_body or code.closer == ")"

    def _close_code(self, code: _Code) -> bool:
        """Close the innermost brackets.

        Args:
            code: What they are.

        Returns:
            Whether they can close here: not after a sign that needs a value, and not
            before the ``:`` of a ``?``.

        """
        if self._expected in (_Expected.VALUE, _Expected.NAME) or code.questions:
            return False
        if code.closer == "}":
            self.braces.append((code.start, self.position))
        self.position += 1
        self._open.pop()
        if self._open and isinstance(around := self._open[-1], _Tag):
            around.is_separated = True
        match code.closer:
            case ")" if code.is_head:
                self._expected = _Expected.START
            case ")":
                self._expected = _Expected.AFTER_PARENTHESIS
            case "}":
                self._expected = _Expected.AFTER_BODY
            case _:
                self._expected = _Expected.SIGN
        return True

    def _read_text(self, quote: str) -> bool:
        """Pass over a text in quotes.

        It ends in its line, unless a backslash stands before the line's end.

        Args:
            quote: Its quote, which is here.

        Returns:
            Whether it ends.

        """
        text, start = self._text, self.position
        pattern = _IN_TEXT[quote]
        position = start + 1
        while (stop := pattern.search(text, position)) is not None:
            found = stop.group()
            if found == quote:
                self._hide(start, stop.end())
                self._expected = _Expected.SIGN
                return True
            if found != "\\":
                self.position = stop.start()
                return False
            # The end of a line can be two characters.
            is_line_end = text.startswith("\r\n", stop.end())
            position = stop.end() + (2 if is_line_end else 1)
        return self._fail_at_end()

    def _read_pattern(self) -> bool:
        """Pass over a regular expression with its flags.

        It ends in its line, and a slash between ``[`` and ``]`` doesn't end it. With
        any other word right behind it, as in ``/if} … {/if}``, it is none.

        Returns:
            Whether it ends and is one.

        """
        text, start = self._text, self.position
        is_in_brackets = False
        position = start + 1
        while (stop := _IN_PATTERN.search(text, position)) is not None:
            found = stop.group()
            position = stop.end()
            if found == "\\":
                position += 1
            elif found in "[]":
                is_in_brackets = found == "["
            elif found != "/":
                self.position = stop.start()
                return False
            elif not is_in_brackets:
                flags = _WORD.match(text, position)
                if flags is not None and not _FLAGS.issuperset(flags.group()):
                    return False
                self._hide(start, position if flags is None else flags.end())
                self._expected = _Expected.SIGN
                return True
        return self._fail_at_end()

    def _read_template(self, start: int) -> bool:
        """Read on in the text of a template literal.

        It goes up to its end or to the code in its next ``${…}``. The literal is passed
        over as a whole, with that code: whatever the code gives becomes text.

        Args:
            start: Where the literal starts.

        Returns:
            Whether it goes on or ends.

        """
        stop = _IN_TEMPLATE.search(self._text, self.position)
        if stop is None:
            return self._fail_at_end()
        self.position = stop.end()
        match stop.group():
            case "\\":
                self.position += 1
            case "${":
                self._open_code(stop.start() + 1, "}")
            case _:
                self._open.pop()
                self._templates -= 1
                self._hide(start, self.position)
                self._expected = _Expected.SIGN
        return True

    def _read_tag(self, tag: _Tag) -> bool:
        """Read the next attribute of a tag, or its end.

        A value in quotes goes on to the same quote, over any number of lines. After it
        only space, a brace or the end of the tag can follow. That tells a real one from
        a quote somebody forgot to close: the next quote is then the one before another
        value, and letters follow it.

        Args:
            tag: The tag.

        Returns:
            Whether it can stand there.

        """
        text = self._text
        space = _SPACE.match(text, self.position)
        if space is not None:
            self.position = space.end()
            tag.is_separated = True
        position = self.position
        is_closing_itself = text.startswith("/>", position)
        if is_closing_itself or text.startswith(">", position):
            self.position += 2 if is_closing_itself else 1
            self._open.pop()
            is_page_tag = not self._open
            if is_page_tag or is_closing_itself or tag.name in _NEVER_CLOSED:
                self._end_element()
            else:
                self._open.append(_Children(tag.name))
            return True
        if text.startswith("{", position):
            return self._open_brace()
        if not tag.is_separated:
            return False
        if text.startswith("/*", position) or (
            text.startswith("//", position) and self._can_have_line_comment(tag)
        ):
            return self._read_comment()

        attribute = _ATTRIBUTE.match(text, position)
        if attribute is None:
            return False
        self.position = attribute.end()
        tag.is_separated = False
        equals = _EQUALS.match(text, self.position)
        if equals is None:
            return True
        self.position = equals.end()
        tag.has_value = True
        quote = text[self.position : self.position + 1]
        if quote == "{":
            return True
        if quote not in _IN_TEXT:
            value = _BARE_VALUE.match(text, self.position)
            if value is None:
                return False
            self.position = value.end()
            return True
        close = text.find(quote, self.position + 1)
        if close < 0:
            return self._fail_at_end()
        self._hide(self.position, close + 1)
        return True

    def _can_have_line_comment(self, tag: _Tag) -> bool:
        """Tell whether a ``//`` in a tag can start a comment.

        It can as the first thing in its line, or after an attribute with a value.
        Elsewhere it is far more often a division in a formula with a ``<``, and the
        rest of its line is a sentence.

        Args:
            tag: The tag.

        Returns:
            True when it can.

        """
        if tag.has_value:
            return True
        before = self.position
        while self._text[before - 1] not in "\n\r" and _SPACE.match(
            self._text, before - 1, before
        ):
            before -= 1
        return self._text[before - 1] in "\n\r"

    def _read_children(self, name: str) -> bool:
        """Read on between a tag and its closing one, up to the next that matters.

        Everything else there is text, apostrophes included.

        Args:
            name: The name of the element.

        Returns:
            Whether the next piece can stand there. A closing tag with another name
            can't.

        """
        text = self._text
        following = _IN_CHILDREN.search(text, self.position)
        if following is None:
            return self._fail_at_end()
        position = self.position = following.start()
        if following.group() == "{":
            return self._open_brace()
        if text.startswith("<!--", position):
            close = text.find("-->", position + len("<!--"))
            if close < 0:
                return self._fail_at_end()
            self._hide(position, close + len("-->"))
            return True
        closing = _CLOSING_TAG.match(text, position)
        if closing is not None:
            self.position = closing.end()
            self._open.pop()
            self._end_element()
            return closing[1] == name
        if _ELEMENT.match(text, position):
            return self._open_element()
        self.position += 1
        return True
