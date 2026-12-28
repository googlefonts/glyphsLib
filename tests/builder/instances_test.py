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
import os
import glyphsLib
from glyphsLib.classes import InstanceType
from fontTools.designspaceLib import DesignSpaceDocument
from glyphsLib.builder.instances import apply_instance_data

import pytest
import py.path
from ..test_helpers import write_designspace_and_UFOs

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


@pytest.mark.parametrize(
    "instance_names",
    [None, ["Extra Light"], ["Regular", "Bold"]],
    ids=["default", "include_1", "include_2"],
)
def test_apply_instance_data(tmpdir, instance_names, ufo_module):
    font = glyphsLib.GSFont(os.path.join(DATA, "GlyphsUnitTestSans.glyphs"))
    instance_dir = "instances"
    designspace = glyphsLib.to_designspace(font, instance_dir=instance_dir)
    path = str(tmpdir / (font.familyName + ".designspace"))
    write_designspace_and_UFOs(designspace, path)

    test_designspace = DesignSpaceDocument()
    test_designspace.read(designspace.path)
    if instance_names is None:
        # Collect all instances.
        test_instances = [instance.filename for instance in test_designspace.instances]
    else:
        # Collect only selected instances.
        test_instances = [
            instance.filename
            for instance in test_designspace.instances
            if instance.styleName in instance_names
        ]

    # Generate dummy UFOs for collected instances so we don't actually need to
    # interpolate.
    tmpdir.mkdir(instance_dir)
    for instance in test_instances:
        ufo = ufo_module.Font()
        ufo.save(str(tmpdir / instance))

    ufos = apply_instance_data(designspace.path, include_filenames=test_instances)

    for filename in test_instances:
        assert os.path.isdir(str(tmpdir / filename))
    assert len(ufos) == len(test_instances)

    for ufo in ufos:
        assert ufo.info.openTypeOS2WeightClass in {
            100,
            200,
            300,
            400,
            500,
            700,
            900,
            357,
        }
        assert ufo.info.openTypeOS2WidthClass is None  # GlyphsUnitTestSans is wght only


def test_reexport_apply_instance_data():
    # this is for compatibility with fontmake
    # https://github.com/googlefonts/fontmake/issues/451
    from glyphsLib.interpolation import apply_instance_data as reexported

    assert reexported is apply_instance_data


def test_reencode_glyphs(tmpdir):
    data_dir = py.path.local(DATA)

    designspace_path = data_dir / "TestReencode.designspace"
    designspace_path.copy(tmpdir)

    ufo_path = data_dir / "TestReencode-Regular.ufo"
    ufo_path.copy(tmpdir.ensure_dir("TestReencode-Regular.ufo"))

    instance_dir = tmpdir.ensure_dir("instance_ufo")
    ufo_path.copy(instance_dir.ensure_dir("TestReencode-Regular.ufo"))
    ufo_path.copy(instance_dir.ensure_dir("TestReencodeUI-Regular.ufo"))

    ufos = apply_instance_data(str(tmpdir / "TestReencode.designspace"))

    assert len(ufos) == 2
    assert ufos[0]["A"].unicode == 0x0041
    assert ufos[0]["A.alt"].unicode is None
    assert ufos[0]["C"].unicode == 0x0043
    # Reencode Glyphs: A.alt=0041, C=
    assert ufos[1]["A"].unicode is None
    assert ufos[1]["A.alt"].unicode == 0x0041
    assert ufos[1]["C"].unicode is None


