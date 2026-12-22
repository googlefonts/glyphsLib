import ast
import fnmatch
import operator
import re
from collections import OrderedDict

_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _evaluate_number_expression(expression):
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as e:
        raise ValueError("Invalid number token expression") from e

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
            return _BINARY_OPERATORS[type(node.op)](
                evaluate(node.left), evaluate(node.right)
            )
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
            return _UNARY_OPERATORS[type(node.op)](evaluate(node.operand))
        raise ValueError("Unsupported number token expression")

    return evaluate(tree.body)


def _like(got, expected):
    # LIKE is similar to Unix shell-style wildcards supported by fnmatch
    return fnmatch.fnmatchcase(str(got), expected)


def _contains(got, expected):
    try:
        return expected in got
    except TypeError:
        return expected in str(got)


class TokenExpander:
    number_token_re = r"\$\{([^}]+)\}"
    glyph_predicate_re = r"\$\[([^\]]+)\]"
    glyph_property_re = r"\$\{([^}]+:[^}]+)\}"
    bare_number_value_re = r"\$(\w+)\b"

    def __init__(self, font, master):
        self.font = font
        self.master = master

    def expand(self, featurecode):
        self.featurecode = featurecode
        self.output = ""
        self.position = 0
        while len(self.featurecode) > 0:
            if self.featurecode[0] == "$":
                self.parse_token()
            m = re.match(r"^[^$]+", self.featurecode)
            if m:
                self.output += m[0]
                self._consume_match(m)
        return self.output

    def _consume_match(self, m):
        self.position += len(m[0])
        self.featurecode = self.featurecode[len(m[0]) :]

    def parse_token(self):
        for regexp, parser in [
            (self.glyph_property_re, self.parse_glyph_property),
            (self.number_token_re, self.parse_number_token),
            (self.glyph_predicate_re, self.parse_glyph_predicate),
            (self.bare_number_value_re, self.parse_bare_number_value),
        ]:
            m = re.match(regexp, self.featurecode)
            if m:
                self.output += parser(m[1])
                self._consume_match(m)
                return

        raise ValueError(
            "Unknown token type: '%s' at position %i"
            % (self.featurecode[:10], self.position)
        )

    def parse_bare_number_value(self, number):
        # Find index of number
        try:
            index = [metric.name for metric in self.font.numbers].index(number)
        except ValueError as e:
            raise ValueError(
                "Unknown number token '$%s' at position %i" % (number, self.position)
            ) from e

        value = self.master.numbers[index]
        # We don't add this to the output, because we use the same routine in
        # number tokens
        return str(value)

    def parse_number_token(self, token, layer=None):
        # These things can contain: number tokens, literal numbers, +-*/, space
        # We will also allow ()
        expression = ""
        originaltoken = token
        while len(token) > 0:
            if token[0] in "0123456789.+-*/() ":
                expression += token[0]
                token = token[1:]
                continue
            # Assume it's a property or a number token
            if layer is not None:
                m = re.match(r"^([a-zA-Z0-9_.]+)", token)
            else:
                m = re.match(r"^(\w+)", token)
            if not m:
                raise ValueError(
                    "Unknown character %s in number token '%s' at position %i"
                    % (token[0], originaltoken, self.position)
                )
            if layer is not None:
                try:
                    expression += self._get_value_for_layer(layer, m[1])
                except ValueError:
                    expression += self.parse_bare_number_value(m[1])
            else:
                expression += self.parse_bare_number_value(m[1])
            token = token[len(m[0]) :]
        return "%i" % _evaluate_number_expression(expression)

    def parse_glyph_property(self, token):
        glyphname, token = token.split(":")
        glyph = self.font.glyphs[glyphname]
        layer = glyph.layers[self.master.id]
        return self.parse_number_token(token, layer)

    def parse_glyph_predicate(self, token):
        self.originaltoken = token
        self.glyph_predicate = token  # Use a little subparser thing here
        return " ".join(self._parse_glyph_predicate_to_array())

    # All following methods are part of the glyph predicate subparser

    gsglyph_predicate_objects = [
        "hasAlignedWidth",
        "hasAnnotations",
        "hasComponents",
        "hasCorners",
        "hasCustomGlyphInfo",
        "hasHints",
        "hasPostScriptHints",
        "hasSpecialLayers",
        "hasTrueTypeHints",
        "isAligned",
        "isAppleColorGlyph",
        "isAnyColorGlyph",
        "isFullColorGlyph",
        "isCornerGlyph",
        "isHangulKeyGlyph",
        "isSVGColorGlyph",
        "isColorPaletteGlyph",
        "isSmartGlyph",
        "justLocked",
        "locked",
        "mastersCompatible",
        "outlineHasChanges",
        "case",
        "changeCount",
        "colorIndex",
        "countOfLayers",
        "countOfPartsSettings",
        "countOfTags",
        "countOfUnicodes",
        "direction",
        "baseString",
        "bottomKerningGroup",
        "bottomMetricsKey",
        "category",
        "charName",
        "charString",
        "description",
        "glyphDataEntryString",
        "lastChange",
        "leftKerningGroup",
        "leftKerningKey",
        "leftMetricsKey",
        "name",
        "note",
        "production",
        "productionName",
        "rightKerningGroup",
        "rightKerningKey",
        "rightMetricsKey",
        "script",
        "sortName",
        "sortNameKeep",
        "string",
        "subCategory",
        "tags",
        "topKerningGroup",
        "topMetricsKey",
        "unicode",
        "unicodeChar",
        "unicodeString",
        "vertWidthMetricsKey",
        "widthMetricsKey",
    ]
    gsglyph_predicate_object_re = (
        r"^\s*(" + "|".join(gsglyph_predicate_objects) + r"\b)"
    )
    comparators_re = (
        r"(?i)\s*(beginswith|contains|endswith|like|matches|=>|=<|==?|"
        r">=|<=|!=|<>|>|<|between|in)\s*"
    )

    def _parse_glyph_predicate_to_array(self):
        # AND binds tighter than OR, as in NSPredicate, which Glyphs uses
        glyphs = OrderedDict.fromkeys(self._parse_and_predicates())
        while self._parse_connective(r"or|\|\|"):
            glyphs.update(OrderedDict.fromkeys(self._parse_and_predicates()))
        return list(glyphs)

    def _parse_and_predicates(self):
        glyphs = self._parse_comparison()
        while self._parse_connective(r"and|&&"):
            others = set(self._parse_comparison())
            glyphs = [g for g in glyphs if g in others]
        return glyphs

    def _parse_comparison(self):
        invert = self._parse_optional_not()
        # Handle 'value in property' by flipping to 'property contains value'
        if re.match(self.gsglyph_predicate_object_re, self.glyph_predicate):
            obj = self._parse_object()
            comparator = self._parse_comparator()
            if comparator in ("in", "between"):
                expected = self._parse_aggregate()
            else:
                expected = self._parse_value()
        elif re.search(r"(?i)\bin\b", self.glyph_predicate):
            expected = self._parse_value()
            comparator = self._parse_comparator()
            assert comparator == "in"
            obj = self._parse_object()
            comparator = "contains"
        else:
            self._parse_object()  # will raise with proper error

        glyphs = []
        for g in self.font.glyphs:
            if not g.export:
                continue
            v = self._get_value_for_glyph(g, obj)
            truth = self._compare(v, comparator, expected)
            if invert:
                truth = not truth
            if truth:
                glyphs.append(g.name)
        return glyphs

    def _parse_optional_not(self):
        m = re.match(r"(?i)^\s*(not|!)\s+", self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return True
        return False

    def _parse_error_in_predicate(self, thing):
        found = re.match(r"^\s*(\S+)", self.glyph_predicate)
        raise ValueError(
            "Expected a %s, found '%s' in predicate '%s'"
            % (thing, found[0], self.originaltoken)
        )

    def _parse_object(self):
        m = re.match(
            self.gsglyph_predicate_object_re, self.glyph_predicate
        ) or self._parse_error_in_predicate("known glyph predicate object")
        self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
        return m[1]

    def _parse_comparator(self):
        m = re.match(
            self.comparators_re, self.glyph_predicate
        ) or self._parse_error_in_predicate("comparator")
        normalize_comparators = {"=": "==", "=>": ">=", "=<": "<=", "<>": "!="}
        self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
        return normalize_comparators.get(m[1], m[1]).lower()

    def _parse_aggregate(self):
        m = re.match(r"\s*\{", self.glyph_predicate)
        if not m:
            self._parse_error_in_predicate("aggregate '{...}'")
        self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
        values = [self._parse_value()]
        while m := re.match(r"\s*,", self.glyph_predicate):
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            values.append(self._parse_value())
        m = re.match(r"\s*}", self.glyph_predicate)
        if not m:
            self._parse_error_in_predicate("'}'")
        self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
        return values

    def _parse_value(self):
        m = re.match(r'\s*"([^"]+)"', self.glyph_predicate) or re.match(
            r"\s*'([^']+)'", self.glyph_predicate
        )  # Doesn't handle string escapes
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return m[1]
        m = re.match(r"(?i)\s*(yes|true)", self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return True
        m = re.match(r"(?i)\s*(no|false)", self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return False
        # The tutorial says number values can be floats, but I don't think they can
        m = re.match(r"\s*(\d+)", self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return int(m[1])

        # Keyword constants
        m = re.match(r"\s*(\w+)", self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
            return m[1]
        self._parse_error_in_predicate("value")

    def _get_value_for_anchor(self, layer, value):
        _, anchorname, attr = value.split(".")
        anchor = layer.anchors[anchorname]
        if anchor is None:
            raise ValueError(
                "Unknown anchor '%s' at position %i" % (anchorname, self.position)
            )
        try:
            return str(getattr(anchor.position, attr))
        except AttributeError as e:
            raise ValueError(
                "Unknown anchor attribute '%s' at position %i" % (attr, self.position)
            ) from e

    def _get_value_for_layer(self, layer, value):
        if value.startswith("anchors."):
            return self._get_value_for_anchor(layer, value)

        try:
            return str(getattr(layer, value))
        except AttributeError as e:
            raise ValueError(
                "Unknown glyph property '%s' at position %i" % (value, self.position)
            ) from e

    def _get_value_for_glyph(self, g, value):
        try:
            attrib = getattr(g, value)
            if callable(attrib):
                return attrib()
            else:
                return attrib
        except AttributeError as exc:
            raise ValueError(
                "Glyphs attribute %s used in predicate '%s'"
                " but glyphsLib does not support it" % (value, self.originaltoken)
            ) from exc

    apply_comparators = {
        "beginswith": lambda got, exp: str(got).startswith(exp),
        "contains": _contains,
        "endswith": lambda got, exp: str(got).endswith(exp),
        "like": _like,
        "matches": lambda got, exp: re.search(exp, str(got)),
        "==": lambda got, exp: got == exp,
        "!=": lambda got, exp: got != exp,
        ">=": lambda got, exp: got >= exp,
        "<=": lambda got, exp: got <= exp,
        ">": lambda got, exp: got > exp,
        "<": lambda got, exp: got < exp,
        "between": lambda got, exp: got >= exp[0] and got <= exp[1],
        "in": lambda got, exp: got in exp,
    }
    string_comparators = {"beginswith", "contains", "endswith", "like", "matches"}

    def _compare(self, got, comparator, expected):
        if got is None and comparator in self.string_comparators:
            return False  # an unset property doesn't match any string
        return self.apply_comparators[comparator](got, expected)

    def _parse_connective(self, pattern):
        m = re.match(r"(?i)\s*(%s)" % pattern, self.glyph_predicate)
        if m:
            self.glyph_predicate = self.glyph_predicate[len(m[0]) :]
        return bool(m)


class PassThruExpander:
    def expand(self, token):
        return token
