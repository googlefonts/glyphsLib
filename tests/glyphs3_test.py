import openstep_plist
import pytest

import glyphsLib
from glyphsLib.classes import GSFont, GSFontMaster, GSAlignmentZone, GSPath, GSComponent


def test_metrics():
    font = GSFont()
    master = GSFontMaster()
    font.masters.append(master)
    master.ascender = 400
    assert master.ascender == 400
    assert master.metrics[0].position == 400


def test_glyphs3_italic_angle(datadir):
    with open(str(datadir.join("Italic-G3.glyphs"))) as f:
        font = glyphsLib.load(f)
    assert font.masters[0].italicAngle == 11


def test_glyphspackage_load(datadir):
    expected = [
        "A",
        "Adieresis",
        "a",
        "adieresis",
        "h",
        "m",
        "n",
        "a.sc",
        "dieresis",
        "_part.shoulder",
        "_part.stem",  # Deliberately removed from glyph order file
    ]
    font1 = glyphsLib.load(str(datadir.join("GlyphsUnitTestSans3.glyphs")))
    font2 = glyphsLib.load(str(datadir.join("GlyphsUnitTestSans3.glyphspackage")))
    assert [glyph.name for glyph in font2.glyphs] == expected
    assert glyphsLib.dumps(font1) == glyphsLib.dumps(font2)

    font1 = glyphsLib.load(str(datadir.join("GlyphsUnitTestSans3.glyphs")))
    font2 = GSFont(str(datadir.join("GlyphsUnitTestSans3.glyphspackage")))
    assert [glyph.name for glyph in font2.glyphs] == expected
    assert glyphsLib.dumps(font1) == glyphsLib.dumps(font2)


def test_glyphspackage_save(datadir, tmp_path):
    source = str(datadir.join("GlyphsUnitTestSans3.glyphs"))
    expected = glyphsLib.dumps(GSFont(source))
    font = GSFont(source)
    package = tmp_path / "Font.glyphspackage"
    font.save(package)

    def read_plist(name):
        with (package / name).open(encoding="utf-8") as f:
            return openstep_plist.load(f)

    info = read_plist("fontinfo.plist")
    assert "glyphs" not in info
    assert "DisplayStrings" not in info
    assert read_plist("UIState.plist")["displayStrings"] == font.DisplayStrings
    assert read_plist("order.plist") == [glyph.name for glyph in font.glyphs]
    for name, filename in [("A", "A_.glyph"), ("a", "a.glyph")]:
        assert read_plist("glyphs/" + filename)["glyphname"] == name
    saved = GSFont(package)
    assert glyphsLib.dumps(GSFont(package)) == expected
    with pytest.raises(FileExistsError):
        saved.save(package)
    saved.save()
    assert glyphsLib.dumps(GSFont(package)) == expected


def test_glyphspackage_update_and_save_as(tmp_path):
    font = GSFont()
    font.format_version = 3
    font.glyphs.append(glyphsLib.GSGlyph("old"))
    font.DisplayStrings = ["old"]
    package = tmp_path / "Existing.glyphspackage"
    font.save(package)
    (package / "notes.txt").write_text("notes")
    (package / "glyphs" / "notes.txt").write_text("glyph notes")
    (package / "UIState.plist").write_text("{displayStrings = (old); custom = yes;}")

    saved = GSFont(package)
    del saved.glyphs["old"]
    saved.glyphs.append(glyphsLib.GSGlyph("new"))
    saved.DisplayStrings = []
    saved.save()
    assert [glyph.name for glyph in GSFont(package).glyphs] == ["new"]
    assert (package / "notes.txt").read_text() == "notes"
    assert (package / "glyphs" / "notes.txt").read_text() == "glyph notes"
    with (package / "UIState.plist").open() as fp:
        assert openstep_plist.load(fp) == {"custom": "yes"}

    with pytest.raises(FileExistsError):
        font.save(package)
    font.save(package, overwrite=True)
    assert [glyph.name for glyph in GSFont(package).glyphs] == ["old"]
    assert not (package / "notes.txt").exists()


