# Copyright 2015 Google Inc. All Rights Reserved.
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
import logging

from fontTools.varLib.models import piecewiseLinearMap

from glyphsLib.util import build_ufo_path
from glyphsLib.classes import (
    CustomParametersProxy,
    GSCustomParameter,
    InstanceType,
    PropertiesProxy,
    WEIGHT_CODES,
)
from .constants import (
    UFO_FILENAME_CUSTOM_PARAM,
    EXPORT_KEY,
    WIDTH_KEY,
    WEIGHT_KEY,
    FULL_FILENAME_KEY,
    MANUAL_INTERPOLATION_KEY,
    INSTANCE_INTERPOLATIONS_KEY,
    CUSTOM_PARAMETERS_KEY,
    CUSTOM_PARAMETERS_BLACKLIST,
    PROPERTIES_KEY,
    PROPERTIES_WHITELIST,
)
from .bracket_layers import remove_unused_bracket_glyphs
from .common import expand_text_tokens
from .font import PROPERTIES_FIELDS
from .names import build_stylemap_names
from .axes import (
    class_to_value,
    get_axis_definitions,
    user_loc_value_to_class,
    is_instance_active,
    WEIGHT_AXIS_DEF,
    WIDTH_AXIS_DEF,
    AxisDefinitionFactory,
)
from .custom_params import to_ufo_custom_params

logger = logging.getLogger(__name__)


_CLASS_ATTRS = {"wght": "openTypeOS2WeightClass", "wdth": "openTypeOS2WidthClass"}


def _user_loc_from_class(instance, axis_tag):
    """Return the user location of the weight or width class set in the
    instance's public.fontInfo lib key, or None."""
    attr = _CLASS_ATTRS.get(axis_tag)
    font_info = instance.lib.get("public.fontInfo", {})
    if attr is None or attr not in font_info:
        return None
    return class_to_value(axis_tag, font_info[attr])


def to_designspace_instances(self):
    """Write instance data from self.font to self.designspace."""
    for instance in self.font.instances:
        if self.minimize_glyphs_diffs or (
            is_instance_active(instance)
            and _is_instance_included_in_family(self, instance)
        ):
            if instance.type == InstanceType.VARIABLE:
                _to_designspace_varfont(self, instance)
            else:
                # In 'minimal' mode (enabled e.g. by fontmake when converting
                # .glyphs => .ufo for compiling OpenType fonts) we treat disabled
                # custom parameters as if they are absent, thus here we skip
                # exporting them to the designspace instance when minimal=True.
                _to_designspace_instance(
                    self, instance, ignore_disabled_cp=self.minimal
                )


def _to_designspace_varfont(self, instance):
    from fontTools.designspaceLib import RangeAxisSubsetDescriptor
    from fontTools.ufoLib import fontInfoAttributesVersion3

    ds = self.designspace

    # unless the `fileName` custom parameter was explicitly set, do like Glyphs.app
    # and concatenate the family, instance (style) names and "VF" to form a filename;
    # the default 'Regular' is omitted by Glyphs.app.
    # https://github.com/googlefonts/glyphsLib/issues/981
    filename = instance.customParameters["fileName"]
    if not filename:
        filename = self.font.familyName
        if instance.name != "Regular":
            filename += "-" + instance.name
        filename += "VF"
        filename = filename.replace(" ", "")

    ufo_varfont = self.designspace.addVariableFontDescriptor(
        name=instance.name,
        filename=filename,
        axisSubsets=[RangeAxisSubsetDescriptor(name=axis.name) for axis in ds.axes],
    )

    # to_ufo_custom_params() wants a UFO, create a dummy one
    ufo = self.ufo_module.Font()
    to_ufo_custom_params(self, ufo, instance, set_default_params=False)

    info = {}
    for attr in fontInfoAttributesVersion3:
        if (value := getattr(ufo.info, attr, None)) is not None:
            info[attr] = value

    if info:
        ufo_varfont.lib["public.fontInfo"] = info

    for key in ufo.lib:
        ufo_varfont.lib[key] = ufo.lib[key]