def test_glyphs3_names():
    file = "InstanceFamilyName-G3.glyphs"
    font = glyphsLib.GSFont(os.path.join(DATA, file))

    expected_names = {
        "familyName": [
            "MyFamily",
            "MyFamily",
            "MyFamily 12pt",
            "MyFamily 12pt",
            "MyFamily 72pt",
            "MyFamily 72pt",
        ],
        "preferredFamily": [
            "MyFamily",
            "MyFamily",
            "MyFamily",
            "Typographic MyFamily 12pt",
            "MyFamily",
            "MyFamily",
        ],
        "preferredFamilyName": [
            None,
            None,
            None,
            "Typographic MyFamily 12pt",
            None,
            None,
        ],
        "preferredSubfamilyName": [
            None,
            None,
            None,
            None,
            None,
            "Typographic Black",
        ],
        "windowsFamily": [
            "MyFamily Thin",
            "MyFamily Black",
            "MyFamily 12pt Thin",
            "MyFamily 12pt Black",
            "MyFamily 72pt Thin",
            "MyFamily 72pt Black",
        ],
        "fontName": [
            "MyFamily-Thin",
            "MyFamily-Black",
            "MyFamily12pt-Thin",
            "MyFamily12pt-Black",
            "MyFamily72pt-Thin",
            "MyFamily72pt-Black",
        ],
        "fullName": [
            "MyFamily Thin",
            "MyFamily Black",
            "MyFamily 12pt Thin",
            "MyFamily 12pt Black",
            "MyFamily 72pt Thin",
            "MyFamily 72pt Black",
        ],
    }

    for name, expected in expected_names.items():
        actual = [getattr(instance, name) for instance in font.instances]
        assert expected == actual, name


def test_glyphs3_mapping():
    font = glyphsLib.GSFont(os.path.join(DATA, "Glyphs3Instances.glyphs"))
    # Instance1: designspace 200 -> userspace 400
    # Instance2: designspace 800 -> userspace 900
    # Instance2: designspace 600 -> userspace 650
    doc = glyphsLib.to_designspace(font)
    assert doc.axes[0].map == [(400, 200), (600, 650), (900, 800)]
    assert doc.instances[0].location == {"Weight": 200}
    assert doc.instances[1].location == {"Weight": 800}
    assert doc.instances[2].location == {"Weight": 650}


def test_glyphs3_instance_filtering():
    font = glyphsLib.GSFont(os.path.join(DATA, "InstanceFamilyName-G3.glyphs"))
    assert len(font.instances) == 6

    # Loaded from default font family name
    assert not font.instances[0].properties
    assert not font.instances[1].properties
    assert font.instances[0].familyName == "MyFamily"
    assert font.instances[1].familyName == "MyFamily"

    # Loaded from .properties
    assert font.instances[2].familyName == "MyFamily 12pt"
    assert font.instances[3].familyName == "MyFamily 12pt"
    assert font.instances[4].familyName == "MyFamily 72pt"
    assert font.instances[5].familyName == "MyFamily 72pt"

    doc = glyphsLib.to_designspace(font)
    assert len(doc.instances) == 6

    doc = glyphsLib.to_designspace(font, family_name="MyFamily 12pt")
    assert len(doc.instances) == 2


def test_glyphs3_instance_properties(tmpdir):
    expected_num_properties = [0, 0, 1, 2, 1, 2]

    file = "InstanceFamilyName-G3.glyphs"
    font = glyphsLib.GSFont(os.path.join(DATA, file))

    for expected, instance in zip(expected_num_properties, font.instances):
        assert expected == len(instance.properties)

    font.save(tmpdir / file)
    font = glyphsLib.GSFont(tmpdir / file)

    for expected, instance in zip(expected_num_properties, font.instances):
        assert expected == len(instance.properties)


def test_numeric_instance_name(ufo_module):
    # Glyphs 2 writes numeric-looking instance names unquoted.
    font = glyphsLib.loads("""{
        .formatVersion = 2;
        familyName = "Numeric Name";
        fontMaster = (
        {
        id = "M1";
        weight = Light;
        weightValue = 0;
        },
        {
        id = "M2";
        weight = Bold;
        }
        );
        instances = (
        {
        interpolationWeight = 50;
        name = 50;
        }
        );
        unitsPerEm = 1000;
        }""")
    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)

    instance = designspace.instances[0]
    assert instance.styleName == "50"
    assert instance.name == "Numeric Name 50"
    assert instance.filename == "instance_ufos/NumericName-50.ufo"
    assert instance.styleMapFamilyName == "Numeric Name 50"
    assert instance.styleMapStyleName == "regular"