def test_glyphspackage_save_colliding_filenames(tmp_path):
    font = GSFont()
    font.format_version = 3
    for name in [".notdef", "_notdef"]:
        font.glyphs.append(glyphsLib.GSGlyph(name))
    package = tmp_path / "Collision.glyphspackage"
    font.save(package)
    assert [glyph.name for glyph in GSFont(package).glyphs] == [".notdef", "_notdef"]


def test_glyphspackage_save_failure(tmp_path, monkeypatch):
    font = GSFont()
    font.format_version = 3
    font.glyphs.append(glyphsLib.GSGlyph("a"))
    package = tmp_path / "Font.glyphspackage"

    def fail(self, writer):
        raise ValueError("glyph serialization failed")

    existing = tmp_path / "Existing.glyphspackage"
    font.save(existing)
    monkeypatch.setattr(glyphsLib.GSGlyph, "_serialize_to_plist", fail)
    with pytest.raises(ValueError, match="glyph serialization failed"):
        font.save(package)
    with pytest.raises(ValueError, match="glyph serialization failed"):
        font.save(existing, overwrite=True)
    assert list(tmp_path.iterdir()) == [existing]
    assert [glyph.name for glyph in GSFont(existing).glyphs] == ["a"]


def test_glyphspackage_requires_format_3(tmp_path):
    font = GSFont()
    package = tmp_path / "Font.glyphspackage"
    with pytest.raises(ValueError, match="format version 3"):
        font.save(package)
    assert not package.exists()


def test_glyphs3_alignment_zones(datadir):
    font = glyphsLib.load(str(datadir.join("GlyphsUnitTestSans3.glyphs")))
    master = font.masters[0]

    assert master.alignmentZones != []

    # As per classes_tests::GSAlignmentZoneFromFileTest
    zones = [(800, 10), (700, 10), (470, 10), (0, -10), (-200, -10)]
    for i, (pos, size) in enumerate(zones):
        assert master.alignmentZones[i].position == pos
        assert master.alignmentZones[i].size == size

    assert len(master.alignmentZones) == 5

    # alignmentZones can be set as tuples or instances
    master.alignmentZones = [GSAlignmentZone(800, 10), GSAlignmentZone(0, -10)]

    assert master.alignmentZones[-2].position == 800
    assert master.alignmentZones[-2].size == 10

    assert master.alignmentZones[-1].position == 0
    assert master.alignmentZones[-1].size == -10

    assert len(master.alignmentZones) == 2

    # Duplicates should get added only once
    master.alignmentZones = [(0, -10), (0, -10)]
    assert len(master.alignmentZones) == 1

    # Let it be emptyable
    master.alignmentZones = []
    assert len(master.alignmentZones) == 0

    # Non-list values not allowed
    with pytest.raises(TypeError):
        master.alignmentZones = (800, 10)

    with pytest.raises(TypeError):
        master.alignmentZones = 800

    with pytest.raises(TypeError):
        master.alignmentZones = "800"

    # Only tuples and GSAlignmentZone allowed inside
    with pytest.raises(TypeError):
        master.alignmentZones = [False, True]

    with pytest.raises(TypeError):
        master.alignmentZones = [[0, -10], [800, 10]]

    with pytest.raises(TypeError):
        master.alignmentZones = ["", ""]


def test_glyphs3_stems(datadir):
    font = glyphsLib.load(str(datadir.join("GlyphsUnitTestSans3.glyphs")))
    master = font.masters[0]

    assert master.verticalStems == [17, 19]
    assert master.horizontalStems == [16, 16, 18]