def _to_designspace_instance(self, instance, ignore_disabled_cp=False):
    ufo_instance = self.designspace.newInstanceDescriptor()

    # FIXME: (jany) most of these customParameters are actually attributes,
    # at least according to https://docu.glyphsapp.com/#fontName

    # Read either from properties or custom parameters or the font
    ufo_instance.familyName = expand_text_tokens(instance.familyName, instance)
    ufo_instance.styleName = expand_text_tokens(instance.name, instance)
    ufo_instance.postScriptFontName = expand_text_tokens(
        instance.properties.get("variablePostscriptFontName")
        or instance.properties.get("postscriptFontName")
        or instance.customParameters["postscriptFontName"],
        instance,
    )
    ufo_instance.filename = _to_filename(self, instance, ufo_instance)

    designspace_axes = {a.tag: a for a in self.designspace.axes}
    location = {}
    for axis_def in get_axis_definitions(self.font):
        # Only write locations along defined axes
        if axis_def.tag in designspace_axes:
            design_loc = axis_def.get_design_loc(instance)
            axis = designspace_axes[axis_def.tag]
            if axis.map:
                design_min = min(dl for _, dl in axis.map)
                design_max = max(dl for _, dl in axis.map)
            else:
                design_min, design_max = axis.minimum, axis.maximum
            if (
                axis_def.tag in self.axes_with_unmapped_instances
                and not self.minimize_glyphs_diffs
                and not design_min <= design_loc <= design_max
            ):
                # Such an axis only spans the masters. When they don't vary
                # along it, building the instance at their location is exact;
                # otherwise it would need extrapolating, which we can't do.
                if design_min == design_max:
                    design_loc = design_min
                else:
                    logger.warning(
                        f"Instance {instance.name}: {axis_def.name} {design_loc} "
                        f"is outside the masters ({design_min} to "
                        f"{design_max}), it can't be interpolated"
                    )
            location[axis_def.name] = design_loc
    ufo_instance.location = location

    # Where the axis mapping doesn't come from all the instances, it may not
    # give back their weight and width classes
    for axis_def in get_axis_definitions(self.font):
        attr = _CLASS_ATTRS.get(axis_def.tag)
        if attr is None or axis_def.tag not in self.axes_with_unmapped_instances:
            continue
        user_loc = axis_def.get_user_loc(instance)
        if user_loc is None:
            continue
        axis = designspace_axes.get(axis_def.tag)
        if axis is None or axis.map_backward(location[axis_def.name]) != user_loc:
            font_info = ufo_instance.lib.setdefault("public.fontInfo", {})
            font_info[attr] = user_loc_value_to_class(axis_def.tag, user_loc)

    # Without a weight or width axis there is no location to give back the
    # instance's class either, so keep it unless it's the default
    font_axis_tags = {axis_def.tag for axis_def in get_axis_definitions(self.font)}
    for axis_def in (WEIGHT_AXIS_DEF, WIDTH_AXIS_DEF):
        if axis_def.tag in font_axis_tags:
            continue
        class_ = user_loc_value_to_class(axis_def.tag, axis_def.get_user_loc(instance))
        if class_ != user_loc_value_to_class(axis_def.tag, axis_def.default_user_loc):
            font_info = ufo_instance.lib.setdefault("public.fontInfo", {})
            font_info[_CLASS_ATTRS[axis_def.tag]] = class_

    # FIXME: (jany) should be the responsibility of ufo2ft?
    # Anyway, only generate the styleMap names if the Glyphs instance already
    # has a linkStyle set up, or if we're not round-tripping (i.e. generating
    # UFOs for fontmake, the traditional use-case of glyphsLib.)
    if instance.linkStyle or not self.minimize_glyphs_diffs:
        styleMapFamilyName, styleMapStyleName = build_stylemap_names(
            family_name=ufo_instance.familyName,
            style_name=ufo_instance.styleName,
            is_bold=instance.isBold,
            is_italic=instance.isItalic,
            linked_style=instance.linkStyle,
        )
        ufo_instance.styleMapFamilyName = styleMapFamilyName
        ufo_instance.styleMapStyleName = styleMapStyleName

    ufo_instance.name = " ".join(
        (ufo_instance.familyName or "", ufo_instance.styleName or "")
    )

    if self.minimize_glyphs_diffs:
        ufo_instance.lib[EXPORT_KEY] = instance.active
        ufo_instance.lib[WEIGHT_KEY] = instance.weight
        ufo_instance.lib[WIDTH_KEY] = instance.width

        ufo_instance.lib[INSTANCE_INTERPOLATIONS_KEY] = instance.instanceInterpolations
        ufo_instance.lib[MANUAL_INTERPOLATION_KEY] = instance.manualInterpolation

    # Dump selected custom parameters and properties into the instance
    # descriptor. Later, when using `apply_instance_data`, we will dig out those
    # custom parameters and apply them to the UFO instance.
    parameters = _to_custom_parameters(instance, ignore_disabled_cp)
    if parameters:
        ufo_instance.lib[CUSTOM_PARAMETERS_KEY] = parameters
    properties = _to_properties(self, instance)
    if properties:
        ufo_instance.lib[PROPERTIES_KEY] = properties

    self.designspace.addInstance(ufo_instance)