def test_rename_glyphs(tmpdir):
    font = glyphsLib.GSFont(os.path.join(DATA, "RenameGlyphsTest.glyphs"))
    instance_dir = tmpdir.ensure_dir("instance_ufo")
    designspace = glyphsLib.to_designspace(font, instance_dir=instance_dir)
    path = str(tmpdir / (font.familyName + ".designspace"))
    write_designspace_and_UFOs(designspace, path)

    ufo_path = tmpdir / "RenameGlyphsTest-Regular.ufo"
    ufo_path.copy(instance_dir.ensure_dir("RenameGlyphsTest-Straight.ufo"))
    ufo_path.copy(instance_dir.ensure_dir("RenameGlyphsTest-Swapped.ufo"))

    ufos = apply_instance_data(designspace.path)

    assert len(ufos) == 2

    assert len(ufos[0]["a"][0]) == 4  # Square
    assert len(ufos[0]["b"][0]) == 12  # Circle
    assert ufos[0]["a"].unicode == 0x0061
    assert ufos[0]["b"].unicode == 0x0062

    assert len(ufos[1]["a"][0]) == 12  # Circle
    assert len(ufos[1]["b"][0]) == 4  # Square
    assert ufos[0]["a"].unicode == 0x0061
    assert ufos[0]["b"].unicode == 0x0062


def test_rename_glyphs_missing_glyph_warns_and_skips(caplog):
    # defcon has no Font.__setitem__, so the swap only works with ufoLib2
    import ufoLib2
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    ufo_module = ufoLib2

    font = glyphsLib.GSFont(os.path.join(DATA, "RenameGlyphsTest.glyphs"))
    instance = font.instances[1]
    assert instance.name == "Swapped"
    instance.customParameters["Rename Glyphs"] = ["a=b", "c=a", "b=zzz"]
    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)

    ufo = ufo_module.Font()
    for name, unicode, width in [("a", 0x61, 100), ("b", 0x62, 200), ("c", 0x63, 300)]:
        ufo.newGlyph(name)
        ufo[name].unicode = unicode
        ufo[name].width = width

    with caplog.at_level(logging.WARNING, logger="glyphsLib.builder.custom_params"):
        apply_instance_data_to_ufo(ufo, designspace.instances[1], designspace)

    # "a=b" applied, "c=a" applied on the already swapped "a", "b=zzz" skipped
    assert ufo["a"].width == 300
    assert ufo["b"].width == 100
    assert ufo["c"].width == 200
    assert ufo["a"].unicode == 0x61
    assert ufo["b"].unicode == 0x62
    assert ufo["c"].unicode == 0x63
    assert len(caplog.records) == 1
    assert "'zzz' not found" in caplog.text
    assert "instance 'Swapped'" in caplog.text


def test_rename_glyphs_components():
    # Glyphs renames the components of the renamed glyphs along with them, and
    # leaves the components of every other glyph alone.
    import ufoLib2
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    font = glyphsLib.GSFont(os.path.join(DATA, "RenameGlyphsTest.glyphs"))
    instance = font.instances[1]
    instance.customParameters["Rename Glyphs"] = ["a.sc=a", "bb=c", "b=b.ss01"]
    designspace = glyphsLib.to_designspace(font, ufo_module=ufoLib2)

    ufo = ufoLib2.Font()
    for name in ["a", "a.sc", "x", "b", "b.ss01", "bb", "c"]:
        ufo.newGlyph(name)
    pen = ufo["a"].getPen()
    pen.moveTo((0, 0))
    pen.lineTo((0, 100))
    pen.lineTo((100, 100))
    pen.closePath()
    ufo["a.sc"].components.append(ufoLib2.objects.Component("a", (1, 0, 0, 1, 0, -130)))
    ufo["x"].components.append(ufoLib2.objects.Component("a"))
    ufo["bb"].components.append(ufoLib2.objects.Component("b"))

    apply_instance_data_to_ufo(ufo, designspace.instances[1], designspace)

    def components(name):
        return [(c.baseGlyph, c.transformation) for c in ufo[name].components]

    # "a" has the data of "a.sc", whose component now names "a.sc", which has
    # the drawing: no cycle
    assert components("a") == [("a.sc", (1, 0, 0, 1, 0, -130))]
    assert len(ufo["a"]) == 0
    assert components("a.sc") == []
    assert len(ufo["a.sc"]) == 1
    # "x" isn't renamed: it keeps "a", and so shows the drawing from "a.sc"
    assert components("x") == [("a", (1, 0, 0, 1, 0, 0))]
    # "c" has the data of "bb", whose component goes through the other swap
    assert components("c") == [("b.ss01", (1, 0, 0, 1, 0, 0))]
    assert components("bb") == []


