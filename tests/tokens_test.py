#
# Copyright 2021 Google Inc. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


import os
import pytest
from glyphsLib.classes import GSFont
from glyphsLib.builder.tokens import TokenExpander
from glyphsLib.builder import to_ufos

TESTFONT_PATH = os.path.join(
    os.path.dirname(__file__), os.path.join("data", "TokenTest.glyphs")
)
TESTFONT = GSFont(TESTFONT_PATH)
master = TESTFONT.masters[1]
expander = TokenExpander(TESTFONT, master)


@pytest.mark.parametrize(
    "test_input,expected,throws",
    [
        ("sub a by b;", "sub a by b;", False),
        ("pos a $padding b;", "pos a 250 b;", False),
        (r"pos a ${padding} b;", "pos a 250 b;", False),
        (r"pos a ${padding * 2} b;", "pos a 500 b;", False),
        (r"pos a ${padding + padding} b;", "pos a 500 b;", False),
        (r"pos a ${ padding + 1 } b;", "pos a 251 b;", False),
        (r"pos a ${padding + (padding/2)} b;", "pos a 375 b;", False),
        (r"pos a ${padding + (padding/2.5)} b;", "pos a 350 b;", False),
        ("pos a $xxx b;", "", True),
        (r"pos A ${A.sc:width};", "pos A 600;", False),
        (r"pos A ${A:width+1};", "pos A 601;", False),
        (r"pos A ${A:width*-1};", "pos A -600;", False),
        (r"pos A -${A:width};", "pos A -600;", False),
        (r"pos A ${A:width*10};", "pos A 6000;", False),
        (r"pos A ${A:width/10};", "pos A 60;", False),
        (r"pos A ${A:width-10};", "pos A 590;", False),
        (r"pos A ${A:width+width};", "pos A 1200;", False),
        (r"pos A ${A:width+padding};", "pos A 850;", False),
        (r"pos A ${A:length};", "", True),
        # (r"pos A ${A:LSB}", "pos A 600;", False),
        (r"pos A ${A:anchors.top.x};", "pos A 300;", False),
        (r"pos A ${A:anchors.ogonek.y};", "pos A 10;", False),
        (r"pos A ${A:anchors.ogonek.y*1.5};", "pos A 15;", False),
        (
            r"pos A <${A:anchors.top.x} ${A:anchors.top.y} 0 0>;",
            "pos A <300 700 0 0>;",
            False,
        ),
        (r"pos A ${A:anchors.ogonek.z};", "", True),
        (r"pos A ${A:anchors.center.x};", "", True),
        # Tests from Glyphs tutorial
        (
            "$[name endswith '.sc']",
            "A.sc",
            False,
        ),  # will expand to all glyph names that end in ".sc"
        ("$[not name endswith '.sc']", "A C D E F G H I space Sacute", False),
        ("$[NOT name endswith '.sc']", "A C D E F G H I space Sacute", False),
        ("$[! name endswith '.sc']", "A C D E F G H I space Sacute", False),
        (
            "$[name endswith '.sc' or not name endswith '.sc']",
            "A.sc A C D E F G H I space Sacute",
            False,
        ),
        (
            "$[name ENDSWITH '.sc' OR NOT name ENDSWITH '.sc']",
            "A.sc A C D E F G H I space Sacute",
            False,
        ),
        (
            "$[name endswith '.sc' || ! name endswith '.sc']",
            "A.sc A C D E F G H I space Sacute",
            False,
        ),
        ("$[name endswith '.sc' and not name endswith '.sc']", "", False),
        ("$[name ENDSWITH '.sc' AND NOT name ENDSWITH '.sc']", "", False),
        ("$[name endswith '.sc' && ! name endswith '.sc']", "", False),
        ("$[name like 'A']", "A", False),
        ("$[name like 'Sacut']", "", False),
        ("$[name like 'S?cute']", "Sacute", False),
        ("$[name like 'S*']", "Sacute", False),
        # ('$[layer0.width < 500]', "", False), # layer0 = first master
        # ('$[layers.count > 1]', "", False), # compare numbers with: == != <= >= < >
        # ('$[direction == 2]', "", False), # 0=LTR, 1=BiDi, 2=RTL
        ("$[colorIndex == 5]", "Sacute", False),
        # ('$[case == smallCaps]', "", False),
        # predefined constants: noCase, upper, lower, smallCaps, minor, other
        (
            '$[name matches "S|s.*"]',
            "A.sc space Sacute",
            False,
        ),  # "matches": regular expression
        # ('$[leftMetricsKey like "*"]', "", False), # "like": wildcard search
        # ('$[name like "*e*"]', "", False), # e anywhere in the glyph name
        ('$[script like "latin"]', "A C", False),
        ('$[category like "Separator"]', "Sacute", False),
        ('$[leftKerningGroup like "H"]', "A", False),
        ('$[rightKerningGroup like "L"]', "A", False),
        ('$[unicode beginswith "0041"]', "A", False),  # beginswith, endswith, contains
        ('$[note contains "love it"]', "A.sc", False),  # glyph note
        ("$[countOfUnicodes > 1]", "space", False),
        ("$[countOfUnicodes => 2]", "space", False),
        ('$[countOfUnicodes =< 0 and name like "A*"]', "A.sc", False),
        ("$[countOfLayers > 2]", "C D E F G H space", False),
        ('$[subCategory like "Arrow"]', "Sacute", False),
        # ('$[hasHints == 0]', "", False), # boolean: false, no, 0 versus true, yes, 1
        ("$[isAnyColorGlyph == true]", "C D E F", False),
        ("$[isFullColorGlyph == true]", "C", False),
        ("$[isSVGColorGlyph == true]", "F", False),
        ("$[isAppleColorGlyph == true]", "E", False),
        (
            '$[script == "latin"]',
            "A C",
            False,
        ),  # connect multiple conditions with ORor AND
        (
            '$[hasComponents == true and script == "latin"]',
            "C",
            False,
        ),  # connect multiple conditions with ORor AND
        # AND binds tighter than OR
        (
            '$[script == "latin" and name == "A" or name == "space"]',
            "A space",
            False,
        ),
        (
            '$[name == "A" && script == "latin" || name == "D" && name == "E"]',
            "A",
            False,
        ),
        # An unset property doesn't match any string
        ('$[subCategory beginswith "N"]', "", False),
        ('$[subCategory endswith "e"]', "", False),
        ('$[subCategory contains "on"]', "", False),
        ('$[subCategory like "N*"]', "", False),
        ('$[subCategory matches "N.*"]', "", False),
        ('$[name like "A*" and not subCategory like "N*"]', "A A.sc", False),
        # ('$[hasTrueTypeHints == false]', "", False),
        # ('$[hasAlignedWidth == true]', "", False),
        # ('$[hasPostScriptHints == true]', "", False),
        ("$[hasAnnotations == true]", "I", False),
        ("$[hasCorners == true]", "I", False),  # corners = corner components
        (
            "$[hasSpecialLayers == yes]",
            "C D E F G H",
            False,
        ),  # special layers = color, brace and bracket layers
        # ('$[isHangulKeyGlyph == no]', "", False),
        ('$[tags contains "TestTag"]', "", False),
        ('$[tags contains "TestTag1"]', "A E", False),
        ('$[tags contains "TestTag2"]', "D E", False),
        ('$[tags contains "TestTag3"]', "A", False),
        ('$["TestTag1" in tags]', "A E", False),
        ('$["TestTag2" in tags]', "D E", False),
        ('$["TestTag" in tags]', "", False),
        ("$[countOfLayers between {2, 2}]", "A I A.sc Sacute", False),
        ("$[countOfLayers between {3, 3}]", "C D E F G H space", False),
        ('$[script in {"latin"}]', "A C", False),
        ('$[script in {"latin",}]', "", True),
        ('$[nme endswith ".sc"]', "", True),
    ],
)
def test_token_expander(test_input, expected, throws):
    if throws:
        with pytest.raises(ValueError):
            expander.expand(test_input)
    else:
        output = expander.expand(test_input)
        assert output == expected