def _to_custom_parameters(instance, ignore_disabled=False):
    return [
        (item.name, expand_text_tokens(item.value, instance))
        for item in instance.customParameters
        if item.name not in CUSTOM_PARAMETERS_BLACKLIST
        and not (ignore_disabled and item.disabled)
    ]


def _to_filename(self, instance, ufo_instance):
    filename = (
        instance.customParameters[UFO_FILENAME_CUSTOM_PARAM]
        or instance.customParameters[FULL_FILENAME_KEY]
    )
    if filename:
        if self.instance_dir:
            filename = os.path.basename(filename)
            filename = os.path.join(self.instance_dir, filename)
        return filename
    filename = instance.customParameters["fileName"]
    if filename:
        filename = f"{filename}.ufo"
        if self.instance_dir:
            filename = os.path.join(self.instance_dir, filename)
        return filename
    return build_ufo_path(
        self.instance_dir or "instance_ufos",
        ufo_instance.familyName,
        ufo_instance.styleName,
    )


def _to_properties(self, instance):
    properties = {}
    if not self.minimize_glyphs_diffs:
        # A font-level name string resolves its tokens against the instance
        # being exported. Carry the properties that have tokens over to the
        # instance so they override the value the master was built with.
        for item in self.font.properties:
            if item.key in PROPERTIES_WHITELIST and item.value != (
                expanded := expand_text_tokens(item.value, instance)
            ):
                properties[item.key] = expanded
    for item in instance.properties:
        if item.name in PROPERTIES_WHITELIST:
            properties[item.name] = expand_text_tokens(item.value, instance)
    return list(properties.items())


def _is_instance_included_in_family(self, instance):
    if not self._do_filter_instances_by_family:
        return True
    return instance.familyName == self.family_name