def test_rename_glyphs_kerning():
    import ufoLib2
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    font = glyphsLib.GSFont(os.path.join(DATA, "RenameGlyphsTest.glyphs"))
    instance = font.instances[1]
    instance.customParameters["Rename Glyphs"] = ["a.sc=a", "b=c", "d=b"]
    designspace = glyphsLib.to_designspace(font, ufo_module=ufoLib2)

    ufo = ufoLib2.Font()
    for name in ["a", "a.sc", "b", "c", "d", "x"]:
        ufo.newGlyph(name)
    ufo.groups["public.kern1.A"] = ["a", "a.sc", "x"]
    ufo.groups["public.kern2.B"] = ["b", "c", "d"]
    ufo.groups["public.other"] = ["a", "b"]
    ufo.kerning[("a", "b")] = -10
    ufo.kerning[("b", "c")] = -20
    ufo.kerning[("c", "d")] = -30
    ufo.kerning[("public.kern1.A", "a")] = -40
    ufo.kerning[("x", "public.kern2.B")] = -50

    apply_instance_data_to_ufo(ufo, designspace.instances[1], designspace)

    assert dict(ufo.kerning) == {
        ("a.sc", "c"): -10,
        ("c", "d"): -20,
        ("d", "b"): -30,
        ("public.kern1.A", "a.sc"): -40,
        ("x", "public.kern2.B"): -50,
    }
    assert dict(ufo.groups) == {
        "public.kern1.A": ["a.sc", "a", "x"],
        "public.kern2.B": ["c", "d", "b"],
        "public.other": ["a", "b"],
    }


def test_static_instance_drops_bracket_glyphs():
    # https://github.com/googlefonts/fontmake/issues/629
    # before ufo2ft 3.7 the instantiator only works with ufoLib2
    import ufoLib2
    from ufo2ft.instantiator import Instantiator
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    font = glyphsLib.GSFont(os.path.join(DATA, "BracketStaticInstance.glyphs"))
    designspace = glyphsLib.to_designspace(
        font, ufo_module=ufoLib2, minimal=True, write_skipexportglyphs=True
    )
    instantiator = Instantiator.from_designspace(designspace)
    regular, bold = designspace.instances

    ufo = instantiator.generate_instance(regular)
    apply_instance_data_to_ufo(ufo, regular, designspace)

    assert not any(".BRACKET." in name for name in ufo.keys())
    assert ufo["a"].width == 500
    assert dict(ufo.kerning) == {("a", "b"): -50}
    assert ufo.lib["public.skipExportGlyphs"] == ["_bar"]

    ufo = instantiator.generate_instance(bold)
    apply_instance_data_to_ufo(ufo, bold, designspace)

    # The alternates have been swapped in; only the alternate of the
    # non-exporting _bar is left, since dollar uses it as a component.
    assert [name for name in ufo.keys() if ".BRACKET." in name] == [
        "_bar.BRACKET.varAlt01"
    ]
    assert ufo["a"].width == 600
    assert [c.baseGlyph for c in ufo["b"].components] == ["a"]
    assert [c.baseGlyph for c in ufo["dollar"].components] == ["_bar.BRACKET.varAlt01"]
    assert dict(ufo.kerning) == {("a", "b"): -50}
    assert ufo.lib["public.skipExportGlyphs"] == ["_bar", "_bar.BRACKET.varAlt01"]


