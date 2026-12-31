# coding=UTF-8
#
# Copyright 2016 Google Inc. All Rights Reserved.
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

import logging
from pathlib import Path

import pytest

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from glyphsLib import to_ufos, load
from glyphsLib.classes import (
    GSFont,
    GSFontMaster,
    GSGlyph,
    GSLayer,
    GSPath,
    GSNode,
    GSSmartComponentAxis,
    GSComponent,
)

# https://glyphsapp.com/tutorials/smart-components


@pytest.fixture
def smart_font():
    """Make a font with a smart component in the shape of a rectangle."""
    font = GSFont()
    master = GSFontMaster()
    font.masters.append(master)

    rectangle = GSGlyph()
    rectangle.name = "_part.rectangle"
    # Could also be rectangle.name = '_smart.rectangle'
    font.glyphs.append(rectangle)

    # Three axes
    width = GSSmartComponentAxis()
    width.name = "Width"
    # This one is easy 0-1
    width.bottomValue = 0.0
    width.topValue = 1.0
    rectangle.smartComponentAxes.append(width)

    height = GSSmartComponentAxis()
    height.name = "Height"
    # This one is off the origin
    height.bottomValue = 100
    height.topValue = 500
    rectangle.smartComponentAxes.append(height)

    shift = GSSmartComponentAxis()
    shift.name = "Shift"
    # This one has negative values
    shift.bottomValue = -100
    shift.topValue = 0
    rectangle.smartComponentAxes.append(shift)

    # Four masters
    regular = GSLayer()
    regular.layerId = font.masters[0].id
    regular.associatedMasterId = font.masters[0].id
    regular.width = 300
    rectangle.layers.append(regular)
    regular.paths.append(rectangle_path(100, 100, 100, 100))
    regular.smartComponentPoleMapping["Width"] = 1  # 1 is bottom pole
    regular.smartComponentPoleMapping["Height"] = 1
    regular.smartComponentPoleMapping["Shift"] = 2  # 2 is the top pole

    wide = GSLayer()
    wide.name = "Wide"
    wide.layerId = "wide"
    wide.associatedMasterId = font.masters[0].id
    wide.width = 700
    rectangle.layers.append(wide)
    wide.paths.append(rectangle_path(100, 100, 500, 100))
    wide.smartComponentPoleMapping["Width"] = 2
    wide.smartComponentPoleMapping["Height"] = 1
    wide.smartComponentPoleMapping["Shift"] = 2

    tall = GSLayer()
    tall.name = "Tall"
    tall.layerId = "tall"
    tall.associatedMasterId = font.masters[0].id
    tall.width = 300
    rectangle.layers.append(tall)
    tall.paths.append(rectangle_path(100, 100, 100, 500))
    tall.smartComponentPoleMapping["Width"] = 1
    tall.smartComponentPoleMapping["Height"] = 2
    tall.smartComponentPoleMapping["Shift"] = 2

    shifted = GSLayer()
    shifted.name = "Shifted"
    shifted.layerId = "shifted"
    shifted.associatedMasterId = font.masters[0].id
    shifted.width = 100
    rectangle.layers.append(shifted)
    shifted.paths.append(rectangle_path(0, 0, 100, 100))
    shifted.smartComponentPoleMapping["Width"] = 1
    shifted.smartComponentPoleMapping["Height"] = 1
    shifted.smartComponentPoleMapping["Shift"] = 1

    # Also add a normal glyph in which we can instanciate the component
    a = GSGlyph()
    a.name = "a"
    font.glyphs.append(a)
    regular = GSLayer()
    regular.layerId = font.masters[0].id
    regular.associatedMasterId = font.masters[0].id
    regular.width = 1000
    a.layers.append(regular)

    component = GSComponent(rectangle.name)
    component.smartComponentValues = {}
    regular.components.append(component)

    return font


def rectangle_path(x, y, w, h):
    path = GSPath()
    # draw a rect counter-clockwise (to the right, top, left and close)
    path.nodes.append(GSNode((x, y)))
    path.nodes.append(GSNode((x + w, y)))
    path.nodes.append(GSNode((x + w, y + h)))
    path.nodes.append(GSNode((x, y + h)))
    return path


