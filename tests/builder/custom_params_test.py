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


import copy
import os
import unittest
from textwrap import dedent

from unittest import mock
from unittest.mock import patch

import glyphsLib
import defcon
import ufoLib2
from glyphsLib.builder.builders import UFOBuilder
from glyphsLib.builder import to_ufos
from glyphsLib.builder.custom_params import (
    _set_default_params,
    GLYPHS_UFO_CUSTOM_PARAMS,
)
from glyphsLib.builder.constants import (
    UFO2FT_FEATURE_WRITERS_KEY,
    UFO2FT_FILTERS_KEY,
    UFO2FT_USE_PROD_NAMES_KEY,
    FONT_CUSTOM_PARAM_PREFIX,
    MASTER_CUSTOM_PARAM_PREFIX,
    UFO_FILENAME_CUSTOM_PARAM,
    GLYPHLIB_PREFIX,
    UFO_FILENAME_KEY,
    FULL_FILENAME_KEY,
)
from glyphsLib.classes import GSFont, GSFontMaster, GSCustomParameter, GSGlyph, GSLayer
from glyphsLib.types import parse_datetime
from ufo2ft.featureWriters import ast, loadFeatureWriters

import pytest

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")


class SetCustomParamsTestBase(object):
    ufo_module = None  # subclasses must override this

    def setUp(self):
        self.ufo = self.ufo_module.Font()
        self.font = GSFont()
        self.master = GSFontMaster()
        self.font.masters.insert(0, self.master)
        self.builder = UFOBuilder(self.font)

    def set_custom_params(self):
        self.builder.to_ufo_custom_params(self.ufo, self.font)
        self.builder.to_ufo_custom_params(self.ufo, self.master)

    def test_normalizes_curved_quotes_in_names(self):
        self.master.customParameters = [
            GSCustomParameter(name="‘bad’", value=1),
            GSCustomParameter(name="“also bad”", value=2),
        ]
        self.set_custom_params()
        self.assertIn(MASTER_CUSTOM_PARAM_PREFIX + "'bad'", self.ufo.lib)
        self.assertIn(MASTER_CUSTOM_PARAM_PREFIX + '"also bad"', self.ufo.lib)

    def test_set_fsSelection_flags_none(self):
        self.ufo.info.openTypeOS2Selection = None
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["Use Typo Metrics"], None)
        self.assertEqual(self.font.customParameters["Has WWS Names"], None)
        self.assertEqual(
            self.font.customParameters["openTypeOS2SelectionUnsupportedBits"], None
        )
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, None)

    def test_set_fsSelection_flags_empty(self):
        self.ufo.info.openTypeOS2Selection = []
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["Use Typo Metrics"], None)
        self.assertEqual(self.font.customParameters["Has WWS Names"], None)
        self.assertEqual(
            self.font.customParameters["openTypeOS2SelectionUnsupportedBits"], []
        )
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, [])

    def test_set_fsSelection_flags_all(self):
        self.ufo.info.openTypeOS2Selection = [1, 2, 3, 4, 7, 8, 9]
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["Use Typo Metrics"], True)
        self.assertEqual(self.font.customParameters["Has WWS Names"], True)
        self.assertEqual(
            self.font.customParameters["openTypeOS2SelectionUnsupportedBits"],
            [1, 2, 3, 4, 9],
        )
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, [1, 2, 3, 4, 7, 8, 9])

    def test_set_fsSelection_flags(self):
        self.assertEqual(self.ufo.info.openTypeOS2Selection, None)

        self.master.customParameters["Has WWS Names"] = False
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, None)

        self.master.customParameters["Use Typo Metrics"] = True
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, [7])

        self.ufo = self.ufo_module.Font()
        self.master.customParameters = [
            GSCustomParameter(name="Use Typo Metrics", value=True),
            GSCustomParameter(name="Has WWS Names", value=True),
        ]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Selection, [7, 8])

    def test_integer_parameters(self):
        """Test casting glyphsapp customParameters whose values are just
        integers into ufo equivalents."""
        integer_params = [
            "underlinePosition",
            "underlineThickness",
            "strikeoutPosition",
            "strikeoutSize",
            "subscriptXSize",
            "subscriptYSize",
            "subscriptXOffset",
            "subscriptYOffset",
            "superscriptXSize",
            "superscriptYSize",
            "superscriptXOffset",
            "superscriptYOffset",
        ]
        params_to_check = [
            (k, v) for (k, v) in GLYPHS_UFO_CUSTOM_PARAMS if k in integer_params
        ]

        for glyphs_key, ufo_key in params_to_check:
            self.master.customParameters[glyphs_key] = 10
            self.set_custom_params()
            self.assertEqual(getattr(self.ufo.info, ufo_key), 10)
            for param in self.master.customParameters:
                if param.name == glyphs_key:
                    param.value = -2
                    break
            self.set_custom_params()
            self.assertEqual(getattr(self.ufo.info, ufo_key), -2)

    @patch("glyphsLib.builder.custom_params.parse_glyphs_filter")
    def test_parse_glyphs_filter(self, mock_parse_glyphs_filter):
        pre_filter = "AddExtremes"
        filter1 = "Transformations;OffsetX:40;OffsetY:60;include:uni0334,uni0335"
        filter2 = "Transformations;OffsetX:10;OffsetY:-10;exclude:uni0334,uni0335"
        self.master.customParameters.extend(
            [
                GSCustomParameter(name="PreFilter", value=pre_filter),
                GSCustomParameter(name="Filter", value=filter1),
                GSCustomParameter(name="Filter", value=filter2),
            ]
        )
        self.set_custom_params()

        self.assertEqual(mock_parse_glyphs_filter.call_count, 3)
        self.assertEqual(
            mock_parse_glyphs_filter.call_args_list[0],
            mock.call(pre_filter, is_pre=True),
        )
        self.assertEqual(
            mock_parse_glyphs_filter.call_args_list[1], mock.call(filter1, is_pre=False)
        )
        self.assertEqual(
            mock_parse_glyphs_filter.call_args_list[2], mock.call(filter2, is_pre=False)
        )

    def test_set_defaults(self):
        _set_default_params(self.ufo)
        self.assertEqual(self.ufo.info.openTypeOS2Type, [3])
        self.assertEqual(self.ufo.info.postscriptUnderlinePosition, -100)
        self.assertEqual(self.ufo.info.postscriptUnderlineThickness, 50)

    def test_set_codePageRanges_empty(self):
        self.font.customParameters["codePageRanges"] = []
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2CodePageRanges, [])
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["codePageRanges"], [])

    def test_set_codePageRanges(self):
        self.font.customParameters["codePageRanges"] = [1252, 1250]
        self.font.customParameters["codePageRangesUnsupportedBits"] = [15]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2CodePageRanges, [0, 1, 15])
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["codePageRanges"], [1252, 1250])
        self.assertEqual(
            self.font.customParameters["codePageRangesUnsupportedBits"], [15]
        )

    def test_set_codePageRanges_with_various_types(self):
        self.font.customParameters["openTypeOS2CodePageRanges"] = [
            1252,
            "1250",
            "bit 29",
        ]
        self.font.customParameters["codePageRangesUnsupportedBits"] = [15]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2CodePageRanges, [0, 1, 15, 29])
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["codePageRanges"], [1252, 1250])
        self.assertEqual(
            self.font.customParameters["codePageRangesUnsupportedBits"], [15, 29]
        )

    def test_set_openTypeOS2CodePageRanges(self):
        self.font.customParameters["openTypeOS2CodePageRanges"] = [1252, 1250]
        self.font.customParameters["codePageRangesUnsupportedBits"] = [15]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2CodePageRanges, [0, 1, 15])
        self.font = glyphsLib.to_glyphs([self.ufo], minimize_ufo_diffs=True)
        self.assertEqual(self.font.customParameters["codePageRanges"], [1252, 1250])
        self.assertEqual(
            self.font.customParameters["codePageRangesUnsupportedBits"], [15]
        )

    def test_gasp_table(self):
        gasp_table = {"65535": "15", "20": "7", "8": "10"}
        self.font.customParameters["GASP Table"] = gasp_table
        self.set_custom_params()

        ufo_range_records = self.ufo.info.openTypeGaspRangeRecords
        self.assertIsNotNone(ufo_range_records)
        self.assertEqual(len(ufo_range_records), 3)
        rec1, rec2, rec3 = ufo_range_records
        self.assertEqual(rec1["rangeMaxPPEM"], 8)
        self.assertEqual(rec1["rangeGaspBehavior"], [1, 3])
        self.assertEqual(rec2["rangeMaxPPEM"], 20)
        self.assertEqual(rec2["rangeGaspBehavior"], [0, 1, 2])
        self.assertEqual(rec3["rangeMaxPPEM"], 65535)
        self.assertEqual(rec3["rangeGaspBehavior"], [0, 1, 2, 3])

    def test_gasp_table_roundtrip(self):
        self.ufo.info.openTypeGaspRangeRecords = [
            {"rangeMaxPPEM": 8, "rangeGaspBehavior": [1, 3]}
        ]
        font = glyphsLib.to_glyphs([self.ufo])
        self.assertEqual(font.customParameters["GASP Table"], {"8": 10})

        # A stale Glyphs 3 alias would override edits to the Glyphs 2 parameter.
        for owner in (font, *font.masters):
            owner.customParameters["GASP Table"] = {"8": 9}
        ufo = to_ufos(font, ufo_module=self.ufo_module)[0]
        record = ufo.info.openTypeGaspRangeRecords[0]
        self.assertEqual(record["rangeGaspBehavior"], [0, 3])
        for owner in (font, *font.masters):
            self.assertIsNone(owner.customParameters["gasp Table"])

    def test_gasp_table_both_spellings(self):
        self.font.customParameters["GASP Table"] = {"8": 10}
        self.font.customParameters["gasp Table"] = {"8": 9}
        self.set_custom_params()
        record = self.ufo.info.openTypeGaspRangeRecords[0]
        self.assertEqual(record["rangeGaspBehavior"], [0, 3])
        self.assertNotIn(FONT_CUSTOM_PARAM_PREFIX + "GASP Table", self.ufo.lib)
        self.assertNotIn(FONT_CUSTOM_PARAM_PREFIX + "gasp Table", self.ufo.lib)

    def test_family_alignment_zones(self):
        # Glyphs 2 files store "{pos, size}" strings, Glyphs 3 files dicts.
        for zones in (
            ["{709, 15}", "{500, 19}", "{0, -14}", "{-216, -14}"],
            [
                {"pos": 709, "size": 15},
                {"pos": 500, "size": 19},
                {"pos": 0, "size": -14},
                {"pos": -216, "size": -14},
            ],
        ):
            self.setUp()
            self.font.customParameters["Family Alignment Zones"] = zones
            self.set_custom_params()
            self.assertEqual(
                self.ufo.info.postscriptFamilyBlues, [-14, 0, 500, 519, 709, 724]
            )
            self.assertEqual(self.ufo.info.postscriptFamilyOtherBlues, [-230, -216])
            self.assertNotIn(
                "com.schriftgestaltung.customParameter.GSFont.Family Alignment Zones",
                self.ufo.lib,
            )

    def test_family_alignment_zones_from_file(self):
        # Glyphs quotes negative numbers, so the parser leaves them as
        # strings, and Glyphs 2 files can hold named zones with "position".
        glyphs3_zones = """
            {
            pos = 709;
            size = 15;
            },
            {
            pos = 0;
            size = "-14";
            },
            {
            pos = "-216";
            size = "-14";
            }
        """
        glyphs2_zones = """
            "{709, 15}",
            "{0, -14}",
            "{-216, -14}",
            {
            name = "Marks bottom";
            position = 893;
            size = "-10";
            }
        """
        for format_version, zones, other_blues in (
            (".formatVersion = 3;", glyphs3_zones, [-230, -216]),
            ("", glyphs2_zones, [-230, -216, 883, 893]),
        ):
            font = glyphsLib.loads(f"""{{
                {format_version}
                customParameters = (
                {{
                name = "Family Alignment Zones";
                value = ({zones});
                }}
                );
                fontMaster = (
                {{
                id = m01;
                }}
                );
                unitsPerEm = 1000;
                }}""")
            ufo = glyphsLib.to_ufos(font, ufo_module=self.ufo_module)[0]
            self.assertEqual(ufo.info.postscriptFamilyBlues, [-14, 0, 709, 724])
            self.assertEqual(ufo.info.postscriptFamilyOtherBlues, other_blues)

    def test_family_blues_take_precedence_over_family_alignment_zones(self):
        self.font.customParameters["postscriptFamilyBlues"] = [-10, 0, 500, 510]
        self.font.customParameters["Family Alignment Zones"] = ["{0, -14}"]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.postscriptFamilyBlues, [-10, 0, 500, 510])

    def test_family_alignment_zones_round_trip(self):
        # Glyphs ignores the postscriptFamily* parameters, so the family blues
        # go back to Glyphs as "Family Alignment Zones".
        zones = ["{709, 15}", "{500, 19}", "{0, -14}", "{-216, -14}"]
        self.font.customParameters["Family Alignment Zones"] = zones
        self.set_custom_params()
        font_rt = glyphsLib.to_glyphs([self.ufo])
        self.assertNotIn("postscriptFamilyBlues", font_rt.customParameters)
        self.assertNotIn("postscriptFamilyOtherBlues", font_rt.customParameters)
        self.assertNotIn("Family Alignment Zones", font_rt.masters[0].customParameters)
        self.assertEqual(
            [
                zone.plistValue()
                for zone in font_rt.customParameters["Family Alignment Zones"]
            ],
            [f'"{zone}"' for zone in zones],
        )
        ufo_rt = glyphsLib.to_ufos(font_rt, ufo_module=self.ufo_module)[0]
        self.assertEqual(
            ufo_rt.info.postscriptFamilyBlues, self.ufo.info.postscriptFamilyBlues
        )
        self.assertEqual(
            ufo_rt.info.postscriptFamilyOtherBlues,
            self.ufo.info.postscriptFamilyOtherBlues,
        )

    def test_set_disables_nice_names(self):
        self.font.disablesNiceNames = False
        self.set_custom_params()
        self.assertEqual(True, self.ufo.lib[FONT_CUSTOM_PARAM_PREFIX + "useNiceNames"])

    def test_set_disable_last_change(self):
        glyph = GSGlyph()
        glyph.name = "a"
        self.font.glyphs.append(glyph)
        layer = GSLayer()
        layer.layerId = self.font.masters[0].id
        layer.associatedMasterId = self.font.masters[0].id
        layer.width = 100
        glyph.layers.append(layer)
        glyph.lastChange = parse_datetime("2017-10-03 07:35:46 +0000")
        self.font.customParameters["Disable Last Change"] = True
        self.ufo = to_ufos(self.font)[0]
        self.assertEqual(
            True, self.ufo.lib[FONT_CUSTOM_PARAM_PREFIX + "disablesLastChange"]
        )
        self.assertNotIn(GLYPHLIB_PREFIX + "lastChange", self.ufo["a"].lib)

    # https://github.com/googlefonts/glyphsLib/issues/268
    def test_xHeight(self):
        self.ufo.info.xHeight = 300
        self.master.customParameters["xHeight"] = "500"
        self.set_custom_params()
        # Additional xHeight values are Glyphs-specific and stored in lib
        self.assertEqual(self.ufo.lib[MASTER_CUSTOM_PARAM_PREFIX + "xHeight"], "500")
        # The xHeight from the property is not modified
        self.assertEqual(self.ufo.info.xHeight, 300)
        # TODO: (jany) check that the instance custom param wins over the
        #       interpolated value

    def test_replace_feature(self):
        self.ufo.features.text = dedent("""
            feature liga {
            # only the first match is replaced
            sub f i by fi;
            } liga;

            feature calt {
            sub e' t' c by ampersand;
            } calt;

            feature liga {
            sub f l by fl;
            } liga;
        """)

        repl = "liga; sub f f by ff;"

        self.master.customParameters["Replace Feature"] = repl
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""
            feature liga {
            sub f f by ff;
            } liga;

            feature calt {
            sub e' t' c by ampersand;
            } calt;

            feature liga {
            sub f l by fl;
            } liga;
        """),
        )

        # only replace feature body if tag already present
        original = self.ufo.features.text
        repl = "numr; sub one by one.numr;\nsub two by two.numr;\n"

        self.master.customParameters["Replace Feature"] = repl
        self.set_custom_params()

        self.assertEqual(self.ufo.features.text, original)

    def test_remove_features(self):
        self.ufo.features.text = dedent("""\
            feature aalt {
            feature ss01;
            feature ss02;
            } aalt;

            feature ss01 {
            sub A by A.ss01;
            } ss01;

            feature ss02 {
            sub B by B.ss02;
            } ss02;
        """)

        self.master.customParameters["Remove Features"] = ["ss01"]
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
            feature aalt {
            feature ss02;
            } aalt;

            feature ss02 {
            sub B by B.ss02;
            } ss02;
        """),
        )

    def test_remove_features_of_feature_writers(self):
        for name, unicode in (("a", 0x61), ("b", 0x62)):
            self.ufo.newGlyph(name).unicodes = [unicode]
        self.ufo.kerning[("a", "b")] = -10
        self.master.customParameters["Remove Features"] = ["kern", "curs"]
        self.set_custom_params()

        # The kern writer keeps dist, the curs writer has nothing left.
        self.assertEqual(
            self.ufo.lib[UFO2FT_FEATURE_WRITERS_KEY],
            [
                {"class": "KernFeatureWriter", "options": {"features": ["dist"]}},
                {"class": "MarkFeatureWriter"},
                {"class": "GdefFeatureWriter"},
            ],
        )
        fea = ast.FeatureFile()
        for writer in loadFeatureWriters(self.ufo, ignoreErrors=False):
            writer.write(self.ufo, fea)
        self.assertNotIn("feature kern", str(fea))

    def test_replace_feature_removes_feature_variations(self):
        # VariableFeatureConverter leaves variation/conditionset blocks next to
        # the feature. Replace Feature must clear those so static builds do not
        # try to compile FeatureVariations without an fvar table.
        self.ufo.features.text = dedent("""\
            feature calt {
            # skip in statics
            } calt;

            conditionset conditionset_1 {
                wdth 62.5 75.0;
                wght 100.0 436.0;
            } conditionset_1;

            variation calt conditionset_1 {
            sub G by G.crossbar;
            } calt;
            """)

        self.master.customParameters["Replace Feature"] = (
            "calt; # static-only calt rules;\n"
        )
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                feature calt {
                # static-only calt rules;
                } calt;

                """),
        )

    def test_replace_feature_keeps_shared_conditionsets(self):
        self.ufo.features.text = dedent("""\
            feature calt {

            } calt;

            feature rlig {

            } rlig;

            conditionset conditionset_1 {
                wght 100.0 500.0;
            } conditionset_1;

            variation calt conditionset_1 {
            sub G by G.crossbar;
            } calt;

            variation rlig conditionset_1 {
            sub a by b;
            } rlig;
            """)

        self.master.customParameters["Replace Feature"] = "calt; # replaced;\n"
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                feature calt {
                # replaced;
                } calt;

                feature rlig {

                } rlig;

                conditionset conditionset_1 {
                    wght 100.0 500.0;
                } conditionset_1;

                variation rlig conditionset_1 {
                sub a by b;
                } rlig;
                """),
        )

    def test_replace_feature_use_extension(self):
        # VariableFeatureConverter keeps useExtension on the feature block.
        self.ufo.features.text = dedent("""\
            feature kern useExtension {
            pos a b -10;
            } kern;

            conditionset conditionset_1 {
                wght 600.0 1000.0;
            } conditionset_1;

            variation kern conditionset_1 {
            pos a b 10;
            } kern;
            """)

        self.master.customParameters["Replace Feature"] = "kern; pos a b 5;\n"
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                feature kern useExtension {
                pos a b 5;
                } kern;

                """),
        )

    def test_replace_feature_variation_with_lookup_named_after_feature(self):
        # The lookup closes with the same `} calt;` line as the variation block.
        self.ufo.features.text = dedent("""\
            feature calt {
            sub a by b;
            } calt;

            conditionset conditionset_1 {
                wght 100.0 436.0;
            } conditionset_1;

            variation calt conditionset_1 {
            lookup calt {
            sub G by G.crossbar;
            } calt;
            sub e by e.alt;
            } calt;
            """)

        self.master.customParameters["Replace Feature"] = "calt; sub c by c;\n"
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                feature calt {
                sub c by c;
                } calt;

                """),
        )

    def test_remove_features_removes_feature_variations(self):
        self.ufo.features.text = dedent("""\
            feature calt {
            sub a by b;
            } calt;

            feature rlig useExtension {
            sub c by d;
            } rlig;

            conditionset conditionset_1 {
                wght 100.0 436.0;
            } conditionset_1;

            variation calt conditionset_1 {
            sub G by G.crossbar;
            } calt;

            variation rlig conditionset_1 {
            sub e by e.alt;
            } rlig;
            """)

        self.master.customParameters["Remove Features"] = ["calt"]
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                feature rlig useExtension {
                sub c by d;
                } rlig;

                conditionset conditionset_1 {
                    wght 100.0 436.0;
                } conditionset_1;

                variation rlig conditionset_1 {
                sub e by e.alt;
                } rlig;
                """),
        )

    def test_replace_prefix(self):
        self.ufo.features.text = dedent("""\
            # Prefix: AAA
            include(../aaa.fea);

            # Prefix: FOO
            # foo

            # Prefix: ZZZ
            include(../zzz.fea);

            # Prefix: BAR
            # bar

            feature liga {
            sub f i by f_i;
            } liga;

            table GDEF {
            GlyphClassDef
                [f i], # Base
                [f_i], # Liga
                , # Mark
                ;
            } GDEF;
            """)

        self.master.customParameters.append(
            GSCustomParameter("Replace Prefix", "FOO; include(../foo.fea);")
        )
        self.master.customParameters.append(
            GSCustomParameter("Replace Prefix", "BAR; include(../bar.fea);")
        )
        self.set_custom_params()

        self.assertEqual(
            self.ufo.features.text,
            dedent("""\
                # Prefix: AAA
                include(../aaa.fea);

                # Prefix: FOO
                include(../foo.fea);

                # Prefix: ZZZ
                include(../zzz.fea);

                # Prefix: BAR
                include(../bar.fea);

                table GDEF {
                GlyphClassDef
                    [f i], # Base
                    [f_i], # Liga
                    , # Mark
                    ;
                } GDEF;

                feature liga {
                sub f i by f_i;
                } liga;
                """),
        )

    def test_useProductionNames(self):
        for value in (True, False):
            self.master.customParameters["Don't use Production Names"] = value
            self.set_custom_params()

            self.assertIn(UFO2FT_USE_PROD_NAMES_KEY, self.ufo.lib)
            self.assertEqual(self.ufo.lib[UFO2FT_USE_PROD_NAMES_KEY], not value)

    def test_default_fstype(self):
        # No specified fsType => set default value
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Type, [3])

    def test_set_fstype(self):
        # Set another fsType => store that
        self.master.customParameters["fsType"] = [2]
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Type, [2])

    def test_empty_fstype(self):
        # Set empty fsType => store empty
        self.master.customParameters["fsType"] = []
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeOS2Type, [])

    def test_version_string(self):
        # TODO: (jany) test the automatic replacement that is described in the
        #   Glyphs Handbook
        self.font.customParameters["versionString"] = "Version 2.040"
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeNameVersion, "Version 2.040")

    def test_ufo2ft_filter_roundtrip(self):
        ufo_filters = [
            {"name": "propagateAnchors", "pre": True, "include": ["a", "b", "c"]}
        ]
        glyphs_filter = "propagateAnchors;include:a,b,c"

        # Test the one-way conversion of (Pre)Filters into ufo2ft filters. See the
        # docstring for FilterParamHandler.
        self.master.customParameters["PreFilter"] = glyphs_filter
        self.set_custom_params()
        self.assertEqual(self.ufo.lib[UFO2FT_FILTERS_KEY], ufo_filters)

        # Test the round-tripping of ufo2ft filters from UFO -> Glyphs master -> UFO.
        # See the docstring for FilterParamHandler.
        font_rt = glyphsLib.to_glyphs([self.ufo])
        self.assertNotIn("PreFilter", font_rt.masters[0].customParameters)
        self.assertEqual(font_rt.masters[0].userData[UFO2FT_FILTERS_KEY], ufo_filters)
        ufo_rt = glyphsLib.to_ufos(
            font_rt, ufo_module=self.ufo_module, propagate_anchors=False
        )[0]
        self.assertEqual(ufo_rt.lib[UFO2FT_FILTERS_KEY], ufo_filters)

    def test_color_palettes(self):
        glyphs_palettes = [
            ["68,0,59,255", "220,187,72,255", "42,255", "87,255", "0,138,255,255"]
        ]
        ufo_palettes = [
            [
                (0.26666666666666666, 0.0, 0.23137254901960785, 1.0),
                (0.8627450980392157, 0.7333333333333333, 0.2823529411764706, 1.0),
                (0.16470588235294117, 0.16470588235294117, 0.16470588235294117, 1.0),
                (0.3411764705882353, 0.3411764705882353, 0.3411764705882353, 1.0),
                (0.0, 0.5411764705882353, 1.0, 1.0),
            ]
        ]
        self.font.customParameters["Color Palettes"] = glyphs_palettes
        self.set_custom_params()
        self.assertEqual(
            self.ufo.lib["com.github.googlei18n.ufo2ft.colorPalettes"], ufo_palettes
        )

        # Test the round-tripping
        font = glyphsLib.to_glyphs([self.ufo])
        self.assertEqual(font.customParameters["Color Palettes"], glyphs_palettes)

    def test_meta_table(self):
        glyphs_meta = [
            {"data": "de-Latn", "tag": "dlng"},
            {"data": "en-Latn", "tag": "dlng"},
            {"data": "sr-Cyrl", "tag": "slng"},
            {"data": "\x00\x00...", "tag": "appl"},
        ]
        self.font.customParameters["meta Table"] = glyphs_meta
        ufo_meta = {
            "dlng": ["de-Latn", "en-Latn"],
            "slng": ["sr-Cyrl"],
            "appl": "\x00\x00...",
        }
        self.set_custom_params()
        self.assertEqual(self.ufo.lib["public.openTypeMeta"], ufo_meta)

        font = glyphsLib.to_glyphs([self.ufo])
        self.assertEqual(
            font.customParameters["meta Table"],
            [
                {"data": "de-Latn, en-Latn", "tag": "dlng"},
                {"data": "sr-Cyrl", "tag": "slng"},
                {"data": "\x00\x00...", "tag": "appl"},
            ],
        )

    def test_meta_table_comma_separated_lists(self):
        # A dlng/slng data string can hold a whole list of script/language tags,
        # but public.openTypeMeta wants one tag per array item.
        glyphs_meta = [
            {"data": "Latn, Am, Tig, Tir, sgw", "tag": "dlng"},
            {"data": "Latn,Ethi , ", "tag": "slng"},
        ]
        self.font.customParameters["meta Table"] = glyphs_meta
        ufo_meta = {
            "dlng": ["Latn", "Am", "Tig", "Tir", "sgw"],
            "slng": ["Latn", "Ethi"],
        }
        self.set_custom_params()
        self.assertEqual(self.ufo.lib["public.openTypeMeta"], ufo_meta)

        font = glyphsLib.to_glyphs([self.ufo])
        self.assertEqual(
            font.customParameters["meta Table"],
            [
                {"data": "Latn, Am, Tig, Tir, sgw", "tag": "dlng"},
                {"data": "Latn, Ethi", "tag": "slng"},
            ],
        )

    def test_name_unique_id_as_property(self):
        uniqueID = "Foo Bar: Version 1.234"
        self.font.properties["uniqueID"] = uniqueID
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeNameUniqueID, uniqueID)
        # we currently do not round-trip properties
        # font = glyphsLib.to_glyphs([self.ufo])
        # self.assertEqual(font.properties["uniqueID"], uniqueID)

    def test_name_unique_id_as_custom_parameter(self):
        uniqueID = "Foo Bar: Version 1.234"
        self.font.customParameters["uniqueID"] = uniqueID
        self.set_custom_params()
        self.assertEqual(self.ufo.info.openTypeNameUniqueID, uniqueID)
        font = glyphsLib.to_glyphs([self.ufo])
        self.assertEqual(font.customParameters["uniqueID"], uniqueID)

    def test_name_table_entry(self):
        self.font.customParameters.append(
            GSCustomParameter("Name Table Entry", "1024; FOO; BAZ")
        )
        self.font.customParameters.append(
            GSCustomParameter("Name Table Entry", "2048 1; FOO")
        )
        self.font.customParameters.append(
            GSCustomParameter("Name Table Entry", "4096 1 2; FOO")
        )
        self.font.customParameters.append(
            GSCustomParameter("Name Table Entry", "8192 1 2 3; FOO")
        )
        self.font.customParameters.append(
            GSCustomParameter("Name Table Entry", "0x4000 074; BAZ")
        )

        self.set_custom_params()

        ufo_records = [
            {
                "nameID": 1024,
                "platformID": 3,
                "encodingID": 1,
                "languageID": 0x409,
                "string": "FOO; BAZ",
            },
            {
                "nameID": 2048,
                "platformID": 1,
                "encodingID": 0,
                "languageID": 0,
                "string": "FOO",
            },
            {
                "nameID": 4096,
                "platformID": 1,
                "encodingID": 2,
                "languageID": 0,
                "string": "FOO",
            },
            {
                "nameID": 8192,
                "platformID": 1,
                "encodingID": 2,
                "languageID": 3,
                "string": "FOO",
            },
            {
                "nameID": 16384,
                "platformID": 60,
                "encodingID": 1,
                "languageID": 0x409,
                "string": "BAZ",
            },
        ]

        self.assertEqual(
            [dict(r) for r in self.ufo.info.openTypeNameRecords], ufo_records
        )

        font = glyphsLib.to_glyphs([self.ufo])

        self.assertEqual(font.customParameters[0].value, "1024 3 1 1033; FOO; BAZ")
        self.assertEqual(font.customParameters[1].value, "2048 1 0 0; FOO")
        self.assertEqual(font.customParameters[2].value, "4096 1 2 0; FOO")
        self.assertEqual(font.customParameters[3].value, "8192 1 2 3; FOO")
        self.assertEqual(font.customParameters[4].value, "16384 60 1 1033; BAZ")


class SetCustomParamsTestUfoLib2(SetCustomParamsTestBase, unittest.TestCase):
    ufo_module = ufoLib2


class SetCustomParamsTestDefcon(SetCustomParamsTestBase, unittest.TestCase):
    ufo_module = defcon


def test_ufo_filename(ufo_module):
    """Test that new-style UFO_FILENAME_CUSTOM_PARAM is written instead of
    (UFO_FILENAME_KEY|FULL_FILENAME_KEY)."""
    font = glyphsLib.GSFont(os.path.join(DATA, "UFOFilenameTest.glyphs"))
    ds = glyphsLib.to_designspace(
        font, minimize_glyphs_diffs=True, ufo_module=ufo_module
    )
    assert ds.sources[0].filename == "MyFontMaster.ufo"
    assert ds.instances[0].filename == "../build/instance_ufos/MyFont.ufo"
    assert "com.schriftgestaltung.customParameters" not in ds.instances[0].lib

    font_rt = glyphsLib.to_glyphs(ds, minimize_ufo_diffs=True)
    assert (
        font_rt.masters[0].customParameters[UFO_FILENAME_CUSTOM_PARAM]
        == "MyFontMaster.ufo"
    )
    assert UFO_FILENAME_KEY not in font_rt.masters[0].userData
    assert (
        font_rt.instances[0].customParameters[UFO_FILENAME_CUSTOM_PARAM]
        == "../build/instance_ufos/MyFont.ufo"
    )
    assert FULL_FILENAME_KEY not in font_rt.instances[0].customParameters

    ds_rt = glyphsLib.to_designspace(
        font_rt, minimize_glyphs_diffs=True, ufo_module=ufo_module
    )
    assert ds_rt.sources[0].filename == "MyFontMaster.ufo"
    assert ds_rt.instances[0].filename == "../build/instance_ufos/MyFont.ufo"


def test_ufo_filename_with_legacy(ufo_module):
    """Test that new-style UFO_FILENAME_CUSTOM_PARAM overrides legacy
    (UFO_FILENAME_KEY|FULL_FILENAME_KEY)."""
    font = glyphsLib.GSFont(os.path.join(DATA, "UFOFilenameTest.glyphs"))
    font.masters[0].customParameters[UFO_FILENAME_CUSTOM_PARAM] = "aaa.ufo"
    font.instances[0].customParameters[UFO_FILENAME_CUSTOM_PARAM] = "bbb.ufo"

    ds = glyphsLib.to_designspace(
        font, minimize_glyphs_diffs=True, ufo_module=ufo_module
    )
    assert ds.sources[0].filename == "aaa.ufo"
    assert ds.instances[0].filename == "bbb.ufo"


def test_ufo_filename_with_instance_empty(ufo_module):
    font = glyphsLib.GSFont(os.path.join(DATA, "UFOFilenameTest.glyphs"))
    font.masters[0].customParameters[UFO_FILENAME_CUSTOM_PARAM] = "aaa.ufo"
    del font.instances[0].customParameters[UFO_FILENAME_CUSTOM_PARAM]
    del font.instances[0].customParameters[FULL_FILENAME_KEY]

    ds = glyphsLib.to_designspace(
        font, minimize_glyphs_diffs=True, ufo_module=ufo_module
    )
    assert ds.sources[0].filename == "aaa.ufo"
    # Instance filename should be whatever the default is.
    assert ds.instances[0].filename == "instance_ufos/NewFont-Regular.ufo"


def test_ufo_opentype_name_preferred_family_subfamily_name():
    from glyphsLib.interpolation import apply_instance_data_to_ufo

    filenames = [
        "UFOInstanceParametersTestV2.glyphs",
        # NOTE: In the format of version 3, the preferred family and subfamily
        # names are not actually saved in custom paramters but properties.
        "UFOInstanceParametersTestV3.glyphs",
    ]

    for filename in filenames:
        file = glyphsLib.GSFont(os.path.join(DATA, filename))
        space = glyphsLib.to_designspace(file, minimal=True)

        assert len(space.sources) == 2, filename
        assert len(space.instances) == 3, filename
        for instance, name in zip(space.instances, ["Thin", "Regular", "Black"]):
            source = copy.deepcopy(space.sources[0])
            apply_instance_data_to_ufo(source.font, instance, space)

            actual = source.font.info.openTypeNamePreferredFamilyName
            assert actual == "Typographic New Font", filename

            actual = source.font.info.openTypeNamePreferredSubfamilyName
            assert actual == f"Typographic {name}", filename


def test_ufo_opentype_name_records():
    from glyphsLib.interpolation import apply_instance_data_to_ufo

    filenames = [
        "UFOInstanceParametersTestV2.glyphs",
        "UFOInstanceParametersTestV3.glyphs",
    ]

    for filename in filenames:
        file = glyphsLib.GSFont(os.path.join(DATA, filename))
        space = glyphsLib.to_designspace(file, minimal=True)

        assert len(space.sources) == 2, filename
        for source in space.sources:
            actual = list(map(dict, source.font.info.openTypeNameRecords))
            expected = [
                {
                    "nameID": 42,
                    "platformID": 0,
                    "encodingID": 4,
                    "languageID": 0,
                    "string": "File",
                },
            ]
            assert actual == expected, filename

        assert len(space.instances) == 3, filename
        for instance, name in zip(space.instances, ["Thin", "Regular", "Black"]):
            source = copy.deepcopy(space.sources[0])
            apply_instance_data_to_ufo(source.font, instance, space)

            actual = list(map(dict, source.font.info.openTypeNameRecords))
            expected = [
                {
                    "nameID": 42,
                    "platformID": 0,
                    "encodingID": 4,
                    "languageID": 0,
                    "string": "File",
                },
                {
                    "nameID": 43,
                    "platformID": 0,
                    "encodingID": 4,
                    "languageID": 0,
                    "string": f"{name} Instance",
                },
            ]
            assert actual == expected, filename


def test_ufo_opentype_os2_selection():
    from glyphsLib.interpolation import apply_instance_data_to_ufo

    filenames = [
        "UFOInstanceParametersTestV2.glyphs",
        "UFOInstanceParametersTestV3.glyphs",
    ]

    for filename in filenames:
        file = glyphsLib.GSFont(os.path.join(DATA, filename))
        space = glyphsLib.to_designspace(file, minimal=True)

        assert len(space.sources) == 2, filename
        assert len(space.instances) == 3, filename
        for instance in space.instances:
            source = copy.deepcopy(space.sources[0])
            apply_instance_data_to_ufo(source.font, instance, space)

            actual = source.font.info.openTypeOS2Selection
            assert actual == [7, 8], filename


def test_apply_instance_data_repeated_params(ufo_module):
    """Apply every instance parameter that repeats, not only the last one."""
    from glyphsLib.interpolation import apply_instance_data_to_ufo

    # The instance has two Replace Feature parameters, for ccmp and liga.
    font = GSFont(os.path.join(DATA, "CustomPrametersTest.glyphs"))
    space = glyphsLib.to_designspace(font, minimal=True, ufo_module=ufo_module)
    ufo = space.sources[0].font
    apply_instance_data_to_ufo(ufo, space.instances[0], space)

    assert ufo.features.text == dedent("""\
        # Prefix: Languagesystems
        # automatic
        languagesystem DFLT dflt;


        feature ccmp {
        sub space by space;
        } ccmp;

        feature liga {
        sub space space by space;
        } liga;
        """)


def test_mutiple_params(ufo_module):
    """Test multiple custom parameters with the same name on GSFont."""

    font = GSFont(os.path.join(DATA, "CustomPrametersTest.glyphs"))
    assert len(font.customParameters) == 3

    assert all("Virtual Master" == c.name for c in font.customParameters)

    assert font.customParameters[0].value == [{"Axis": "Spacing", "Location": 0}]
    assert font.customParameters[1].value == [{"Axis": "Spacing", "Location": -100}]
    assert font.customParameters[2].value == [{"Axis": "Spacing", "Location": 100}]

    instance = font.instances[0]
    assert len(instance.customParameters) == 2

    assert all("Replace Feature" == c.name for c in instance.customParameters)

    assert instance.customParameters[0].value == "ccmp;sub space by space;"
    assert instance.customParameters[1].value == "liga;sub space space by space;"


@pytest.mark.parametrize("disabled", [False, True])
def test_disabled_glyphOrder_custom_params(ufo_module, disabled):
    # With minimal=True, 'disabled' custom parameters should be ignored
    # https://github.com/googlefonts/glyphsLib/issues/905
    # https://github.com/googlefonts/fontc/issues/985
    font = GSFont()
    font.masters.append(GSFontMaster())

    implicit_glyph_order = [".notdef", "A", "B", "C"]
    for glyph_name in implicit_glyph_order:
        font.glyphs.append(GSGlyph(glyph_name))

    custom_glyph_order = [".notdef", "C", "B", "A"]
    font.customParameters.append(
        GSCustomParameter("glyphOrder", custom_glyph_order, disabled=disabled)
    )

    ufo = to_ufos(font, ufo_module=ufo_module, minimal=True)[0]

    if disabled:
        assert ufo.lib["public.glyphOrder"] == implicit_glyph_order
    else:
        assert ufo.lib["public.glyphOrder"] == custom_glyph_order