def test_remove_unused_bracket_glyphs(ufo_module):
    from glyphsLib.builder.bracket_layers import remove_unused_bracket_glyphs

    ufo = ufo_module.Font()
    components = {
        "a": [],
        "a.BRACKET.varAlt01": [],
        "b": ["b.BRACKET.varAlt01"],
        "b.BRACKET.varAlt01": ["c.BRACKET.varAlt01"],
        "c.BRACKET.varAlt01": [],
        "d.BRACKET.varAlt01": ["e.BRACKET.varAlt01"],
        "e.BRACKET.varAlt01": [],
    }
    for name, base_glyphs in components.items():
        pen = ufo.newGlyph(name).getPointPen()
        for base_glyph in base_glyphs:
            pen.addComponent(base_glyph, (1, 0, 0, 1, 0, 0))
    ufo.kerning[("a", "b")] = -10
    ufo.kerning[("a.BRACKET.varAlt01", "b")] = -10
    ufo.groups["public.kern1.a"] = ["a", "a.BRACKET.varAlt01"]
    ufo.lib["public.glyphOrder"] = list(components)
    ufo.lib["public.openTypeCategories"] = {"a": "base", "a.BRACKET.varAlt01": "base"}
    ufo.features.text = "table GDEF { GlyphClassDef [d.BRACKET.varAlt01], , , ; } GDEF;"

    remove_unused_bracket_glyphs(ufo)

    # a's alternate is unused; b uses c's through its own, and the features
    # use d's, which uses e's.
    assert sorted(ufo.keys()) == [
        "a",
        "b",
        "b.BRACKET.varAlt01",
        "c.BRACKET.varAlt01",
        "d.BRACKET.varAlt01",
        "e.BRACKET.varAlt01",
    ]
    assert dict(ufo.kerning) == {("a", "b"): -10}
    assert dict(ufo.groups) == {"public.kern1.a": ["a"]}
    assert ufo.lib["public.glyphOrder"] == [
        name for name in components if name != "a.BRACKET.varAlt01"
    ]
    assert ufo.lib["public.openTypeCategories"] == {"a": "base"}


def test_rename_glyphs_variable_instance_ignored(ufo_module, caplog):
    # https://github.com/googlefonts/glyphsLib/issues/1165
    font = glyphsLib.GSFont(os.path.join(DATA, "RenameGlyphsTest.glyphs"))
    variable = glyphsLib.GSInstance()
    variable.name = "Regular"
    variable.type = InstanceType.VARIABLE
    variable.customParameters["Rename Glyphs"] = ["a=b"]
    font.instances.append(variable)

    with caplog.at_level(logging.WARNING, logger="glyphsLib.builder.custom_params"):
        designspace = glyphsLib.to_designspace(
            font, ufo_module=ufo_module, minimal=True
        )

    assert len(designspace.variableFonts) == 1
    assert "Rename Glyphs" not in str(designspace.variableFonts[0].lib)
    assert len(caplog.records) == 1
    assert "not supported for variable font instance 'Regular'" in caplog.text


def test_expand_instance_naming_tokens(ufo_module):
    from glyphsLib.builder.instances import expand_text_tokens
    from glyphsLib.builder.constants import PROPERTIES_KEY

    font = glyphsLib.GSFont()
    font.familyName = "Test"
    font.copyright = "Some rights"
    master = glyphsLib.GSFontMaster()
    master.id = "m01"
    font.masters.append(master)
    instance = glyphsLib.GSInstance()
    instance.name = "Bold"
    font.instances = [instance]

    assert expand_text_tokens("{{{familyName}}}-{{{name}}}", instance) == "Test-Bold"
    assert expand_text_tokens("{{{fullName}}}", instance) == "Test Bold"
    assert (
        expand_text_tokens("{{{familyName}}}-{{{unknownKey}}}", instance)
        == "Test-{{{unknownKey}}}"
    )
    assert expand_text_tokens("PlainName", instance) == "PlainName"
    assert expand_text_tokens(None, instance) is None
    # A font-only name (copyright) does not resolve against the instance, but
    # does resolve against the font.
    assert expand_text_tokens("{{{copyright}}}", instance) == "{{{copyright}}}"
    assert expand_text_tokens("{{{copyright}}}", font) == "Some rights"

    # End to end: tokens are expanded in the PostScript name, in the other
    # instance name properties, and in the font-level names.
    instance.customParameters["postscriptFontName"] = "{{{familyName}}}-{{{name}}}"
    instance.properties["preferredFamilyNames"] = "{{{familyName}}} Text"
    font.copyright = "(c) {{{familyName}}}"

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)
    ds_instance = designspace.instances[0]
    assert ds_instance.postScriptFontName == "Test-Bold"
    assert dict(ds_instance.lib[PROPERTIES_KEY])["preferredFamilyNames"] == "Test Text"
    assert designspace.sources[0].font.info.copyright == "(c) Test"