@pytest.mark.parametrize(
    "values,expected_rect",
    [
        # Eight corners
        ({"Width": 0, "Height": 100, "Shift": 0}, (100, 100, 100, 100)),
        ({"Width": 1, "Height": 100, "Shift": 0}, (100, 100, 500, 100)),
        ({"Width": 0, "Height": 500, "Shift": 0}, (100, 100, 100, 500)),
        ({"Width": 1, "Height": 500, "Shift": 0}, (100, 100, 500, 500)),
        ({"Width": 0, "Height": 100, "Shift": -100}, (0, 0, 100, 100)),
        ({"Width": 1, "Height": 100, "Shift": -100}, (0, 0, 500, 100)),
        ({"Width": 0, "Height": 500, "Shift": -100}, (0, 0, 100, 500)),
        ({"Width": 1, "Height": 500, "Shift": -100}, (0, 0, 500, 500)),
        # Some points in the middle
        ({"Width": 0.5, "Height": 300, "Shift": -50}, (50, 50, 300, 300)),
        # Extrapolation
        ({"Width": 0, "Height": 800, "Shift": 0}, (100, 100, 100, 800)),
    ],
)
def test_smart_component_regular(values, expected_rect, smart_font):
    component = smart_font.glyphs["a"].layers[0].components[0]
    for key, value in values.items():
        component.smartComponentValues[key] = value

    (ufo,) = to_ufos(smart_font)

    rect, clockwise = get_rectangle_data(ufo)
    assert rect == expected_rect
    assert not clockwise


def test_smart_component_drops_offcurves_before_lines(smart_font, ufo_module):
    rectangle = smart_font.glyphs["_part.rectangle"]
    for layer in rectangle.layers:
        # An invalid control before the rectangle's final line endpoint.
        layer.paths[0].nodes.insert(3, GSNode((1000, 1000), "offcurve"))
    component = smart_font.glyphs["a"].layers[0].components[0]
    component.smartComponentValues = {"Width": 0.5, "Height": 300, "Shift": -50}

    (ufo,) = to_ufos(smart_font, ufo_module=ufo_module)

    contour = ufo["a"][0]
    assert [(p.x, p.y, p.segmentType) for p in contour] == [
        (50, 350, "line"),
        (50, 50, "line"),
        (350, 50, "line"),
        (350, 350, "line"),
    ]
    # Drawing the interpolated component must leave the source masters intact.
    assert all(len(layer.paths[0].nodes) == 5 for layer in rectangle.layers)
    assert all(layer.paths[0].nodes[3].type == "offcurve" for layer in rectangle.layers)


@pytest.mark.parametrize(
    "values,expected_rect",
    [
        # Eight corners
        ({"Width": 0, "Height": 100, "Shift": 0}, (-200, 100, 100, 100)),
        ({"Width": 1, "Height": 100, "Shift": 0}, (-600, 100, 500, 100)),
        ({"Width": 0, "Height": 500, "Shift": 0}, (-200, 100, 100, 500)),
        ({"Width": 1, "Height": 500, "Shift": 0}, (-600, 100, 500, 500)),
        ({"Width": 0, "Height": 100, "Shift": -100}, (-100, 0, 100, 100)),
        ({"Width": 1, "Height": 100, "Shift": -100}, (-500, 0, 500, 100)),
        ({"Width": 0, "Height": 500, "Shift": -100}, (-100, 0, 100, 500)),
        ({"Width": 1, "Height": 500, "Shift": -100}, (-500, 0, 500, 500)),
        # Some points in the middle
        ({"Width": 0.5, "Height": 300, "Shift": -50}, (-350, 50, 300, 300)),
        # Extrapolation
        ({"Width": 0, "Height": 800, "Shift": 0}, (-200, 100, 100, 800)),
    ],
)
def test_smart_component_regular_flipped_x(values, expected_rect, smart_font):
    # same as test_smart_component_regular but with transform that flips x
    component = smart_font.glyphs["a"].layers[0].components[0]
    component.transform = (-1.0, 0, 0, 1, 0, 0)
    for key, value in values.items():
        component.smartComponentValues[key] = value

    (ufo,) = to_ufos(smart_font)

    rect, clockwise = get_rectangle_data(ufo)
    assert rect == expected_rect
    # after decomposing the flipped component, the original counter-clockwise
    # path direction should not change
    assert not clockwise


