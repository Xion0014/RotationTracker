"""Writes version.txt for PyInstaller (--version-file): the name, version and publisher that
Windows shows in the exe's Properties. Usage: python tools/make_version_file.py version.txt"""
import re
import sys

src = open("rotation_tracker.py", encoding="utf-8").read()
ver = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', src, re.M).group(1)
nums = tuple((list(map(int, re.findall(r"\d+", ver))) + [0, 0, 0, 0])[:4])
info = {
    "CompanyName": "Xion0014",
    "FileDescription": "Rotation Tracker",
    "FileVersion": ver,
    "InternalName": "RotationTracker",
    "LegalCopyright": "Rotation Tracker contributors",
    "OriginalFilename": "RotationTracker.exe",
    "ProductName": "Rotation Tracker",
    "ProductVersion": ver,
    "Comments": "Open source: https://github.com/Xion0014/RotationTracker",
}
strings = ",\n          ".join(f"StringStruct({k!r}, {v!r})" for k, v in info.items())
open(sys.argv[1], "w", encoding="utf-8").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
          {strings}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")
print("version file for", ver)
