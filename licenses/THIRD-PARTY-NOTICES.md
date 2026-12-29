# Third-party components and source access / 第三方组件及源码获取

JieCrop's own work is licensed under the unmodified MITNC-1.0 template (see
LICENSE at application root). No new restrictions apply to separately licensed
third-party runtime components. This package uses the LGPL option for Qt and
PySide6; it is not claiming a commercial Qt license.

## LGPL libraries
- Qt 6.7.2: LGPL-3.0 / GPL-3.0 texts included; corresponding Qt source:
  https://download.qt.io/archive/qt/6.7/6.7.2/single/qt-everywhere-src-6.7.2.tar.xz
- PySide6-Essentials 6.7.2 and shiboken6 6.7.2: LGPL-3.0 / GPL-3.0;
  corresponding source:
  https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.7.2-src/pyside-setup-everywhere-src-6.7.2.tar.xz
- Qt third-party notices: https://doc.qt.io/qt-6.7/licenses-used-in-qt.html
- Original wheels: https://pypi.org/project/PySide6-Essentials/6.7.2/
  and https://pypi.org/project/shiboken6/6.7.2/

Qt/PySide DLLs and extension modules are dynamically loaded from the installed
_internal directory. You may replace them with ABI-compatible modified versions,
relink and reverse engineer as needed to debug such modifications under the LGPL.
There is no integrity check restricting replacement of these libraries. Python
and application bytecode are bundled using PyInstaller's application exception.
The buildable source is distributed separately; keep it alongside binary releases
and maintain equivalent access to all corresponding third-party source archives.
Source URLs were checked during preparation. For any public release, the publisher
must preserve source availability and the required Qt third-party notices.

## Other components
- windows-capture 2.0.1: MIT, see windows-capture.txt; source:
  https://github.com/NiiightmareXD/windows-capture
  Packaging adjusts only the Python wrapper to import OpenCV lazily for unused
  image-export methods. Capture and native binary are not modified. OpenCV is
  excluded from this installer; the source build script documents the adjustment.
- Virtual Display Driver 26.12.3: MIT, see VirtualDisplayDriver.txt.
  https://github.com/VirtualDrivers/Virtual-Display-Driver
  The signed driver archive is included unchanged and only installed with user
  approval; it is independent of JieCrop.
- NumPy 1.26.4: BSD-3-Clause and component notices, see NumPy-LICENSE.txt.
- pywin32 311: PSF-style license, see pywin32-LICENSE.txt.
- CPython 3.11.9: PSF and bundled notices, see Python-LICENSE.txt.
- PyInstaller 6.17.0: GPL with application exception; the generated bundle
  can carry its own license subject to dependency obligations.
  https://pyinstaller.org/en/stable/license.html
- Microsoft runtime redistributable DLLs supplied by CPython/PySide wheels:
  remain subject to Microsoft redistributable terms.

PowerToys is NOT included in this mirror-only installer.