def test_number_token_rejects_code_from_number_value():
    font = GSFont(TESTFONT_PATH)
    master = font.masters[1]
    master.numbers[0] = "__import__('builtins').len('x')"

    with pytest.raises(ValueError, match="Unsupported number token expression"):
        TokenExpander(font, master).expand("${padding}")


def test_number_token_rejects_code_from_glyph_property():
    font = GSFont(TESTFONT_PATH)
    master = font.masters[1]
    master.customParameters["Master Name"] = "__import__('builtins').len('x')"

    with pytest.raises(ValueError, match="Unsupported number token expression"):
        TokenExpander(font, master).expand("${A:name}")


@pytest.mark.parametrize("expression", ["2**10", "250//3", "250%3"])
def test_number_token_rejects_unsupported_operators(expression):
    # Only the documented +, -, *, and / operators are supported.
    with pytest.raises(ValueError):
        expander.expand("${%s}" % expression)


def test_end_to_end():
    ufos = to_ufos(TESTFONT)
    assert "@SmallCaps = [ A.sc" in ufos[0].features.text

    assert "pos A A.sc 100" in ufos[0].features.text
    assert "pos A A.sc 500" in ufos[1].features.text

    assert "pos A Sacute 150" in ufos[0].features.text
    assert "pos A Sacute 300" in ufos[1].features.text
