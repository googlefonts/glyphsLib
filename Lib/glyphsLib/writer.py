# Copyright 2016 Georg Seifert. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http: #www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


import glyphsLib.classes
from glyphsLib.types import floatToString5
import logging
import datetime
import shutil
import openstep_plist
from collections import OrderedDict
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

from fontTools.ufoLib.filenames import userNameToFileName

"""
    Usage

    >> fp = open('Path/to/File.glyphs', 'w')
    >> writer = Writer(fp)
    >> writer.write(font)
    >> fp.close()
"""

logger = logging.getLogger(__name__)


class Writer:
    def __init__(self, fp, format_version=2):
        # figure out whether file object expects bytes or unicodes
        try:
            fp.write(b"")
        except TypeError:
            fp.write("")  # this better not fail...
            # file already accepts unicodes; use it directly
            self.file = fp
        else:
            # file expects bytes; wrap it in a UTF-8 codecs.StreamWriter
            import codecs

            self.file = codecs.getwriter("utf-8")(fp)
        self.format_version = format_version

    def write(self, rootObject):
        self.writeDict(rootObject)
        self.file.write("\n")

    def writeDict(self, dictValue):
        if hasattr(dictValue, "_serialize_to_plist"):
            self.file.write("{\n")
            dictValue._serialize_to_plist(self)
            self.file.write("}")
            return
        self.file.write("{\n")
        keys = dictValue.keys()
        if not isinstance(dictValue, OrderedDict):
            keys = sorted(keys)
        for key in keys:
            try:
                if isinstance(dictValue, (dict, OrderedDict)):
                    value = dictValue[key]
                else:
                    getKey = key
                    value = getattr(dictValue, getKey)
            except AttributeError:
                continue
            if value is None:
                continue
            self.writeKeyValue(key, value)
        self.file.write("}")

    def writeArray(self, arrayValue):
        self.file.write("(\n")
        idx = 0
        length = len(arrayValue)
        if hasattr(arrayValue, "plistArray"):
            arrayValue = arrayValue.plistArray()
        for value in arrayValue:
            self.writeValue(value)
            if idx < length - 1:
                self.file.write(",\n")
            else:
                self.file.write("\n")
            idx += 1
        self.file.write(")")

    def writeUserData(self, userDataValue):
        self.file.write("{\n")
        keys = sorted(userDataValue.keys())
        for key in keys:
            value = userDataValue[key]
            self.writeKey(key)
            self.writeValue(value, key)
            self.file.write(";\n")
        self.file.write("}")

    def writeKeyValue(self, key, value):
        self.writeKey(key)
        self.writeValue(value, key)
        self.file.write(";\n")

    def writeObjectKeyValue(self, d, key, condition=None, keyName=None, default=None):
        value = getattr(d, key)
        if condition == "if_true":
            condition = bool(value)
        if condition is None:
            if default is not None:
                condition = value != default
            else:
                condition = value is not None
        if condition:
            self.writeKey(keyName or key)
            self.writeValue(value, key)
            self.file.write(";\n")

    def writeValue(self, value, forKey=None):
        if hasattr(value, "plistValue"):
            value = value.plistValue(format_version=self.format_version)
            if value is not None:
                self.file.write(value)
        elif forKey in ["color", "strokeColor"] and hasattr(value, "__iter__"):
            # We have to write color tuples on one line or Glyphs 2.4.x
            # misreads it.
            if self.format_version == 2:
                self.file.write(str(tuple(value)))
            else:
                self.file.write("(")
                for ix, v in enumerate(value):
                    self.file.write(str(v))
                    if ix < len(value) - 1:
                        self.file.write(",")
                self.file.write(")")
        elif isinstance(value, (list, glyphsLib.classes.Proxy)):
            if isinstance(value, glyphsLib.classes.UserDataProxy):
                self.writeUserData(value)
            else:
                self.writeArray(value)
        elif isinstance(value, (dict, OrderedDict, glyphsLib.classes.GSBase)):
            self.writeDict(value)
        elif type(value) == float:
            self.file.write(floatToString5(value))
        elif type(value) == int:
            self.file.write(str(value))
        elif type(value) == bytes:
            self.file.write("<" + value.hex() + ">")
        elif type(value) == bool:
            if value:
                self.file.write("1")
            else:
                self.file.write("0")
        elif type(value) == datetime.datetime:
            self.file.write('"%s +0000"' % str(value))
        else:
            value = self.escape_string(str(value), forKey)
            self.file.write(value)

    def writeKey(self, key):
        key = self.escape_string(key, None)
        self.file.write("%s = " % key)

    def escape_string(self, string, forKey):
        if _needs_quotes(string):
            if self.format_version < 3 and forKey != "unicode":
                string = string.replace("\\", "\\\\")
                string = string.replace('"', '\\"')
                string = string.replace("\n", "\\012")
            else:
                string = string.replace("\\", "\\\\")
                string = string.replace('"', '\\"')
            string = '"%s"' % string
        return string