def get_rectangle_data(ufo, glyph_name="a"):
    """Retrieve the results of the smart component interpolation."""
    a = ufo[glyph_name]
    contour = a[0]

    left = min(node.x for node in contour)
    right = max(node.x for node in contour)
    top = max(node.y for node in contour)
    bottom = min(node.y for node in contour)

    pen = AreaPen(ufo)
    contour.draw(pen)
    clockwise = pen.value < 0

    return (left, bottom, right - left, top - bottom), clockwise


def test_smarts_with_one_master(datadir, ufo_module):
    file = "DumbSmarts.glyphs"
    with open(str(datadir.join(file)), encoding="utf-8") as f:
        original_glyphs_font = load(f)

    ufos = to_ufos(original_glyphs_font, ufo_module=ufo_module)

    assert len(ufos[0]["lam-ar.swsh"].components) == 1
    assert len(ufos[0]["lam-ar.swsh"]) == 1
    assert len(ufos[1]["lam-ar.swsh"].components) == 1
    assert len(ufos[1]["lam-ar.swsh"]) == 1


def test_nested_smart_components(datadir):
    """Test that nested smart components are instantiated correctly.

    This test verifies that if a smart component contains other smart
    components, those nested components are instantiated before the parent.
    See https://github.com/googlefonts/glyphsLib/issues/1111
    """
    with open(str(datadir.join("NestedSmartComponent.glyphs")), encoding="utf-8") as f:
        font = load(f)

    (ufo,) = to_ufos(font)

    # The 'w' glyph should have 4 contours after smart component instantiation
    w = ufo["w"]
    assert len(w) == 4, f"Expected 4 contours in 'w', got {len(w)}"

    # Get bounding boxes of each contour
    bboxes = []
    for contour in w:
        left = min(pt.x for pt in contour)
        bottom = min(pt.y for pt in contour)
        right = max(pt.x for pt in contour)
        top = max(pt.y for pt in contour)
        bboxes.append((left, bottom, right, top))

    # Sort bboxes by x position to get consistent order
    bboxes = sorted(bboxes, key=lambda b: (b[0], b[1]))

    # Expected bounding boxes based on the fontc test:
    # Two components on the left (x=0-400) and two on the right (x=500-550)
    # Each component has a top part (y=200-400) and bottom part (y=0-100)
    expected = [
        (0.0, 0.0, 400.0, 100.0),  # left bottom
        (0.0, 200.0, 400.0, 400.0),  # left top
        (500.0, 0.0, 550.0, 100.0),  # right bottom
        (500.0, 200.0, 550.0, 400.0),  # right top
    ]

    assert bboxes == expected, f"Expected bboxes {expected}, got {bboxes}"


def test_smart_component_at_default_location(smart_font):
    """Test that a smart component with empty smartComponentValues is decomposed.

    When a smart component is placed at its default location, Glyphs.app doesn't
    store the 'piece' attribute, so smartComponentValues is empty. The component
    should still be decomposed (not left as a component reference), because other
    masters may have non-default values and all masters need compatible outlines.

    See https://github.com/googlefonts/glyphsLib/issues/1134
    """
    component = smart_font.glyphs["a"].layers[0].components[0]
    # Leave smartComponentValues empty — this is the bug scenario
    assert component.smartComponentValues == {}

    (ufo,) = to_ufos(smart_font)

    a = ufo["a"]
    # The smart component should have been decomposed into a contour,
    # not left as a component reference
    assert len(a) == 1, f"Expected 1 contour (decomposed), got {len(a)} contours"
    assert (
        len(a.components) == 0
    ), f"Expected 0 components (decomposed), got {len(a.components)}"

    # At default location (Width=0, Height=100, Shift=0), the rectangle
    # should match the default master: (100, 100, 100, 100)
    rect, clockwise = get_rectangle_data(ufo)
    assert rect == (100, 100, 100, 100)
    assert not clockwise