def test_glyphs2_rtl_kerning(datadir, ufo_module):
    file = "RTL_kerning_v2.glyphs"
    with open(str(datadir.join(file)), encoding="utf-8") as f:
        font = glyphsLib.load(f)

    designspace = glyphsLib.to_designspace(font, ufo_module=ufo_module)
    ufos = [source.font for source in designspace.sources]
    print(file, ufos[0].groups)
    assert ufos[0].groups["public.kern1.reh-ar"] == ["reh-ar"]
    assert ufos[0].groups["public.kern2.hah-ar.init.swsh"] == ["hah-ar.init.swsh"]
    assert (
        ufos[0].kerning[("public.kern1.reh-ar", "public.kern2.hah-ar.init.swsh")] == -50
    )

    assert ufos[0].kerning[("he-hb", "he-hb")] == -21


def test_glyphs3_rtl_kerning(datadir, ufo_module):
    file = "RTL_kerning_v3.glyphs"
    with open(str(datadir.join(file)), encoding="utf-8") as f:
        original_glyphs_font = glyphsLib.load(f)

    # First conversion to UFO
    designspace = glyphsLib.to_designspace(original_glyphs_font, ufo_module=ufo_module)
    first_derivative_ufos = [source.font for source in designspace.sources]

    assert first_derivative_ufos[0].groups == {
        "public.kern1.A": ["A"],
        "public.kern2.A": ["A"],
        "public.kern1.quotesingle": ["quotesingle"],
        "public.kern2.quotesingle": ["quotesingle"],
        "public.kern1.hah-ar.init": ["hah-ar.init"],
        "public.kern2.hah-ar.init.swsh": ["hah-ar.init.swsh"],
        "public.kern2.left-one-ar": ["one-ar", "one-ar.wide"],
        "public.kern1.reh-ar": ["reh-ar"],
        "public.kern1.leftAlef": ["alef-hb"],
        "public.kern1.leftBet": ["bet-hb"],
        "public.kern2.rightBet": ["bet-hb"],
    }
    assert first_derivative_ufos[0].kerning == {
        ("public.kern1.A", "public.kern2.quotesingle"): -49,
        # the (@quotesingle, @A) pair should not be overwritten by the
        # (@quotesingle, @rightBet), both can co-exist in the combined kerning
        # https://github.com/googlefonts/glyphsLib/issues/1039
        ("public.kern1.quotesingle", "public.kern2.A"): -49,
        ("public.kern1.quotesingle", "public.kern2.rightBet"): -20,
        ("public.kern1.leftBet", "public.kern2.quotesingle"): -30,
        ("public.kern1.leftBet", "public.kern2.rightAlef"): 20,
        ("public.kern1.leftAlef", "public.kern2.rightBet"): -20,
        ("public.kern1.leftAlef", "he-hb"): 4,
        ("public.kern1.reh-ar", "public.kern2.hah-ar.init.swsh"): -50,
        ("he-hb", "public.kern2.rightAlef"): -2,
        ("he-hb", "he-hb"): -21,
    }

    # Round-tripping back to Glyphs
    round_tripped_glyphs_font = glyphsLib.to_glyphs(first_derivative_ufos)

    # Second conversion back to UFO
    designspace = glyphsLib.to_designspace(
        round_tripped_glyphs_font, ufo_module=ufo_module
    )
    second_derivative_ufos = [source.font for source in designspace.sources]

    # Comparing kerning between first and second derivative UFOs:
    # Round-tripped RTL kernining ends up as LTR kerning, but at least it's lossless
    # and produces correct results.
    assert first_derivative_ufos[0].groups == second_derivative_ufos[0].groups
    assert first_derivative_ufos[0].kerning == second_derivative_ufos[0].kerning
    assert first_derivative_ufos[1].groups == second_derivative_ufos[1].groups
    assert first_derivative_ufos[1].kerning == second_derivative_ufos[1].kerning
    # Check that groups within one font are identical after pruning
    assert first_derivative_ufos[0].groups == first_derivative_ufos[1].groups
    assert second_derivative_ufos[0].groups == second_derivative_ufos[1].groups