# TODO: function is too complex (35), split it up
def to_glyphs_instances(self):  # noqa: C901
    if self.designspace is None:
        return

    for ufo_instance in self.designspace.instances:
        instance = self.glyphs_module.GSInstance()

        try:
            instance.active = ufo_instance.lib[EXPORT_KEY]
        except KeyError:
            # If not specified, the default is to export all instances
            instance.active = True

        instance.name = ufo_instance.styleName
        design_location = ufo_instance.getFullDesignLocation(self.designspace)

        for axis_def in get_axis_definitions(self.font):
            design_loc = None
            try:
                design_loc = design_location[axis_def.name]
                axis_def.set_design_loc(instance, design_loc)
            except KeyError:
                # The location does not have this axis?
                pass

            if axis_def.tag in ("wght", "wdth"):
                # Retrieve the user location (weightClass/widthClass)
                # Generic way: read the axis mapping backwards.
                user_loc = design_loc
                mapping = None
                for axis in self.designspace.axes:
                    if axis.tag == axis_def.tag:
                        mapping = axis.map
                class_user_loc = _user_loc_from_class(ufo_instance, axis_def.tag)
                if class_user_loc is not None:
                    user_loc = class_user_loc
                elif mapping:
                    reverse_mapping = {dl: ul for ul, dl in mapping}
                    user_loc = piecewiseLinearMap(design_loc, reverse_mapping)
                if user_loc is not None:
                    axis_def.set_user_loc(instance, user_loc)

        try:
            # Restore the original weight name when there is an ambiguity based
            # on the value, e.g. Thin, ExtraLight, UltraLight all map to 250.
            # No problem with width, because 1:1 mapping in WIDTH_CODES.
            weight = ufo_instance.lib[WEIGHT_KEY]
            # Only use the lib value if:
            # 1. we don't have a weight for the instance already
            # 2. the value from lib is not "stale", i.e. it still maps to
            #    the current userLocation of the instance. This is in case the
            #    user changes the instance location of the instance by hand but
            #    does not update the weight value in lib.
            if (
                not instance.weight
                or WEIGHT_CODES[instance.weight] == WEIGHT_CODES[weight]
            ):
                instance.weight = weight
        except KeyError:
            # FIXME: what now
            pass

        try:
            if not instance.width:
                instance.width = ufo_instance.lib[WIDTH_KEY]
        except KeyError:
            # FIXME: what now
            pass

        if ufo_instance.familyName is not None:
            if ufo_instance.familyName != self.font.familyName:
                instance.familyName = ufo_instance.familyName

        smfn = ufo_instance.styleMapFamilyName
        if smfn is not None:
            if smfn.startswith(ufo_instance.familyName):
                smfn = smfn[len(ufo_instance.familyName) :].strip()
            instance.linkStyle = smfn

        if ufo_instance.styleMapStyleName is not None:
            style = ufo_instance.styleMapStyleName
            instance.isBold = "bold" in style
            instance.isItalic = "italic" in style

        if ufo_instance.postScriptFontName is not None:
            instance.fontName = ufo_instance.postScriptFontName

        try:
            instance.manualInterpolation = ufo_instance.lib[MANUAL_INTERPOLATION_KEY]
        except KeyError:
            pass

        try:
            instance.instanceInterpolations = ufo_instance.lib[
                INSTANCE_INTERPOLATIONS_KEY
            ]
        except KeyError:
            # TODO: (jany) compute instanceInterpolations from the location
            # if instance.manualInterpolation: warn about data loss
            pass

        if CUSTOM_PARAMETERS_KEY in ufo_instance.lib:
            for name, value in ufo_instance.lib[CUSTOM_PARAMETERS_KEY]:
                instance.customParameters.append(GSCustomParameter(name, value))

        if ufo_instance.filename and self.minimize_ufo_diffs:
            instance.customParameters[UFO_FILENAME_CUSTOM_PARAM] = ufo_instance.filename

        # FIXME: (jany) cannot `.append()` because no proxy => no parent
        self.font.instances = self.font.instances + [instance]


class InstanceDescriptorAsGSInstance:
    """Wraps a designspace InstanceDescriptor and makes it behave like a
    GSInstance, just enough to use the descriptor as a source of custom
    parameters for `to_ufo_custom_parameters`
    """

    def __init__(self, descriptor):
        self._descriptor = descriptor
        self.name = descriptor.styleName

        self.customParameters = CustomParametersProxy(None)
        if CUSTOM_PARAMETERS_KEY in descriptor.lib:
            # Append rather than assign by name: parameters such as Replace
            # Feature can repeat, and assigning would keep only the last one.
            for name, value in descriptor.lib[CUSTOM_PARAMETERS_KEY]:
                self.customParameters.append(GSCustomParameter(name, value))
        self.properties = PropertiesProxy(None)
        if PROPERTIES_KEY in descriptor.lib:
            for name, value in descriptor.lib[PROPERTIES_KEY]:
                self.properties[name] = value


def _set_class_from_instance(ufo, designspace, instance, axis_tag):
    # FIXME: (jany) copy-pasted from above, factor into method?
    assert axis_tag in ("wght", "wdth")

    factory = AxisDefinitionFactory()
    for axis in designspace.axes:
        if axis.tag == axis_tag:
            axis_def = factory.get(axis.tag, axis.name)
            mapping = axis.map
            break
    else:
        # axis not found, try use the default axis definition
        axis_def = WEIGHT_AXIS_DEF if axis_tag == "wght" else WIDTH_AXIS_DEF
        mapping = []

    class_user_loc = _user_loc_from_class(instance, axis_tag)
    try:
        design_loc = instance.location[axis_def.name]
    except KeyError:
        user_loc = (
            class_user_loc if class_user_loc is not None else axis_def.default_user_loc
        )
    else:
        if class_user_loc is not None:
            user_loc = class_user_loc
        elif mapping:
            # Retrieve the user location (weightClass/widthClass)
            # by going through the axis mapping in reverse.
            reverse_mapping = {dl: ul for ul, dl in mapping}
            user_loc = piecewiseLinearMap(design_loc, reverse_mapping)
        else:
            # no mapping means user space location is same as design space
            user_loc = design_loc
    axis_def.set_ufo_user_loc(ufo, user_loc)