def _token_test_font(family_name="Test", instance_name="Bold"):
    """Minimal one-master, one-instance font with parent links set."""
    font = glyphsLib.GSFont()
    font.familyName = family_name
    master = glyphsLib.GSFontMaster()
    master.id = "m01"
    font.masters.append(master)
    instance = glyphsLib.GSInstance()
    instance.name = instance_name
    font.instances = [instance]
    return font, instance


def test_expand_font_level_name_properties(ufo_module):
    font, _instance = _token_test_font("PropOnly", "Regular")
    font.copyright = "(c) {{{familyName}}}"
    font.properties["trademarks"] = "TM {{{familyName}}}"
    font.properties["descriptions"] = "Desc {{{familyName}}}"
    font.properties["licenses"] = "Lic {{{familyName}}}"
    font.properties["sampleTexts"] = "Sample {{{familyName}}}"
    font.properties["versionString"] = "Version {{{familyName}}}"
    font.properties["manufacturers"] = "Mfg {{{familyName}}}"
    font.properties["designers"] = "Des {{{familyName}}}"

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)
    info = designspace.sources[0].font.info

    assert info.copyright == "(c) PropOnly"
    assert info.trademark == "TM PropOnly"
    assert info.openTypeNameDescription == "Desc PropOnly"
    assert info.openTypeNameLicense == "Lic PropOnly"
    assert info.openTypeNameSampleText == "Sample PropOnly"
    assert info.openTypeNameVersion == "Version PropOnly"
    assert info.openTypeNameManufacturer == "Mfg PropOnly"
    assert info.openTypeNameDesigner == "Des PropOnly"


def test_expand_font_and_instance_custom_parameter_names(ufo_module):
    from glyphsLib.builder.constants import CUSTOM_PARAMETERS_KEY
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    font, instance = _token_test_font("CpOnly", "Bold")
    font.copyright = "(c) {{{familyName}}}"
    font.customParameters["versionString"] = "CPVer {{{familyName}}}"
    font.customParameters["trademark"] = "CPFontTM {{{familyName}}}"
    font.customParameters["description"] = "CPDesc {{{familyName}}}"
    font.customParameters["license"] = "CPLic {{{familyName}}}"
    font.customParameters["sampleText"] = "CPSample {{{familyName}}}"

    instance.customParameters["postscriptFontName"] = "{{{familyName}}}-{{{name}}}"
    instance.customParameters["preferredFamilyName"] = "CP {{{familyName}}}"
    instance.customParameters["postscriptFullName"] = "CPFull {{{familyName}}}"
    instance.customParameters["trademark"] = "CPTM {{{familyName}}}"

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)
    info = designspace.sources[0].font.info
    assert info.copyright == "(c) CpOnly"
    assert info.openTypeNameVersion == "CPVer CpOnly"
    assert info.trademark == "CPFontTM CpOnly"
    assert info.openTypeNameDescription == "CPDesc CpOnly"
    assert info.openTypeNameLicense == "CPLic CpOnly"
    assert info.openTypeNameSampleText == "CPSample CpOnly"

    ds_instance = designspace.instances[0]
    assert ds_instance.postScriptFontName == "CpOnly-Bold"
    # Tokens must be expanded in Designspace custom parameters as well.
    cps = dict(ds_instance.lib.get(CUSTOM_PARAMETERS_KEY) or [])
    assert cps.get("preferredFamilyName") == "CP CpOnly"
    assert cps.get("postscriptFullName") == "CPFull CpOnly"
    assert cps.get("trademark") == "CPTM CpOnly"

    ufo = ufo_module.Font()
    apply_instance_data_to_ufo(ufo, ds_instance, designspace)
    assert ufo.info.openTypeNamePreferredFamilyName == "CP CpOnly"
    assert ufo.info.postscriptFullName == "CPFull CpOnly"
    assert ufo.info.trademark == "CPTM CpOnly"