@pytest.mark.parametrize(
    "values,expected_rect",
    [
        ({"Width": 0, "Height": 100, "Shift": 0}, (100, 100, 100, 100)),
        ({"Width": 1, "Height": 100, "Shift": 0}, (100, 100, 500, 100)),
        ({"Width": 0.5, "Height": 300, "Shift": -50}, (50, 50, 300, 300)),
    ],
)
def test_smart_component_repeated_locations(values, expected_rect, smart_font):
    # Two layers repeat the pole mapping of an earlier one. The first layer at each
    # location is used: https://github.com/googlefonts/glyphsLib/issues/927
    rectangle = smart_font.glyphs["_part.rectangle"]
    for original in list(rectangle.layers)[:2]:
        repeated = GSLayer()
        repeated.name = "Repeated"
        repeated.layerId = f"repeats {original.layerId}"
        repeated.associatedMasterId = original.associatedMasterId
        rectangle.layers.append(repeated)
        repeated.smartComponentPoleMapping.update(original.smartComponentPoleMapping)
        # Not even compatible with the first layer
        repeated.paths.append(rectangle_path(7, 7, 7, 7))
        repeated.paths[0].nodes.append(GSNode((0, 10)))

    component = smart_font.glyphs["a"].layers[0].components[0]
    component.smartComponentValues = values
    (ufo,) = to_ufos(smart_font)
    rect, _ = get_rectangle_data(ufo)
    assert rect == expected_rect


@pytest.fixture
def missing_poles_font():
    # Expected outlines below come from native Glyphs 3.5 (3532) exports.
    return GSFont(Path(__file__).parent / "data" / "SmartComponentMissingPoles.glyphs")


@pytest.fixture
def missing_poles_font_with_upper(missing_poles_font):
    # Add a third layer with its square at x=700, mapped to U's top pole.
    # Its X pole is omitted, so it inherits the default layer's X pole.
    part = missing_poles_font.glyphs["_part"]
    upper = GSLayer()
    upper.layerId = "upper"
    upper.associatedMasterId = part.layers[0].layerId
    upper.paths.append(rectangle_path(700, 0, 20, 20))
    part.layers.append(upper)
    upper.smartComponentPoleMapping = {"U": 2}
    return missing_poles_font


def assert_smart_component_bounds(font, values, expected_bounds):
    font.glyphs["a"].layers[0].components[0].smartComponentValues = values
    (ufo,) = to_ufos(font)
    assert not ufo["a"].components
    pen = BoundsPen(ufo)
    ufo["a"].draw(pen)
    assert pen.bounds == expected_bounds


def test_missing_default_pole_uses_top(missing_poles_font):
    # The default square at x=100 omits X, so it belongs to the top endpoint,
    # X=80. The alternate at x=300 is at X=-20, so X=30 must put the square
    # halfway between them, at x=200.
    assert_smart_component_bounds(missing_poles_font, {"X": 30}, (200, 0, 220, 20))


def test_missing_default_pole_with_only_top_layers(missing_poles_font):
    # Both layers are at X's top pole, implicitly on the default layer.
    # X=30 must not move the outline; U=50 puts it halfway from x=100 to x=300.
    part = missing_poles_font.glyphs["_part"]
    part.layers[1].smartComponentPoleMapping = {"X": 2, "U": 2}
    assert_smart_component_bounds(
        missing_poles_font, {"X": 30, "U": 50}, (200, 0, 220, 20)
    )