def dump(obj, fp):
    """Write a GSFont object to a .glyphs file.
    'fp' should be a (writable) file object.
    """
    writer = Writer(fp)
    logger.info("Writing .glyphs file")
    if hasattr(obj, "format_version"):
        writer.format_version = obj.format_version
    writer.write(obj)


def _copy_package_extras(path, package):
    def ignore_generated_files(directory, names):
        directory = Path(directory)
        if directory == path:
            return {"fontinfo.plist", "UIState.plist", "order.plist"}
        if directory == path / "glyphs":
            return {name for name in names if name.endswith(".glyph")}
        return set()

    ui_state = {}
    if (path / "glyphs").is_symlink():
        raise ValueError("Cannot update a symlinked glyphs directory")
    shutil.copytree(path, package, symlinks=True, ignore=ignore_generated_files)
    if (path / "UIState.plist").exists():
        with (path / "UIState.plist").open(encoding="utf-8") as fp:
            ui_state = openstep_plist.load(fp, use_numbers=True)
        ui_state.pop("displayStrings", None)
    return ui_state


def _replace_package(package, path):
    # Keep the backup outside the staging directory until installation succeeds.
    backup_dir = Path(mkdtemp(dir=path.parent))
    backup = backup_dir / path.name
    try:
        path.rename(backup)
    except OSError:
        backup_dir.rmdir()
        raise
    try:
        package.rename(path)
    except OSError:
        backup.rename(path)
        backup_dir.rmdir()
        raise
    shutil.rmtree(backup_dir)


def dump_glyphspackage(font, path, *, in_place=False, overwrite=False):
    """Write a Glyphs 3 font as a package directory."""
    if font.format_version != 3:
        raise ValueError("Saving a .glyphspackage requires format version 3")
    path = Path(path)

    exists = path.exists() or path.is_symlink()
    if exists:
        if not (in_place or overwrite):
            raise FileExistsError(f"Package destination already exists: {path}")
        if path.is_symlink() or not (path / "fontinfo.plist").is_file():
            raise ValueError(f"Expected a Glyphs package directory: {path}")

    def write_value(file_path, value):
        with file_path.open("x", encoding="utf-8") as fp:
            Writer(fp, format_version=3).writeValue(value)
            fp.write("\n")

    # Build the complete package before making it visible at the requested path.
    with TemporaryDirectory(dir=path.parent) as directory:
        package = Path(directory) / "package"
        glyph_dir = package / "glyphs"
        ui_state = _copy_package_extras(path, package) if in_place and exists else {}
        glyph_dir.mkdir(parents=True, exist_ok=True)
        with (package / "fontinfo.plist").open("w", encoding="utf-8") as fp:
            fp.write("{\n")
            font._serialize_to_plist(Writer(fp, format_version=3), package=True)
            fp.write("}\n")

        names = []
        filenames = set()
        for glyph in font.glyphs:
            filename = userNameToFileName(glyph.name, filenames, suffix=".glyph")
            write_value(glyph_dir / filename, glyph)
            filenames.add(filename.lower())
            names.append(glyph.name)
        write_value(package / "order.plist", names)
        if font.DisplayStrings:
            ui_state["displayStrings"] = font.DisplayStrings
        if ui_state:
            write_value(package / "UIState.plist", ui_state)

        if not exists:
            if path.exists() or path.is_symlink():
                raise FileExistsError(f"Package destination already exists: {path}")
            package.rename(path)
            return

        _replace_package(package, path)


def dumps(obj):
    """Serialize a GSFont object to a .glyphs file format.
    Return a (unicode) str object.
    """
    fp = StringIO()
    dump(obj, fp)
    return fp.getvalue()


NSPropertyListNameSet = (
    # 0
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    # 16
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    # 32
    False,
    False,
    False,
    False,
    True,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    False,
    True,
    False,
    # 48
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    False,
    False,
    False,
    False,
    False,
    False,
    # 64
    False,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    # 80
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    False,
    False,
    False,
    False,
    True,
    # 96
    False,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    # 112
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    True,
    False,
    False,
    False,
    False,
    False,
)


def _needs_quotes(string):
    if len(string) == 0:
        return True

    # Does it need quotes because of special characters?
    for c in string:
        d = ord(c)
        if d >= 128 or not NSPropertyListNameSet[d]:
            return True

    # Does it need quotes because it could be confused with a number?
    try:
        int(string)
    except ValueError:
        pass
    else:
        return True

    try:
        float(string)
    except ValueError:
        return False
    else:
        return True