def test_expand_variable_instance_naming_tokens(ufo_module):
    from glyphsLib.classes import InstanceType

    font = glyphsLib.GSFont()
    font.familyName = "VFBase"
    master = glyphsLib.GSFontMaster()
    master.id = "m01"
    font.masters.append(master)

    variable = glyphsLib.GSInstance()
    variable.name = "Regular"
    variable.type = InstanceType.VARIABLE
    variable.properties["postscriptFontName"] = "{{{familyName}}}VF"
    variable.properties["preferredFamilyNames"] = "{{{familyName}}} Pref"

    static = glyphsLib.GSInstance()
    static.name = "Bold"
    static.properties["postscriptFontName"] = "{{{familyName}}}-{{{name}}}"

    font.instances = [variable, static]

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)

    assert len(designspace.variableFonts) == 1
    info = designspace.variableFonts[0].lib["public.fontInfo"]
    assert info.get("postscriptFontName") == "VFBaseVF"
    assert info.get("openTypeNamePreferredFamilyName") == "VFBase Pref"

    # Static sibling on the same file still expands.
    assert designspace.instances[0].postScriptFontName == "VFBase-Bold"


def test_expand_font_level_tokens_in_instance_context(ufo_module):
    from glyphsLib.builder.instances import apply_instance_data_to_ufo

    font, instance = _token_test_font("Acme", "Bold")
    instance.properties["familyNames"] = "Other"
    font.copyright = "(c) {{{familyName}}}"
    font.properties["trademarks"] = "TM {{{familyName}}}"
    font.properties["descriptions"] = "Desc {{{familyName}}}"
    font.properties["licenses"] = "Lic {{{familyName}}}"
    font.properties["sampleTexts"] = "Sample {{{familyName}}}"
    font.properties["versionString"] = "Version {{{familyName}}}"
    font.properties["manufacturers"] = "Mfg {{{familyName}}}"
    font.properties["designers"] = "Des {{{familyName}}}"

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)
    ds_instance = designspace.instances[0]
    assert ds_instance.familyName == "Other"

    ufo = ufo_module.Font()
    master_info = designspace.sources[0].font.info
    for attr in (
        "copyright",
        "trademark",
        "openTypeNameDescription",
        "openTypeNameLicense",
        "openTypeNameSampleText",
        "openTypeNameVersion",
        "openTypeNameManufacturer",
        "openTypeNameDesigner",
        "familyName",
        "styleName",
    ):
        value = getattr(master_info, attr, None)
        if value is not None:
            setattr(ufo.info, attr, value)

    apply_instance_data_to_ufo(ufo, ds_instance, designspace)
    if ds_instance.familyName is not None:
        ufo.info.familyName = ds_instance.familyName
    if ds_instance.styleName is not None:
        ufo.info.styleName = ds_instance.styleName

    assert ufo.info.familyName == "Other"
    assert ufo.info.copyright == "(c) Other"
    assert ufo.info.trademark == "TM Other"
    assert ufo.info.openTypeNameDescription == "Desc Other"
    assert ufo.info.openTypeNameLicense == "Lic Other"
    assert ufo.info.openTypeNameSampleText == "Sample Other"
    assert ufo.info.openTypeNameVersion == "Version Other"
    assert ufo.info.openTypeNameManufacturer == "Mfg Other"
    assert ufo.info.openTypeNameDesigner == "Des Other"