@pytest.mark.parametrize("base_pole,alternate_pole", [(1, 2), (2, 1)])
def test_missing_alternate_pole_inherits_default(
    missing_poles_font_with_upper, base_pole, alternate_pole
):
    # The upper square at x=700 omits X and must inherit either default pole.
    # At X=30, U=50, the X and U deltas add 100 and 300 to the default x=100,
    # placing the interpolated square at x=500 for both pole directions.
    font = missing_poles_font_with_upper
    part = font.glyphs["_part"]
    part.layers[0].smartComponentPoleMapping["X"] = base_pole
    part.layers[1].smartComponentPoleMapping["X"] = alternate_pole
    assert_smart_component_bounds(font, {"X": 30, "U": 50}, (500, 0, 520, 20))


def test_empty_default_mapping_participates(missing_poles_font_with_upper):
    # An empty mapping still puts the default layer at both top poles.
    # X=80 selects the default X pole; U=50 adds half the upper layer's delta:
    # 100 + (700 - 100) / 2 = 400. Dropping the default layer would give 500.
    font = missing_poles_font_with_upper
    base, alternate, upper = font.glyphs["_part"].layers
    base.smartComponentPoleMapping = {}
    alternate.smartComponentPoleMapping = {"X": 1}
    upper.smartComponentPoleMapping = {"U": 1}
    assert_smart_component_bounds(font, {"X": 80, "U": 50}, (400, 0, 420, 20))


def smart_font_without_poles(num_masters=1, poles_in_first_master=False):
    """Make a font whose smart glyph declares an axis but, unless
    poles_in_first_master is set, has no layer mapped to a pole. Glyph "a" uses
    it twice in every master."""
    font = GSFont()
    for _ in range(num_masters):
        font.masters.append(GSFontMaster())

    part = GSGlyph()
    part.name = "_part.noPoles"
    font.glyphs.append(part)
    axis = GSSmartComponentAxis()
    axis.name = "Length"
    axis.bottomValue = 0
    axis.topValue = 100
    part.smartComponentAxes.append(axis)

    a = GSGlyph()
    a.name = "a"
    font.glyphs.append(a)

    for i, master in enumerate(font.masters):
        layer = GSLayer()
        layer.layerId = master.id
        layer.associatedMasterId = master.id
        layer.width = 300
        layer.paths.append(rectangle_path(100, 100, 100, 100))
        part.layers.append(layer)
        if i == 0 and poles_in_first_master:
            layer.smartComponentPoleMapping["Length"] = 1
            long = GSLayer()
            long.name = "Long"
            long.layerId = "long"
            long.associatedMasterId = master.id
            long.width = 300
            long.paths.append(rectangle_path(100, 100, 500, 100))
            part.layers.append(long)
            long.smartComponentPoleMapping["Length"] = 2

        layer = GSLayer()
        layer.layerId = master.id
        layer.associatedMasterId = master.id
        layer.width = 1000
        layer.components.append(GSComponent(part.name))
        layer.components.append(GSComponent(part.name))
        a.layers.append(layer)

    return font


def test_smart_component_without_pole_layers(caplog):
    """A glyph that declares smart component axes but has no layer mapped to a
    pole has nothing to interpolate. Glyphs.app exports such a component as a
    regular component; so should we, instead of raising.

    Noto Sans Bengali has 22 such glyphs (iMatra-beng and its alternates), which
    made the family unbuildable from glyphsLib 6.13.0 on.
    """
    font = smart_font_without_poles(num_masters=2)

    with caplog.at_level(logging.DEBUG, logger="glyphsLib.builder"):
        ufos = to_ufos(font)

    for ufo in ufos:
        assert [c.baseGlyph for c in ufo["a"].components] == ["_part.noPoles"] * 2
        assert len(ufo["a"]) == 0
    # logged once per glyph, not once per use
    records = [r for r in caplog.records if "no layers mapped to poles" in r.message]
    assert len(records) == 1
    assert records[0].levelno == logging.DEBUG


def test_smart_component_with_poles_in_some_masters_only():
    """Keeping the component in one master while decomposing it in another would
    make the masters incompatible, so this still raises."""
    font = smart_font_without_poles(num_masters=2, poles_in_first_master=True)

    with pytest.raises(ValueError, match="Could not find any masters"):
        to_ufos(font)