def set_weight_class(ufo, designspace, instance):
    """Set ufo.info.openTypeOS2WeightClass from the designspace instance's
    public.fontInfo, or else from its user location, as calculated from the
    axis mapping.
    """
    _set_class_from_instance(ufo, designspace, instance, "wght")


def set_width_class(ufo, designspace, instance):
    """Set ufo.info.openTypeOS2WidthClass from the designspace instance's
    public.fontInfo, or else from its user location, as calculated from the
    axis mapping.
    """
    _set_class_from_instance(ufo, designspace, instance, "wdth")


def apply_instance_data(designspace, include_filenames=None, Font=None):
    """Open UFO instances referenced by designspace, apply Glyphs instance
    data if present, re-save UFOs and return updated UFO Font objects.

    Args:
        designspace: DesignSpaceDocument object or path (str or PathLike) to
            a designspace file.
        include_filenames: optional set of instance filenames (relative to
            the designspace path) to be included. By default all instaces are
            processed.
        Font: a callable(path: str) -> Font, used to load a UFO, such as
            defcon.Font class (default: ufoLib2.Font.open).
    Returns:
        List of opened and updated instance UFOs.
    """
    from fontTools.designspaceLib import DesignSpaceDocument
    from os.path import normcase, normpath

    if Font is None:
        import ufoLib2

        Font = ufoLib2.Font.open

    if hasattr(designspace, "__fspath__"):
        designspace = designspace.__fspath__()
    if isinstance(designspace, str):
        designspace = DesignSpaceDocument.fromfile(designspace)

    basedir = os.path.dirname(designspace.path)
    instance_ufos = []
    if include_filenames is not None:
        include_filenames = {normcase(normpath(p)) for p in include_filenames}

    for designspace_instance in designspace.instances:
        fname = designspace_instance.filename
        assert fname is not None, "instance %r missing required filename" % getattr(
            designspace_instance, "name", designspace_instance
        )
        if include_filenames is not None:
            fname = normcase(normpath(fname))
            if fname not in include_filenames:
                continue

        logger.debug("Applying instance data to %s", fname)
        # fontmake <= 1.4.0 compares the ufo paths returned from this function
        # to the keys of a dict of designspace locations that have been passed
        # through normpath (but not normcase). We do the same.
        ufo = Font(normpath(os.path.join(basedir, fname)))

        apply_instance_data_to_ufo(ufo, designspace_instance, designspace)

        ufo.save()
        instance_ufos.append(ufo)
    return instance_ufos


def apply_instance_data_to_ufo(ufo, instance, designspace):
    """Apply Glyphs instance data to UFO object.

    Args:
        ufo: a defcon-like font object.
        instance: a fontTools.designspaceLib.InstanceDescriptor.
        designspace: a fontTools.designspaceLib.DesignSpaceDocument.
    Returns:
        None.
    """
    axis_tags = {axis.tag for axis in designspace.axes}
    if "wght" in axis_tags or _user_loc_from_class(instance, "wght") is not None:
        set_weight_class(ufo, designspace, instance)
    if "wdth" in axis_tags or _user_loc_from_class(instance, "wdth") is not None:
        set_width_class(ufo, designspace, instance)

    glyphs_instance = InstanceDescriptorAsGSInstance(instance)
    to_ufo_custom_params(None, ufo, glyphs_instance)

    # The name properties that have no custom parameter handler are only read
    # by fill_ufo_metadata, which builds masters. Apply them here so instances
    # get their own values.
    for info_key, glyphs_key, _ in PROPERTIES_FIELDS:
        value = glyphs_instance.properties.get(glyphs_key)
        if value is not None:
            setattr(ufo.info, info_key, value)

    remove_unused_bracket_glyphs(ufo)