def test_glyphs3_shape_order(datadir, ufo_module):
    file = "ShapeOrder.glyphs"
    with open(str(datadir.join(file)), encoding="utf-8") as f:
        original_glyphs_font = glyphsLib.load(f)

    designspace = glyphsLib.to_designspace(original_glyphs_font, ufo_module=ufo_module)
    ufo = designspace.sources[0].font
    assert "com.schriftgestaltung.Glyphs.shapeOrder" in ufo["A"].lib
    assert "com.schriftgestaltung.Glyphs.shapeOrder" in ufo["B"].lib
    assert "com.schriftgestaltung.Glyphs.shapeOrder" not in ufo["_comp"].lib

    assert ufo["A"].lib["com.schriftgestaltung.Glyphs.shapeOrder"] == "PC"
    assert ufo["B"].lib["com.schriftgestaltung.Glyphs.shapeOrder"] == "CP"

    # Round trip
    round_trip = glyphsLib.to_glyphs([ufo])
    glyph_a = round_trip.glyphs["A"].layers[0]
    glyph_b = round_trip.glyphs["B"].layers[0]
    assert isinstance(glyph_a.shapes[0], GSPath)
    assert isinstance(glyph_b.shapes[0], GSComponent)

    # ...and back again. to_glyphs builds a GSFont with the default format
    # version of 2, but its shape order came from the UFO, not from separate
    # paths and components keys, so it must survive.
    ufo = glyphsLib.to_ufos(round_trip, ufo_module=ufo_module)[0]
    assert ufo["A"].lib["com.schriftgestaltung.Glyphs.shapeOrder"] == "PC"
    assert ufo["B"].lib["com.schriftgestaltung.Glyphs.shapeOrder"] == "CP"


def test_glyphs2_shape_order(ufo_module):
    # Glyphs writes a format 2 layer's keys alphabetically, so its components
    # come before its paths, but Glyphs itself orders the shapes paths first,
    # which is also what format 2 hint origins assume.
    font = glyphsLib.loads("""{
        familyName = ShapeOrder;
        fontMaster = (
        {
        id = m01;
        }
        );
        glyphs = (
        {
        glyphname = A;
        layers = (
        {
        background = {
        components = (
        {
        name = _comp;
        }
        );
        paths = (
        {
        closed = 1;
        nodes = (
        "0 0 LINE",
        "100 0 LINE",
        "100 100 LINE"
        );
        }
        );
        };
        components = (
        {
        name = _comp;
        }
        );
        layerId = m01;
        paths = (
        {
        closed = 1;
        nodes = (
        "0 0 LINE",
        "100 0 LINE",
        "100 100 LINE"
        );
        },
        {
        closed = 1;
        nodes = (
        "200 0 LINE",
        "300 0 LINE",
        "300 100 LINE"
        );
        }
        );
        width = 600;
        }
        );
        },
        {
        glyphname = _comp;
        layers = (
        {
        layerId = m01;
        paths = (
        {
        closed = 1;
        nodes = (
        "0 200 LINE",
        "100 200 LINE",
        "100 300 LINE"
        );
        }
        );
        width = 600;
        }
        );
        }
        );
        unitsPerEm = 1000;
        }""")
    layer = font.glyphs["A"].layers[0]
    assert [type(shape) for shape in layer.shapes] == [GSPath, GSPath, GSComponent]
    assert [type(shape) for shape in layer.background.shapes] == [GSPath, GSComponent]

    ufo = glyphsLib.to_ufos(font, ufo_module=ufo_module)[0]
    assert ufo["A"].lib["com.schriftgestaltung.Glyphs.shapeOrder"] == "PPC"


def test_glyph_locked(datadir):
    font = glyphsLib.load(str(datadir.join("Locked.glyphs")))
    assert font.glyphs["A"].locked is True

    # Round trip
    round_trip = glyphsLib.loads(glyphsLib.dumps(font))
    assert round_trip.glyphs["A"].locked is True
