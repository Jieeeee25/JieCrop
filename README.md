# JieCrop 镜像裁剪器 1.4.1 · 开发工程

这个工程与安装包分开。先阅读 使用指南.md 和 LICENSE。
核心功能：使用 Windows Graphics Capture 取得独立窗口画面，将屏幕选区显示为置顶小窗口；虚拟副屏用于原窗后台渲染；窗口关闭或正常退出时恢复原窗。WGC 丢失会话或首帧超时时尝试重连，静态画面不再导致禁用鼠标或重复重连。微软 PowerToys 原版引擎不参与此镜像实现。


## 下载与快速开始
普通用户请在 [Releases](https://github.com/Jieeeee25/JieCrop/releases) 下载 Windows x64 安装包，无需另装 Python 或 PowerToys。安装后点击原窗口并按 Ctrl+Alt+J 框选，可将原窗移入虚拟副屏，以便后台继续渲染。虚拟显示器驱动未安装时会单独询问用户是否授权。已有驱动不重装。
1.3.1 修复静止画面错误禁用点击的问题；捕获断开或首帧超时才触发重连。右键镜像可手动重新连接。v1.3.1 的回归记录：本机安装、卸载、运行库、既有驱动和双屏匹配及自建窗口回归均通过；全新电脑首次安装驱动尚待验证。安装包未签名。
## v1.4.0 新功能
- 框选后原窗口连续离开前台 5 秒时，自动移至已启用的虚拟副屏；返回原窗口后重新计时，不强制置顶。无虚拟屏时不移动。
- 右下角双向按钮：原窗口在虚拟屏时返回，回到桌面时立即移至虚拟屏；小预览自动采用右下外侧位置，边缘空间不足时使用不遮挡画面的底部条。
- 动态胶囊按钮：3 秒收缩、悬停 0.5 秒展开、380ms Ease-out 动画；圆形与胶囊形态均可点击。
- settings.json 新增 auto_park_delay_seconds（默认 5 秒），已安装用户的旧设置不被覆盖。

## 可修改的地方
- JieMirror.py — 镜像、选区、鼠标转发、托盘、重连逻辑。
- display_profile.py — 精确识别虚拟显示器，匹配主屏分辨率和 DPI。Windows 未公开 DPI setter，使用受保护检查的尽力匹配，失败提示手动设置。
- settings.json — 热键、窗口大小、采样和重连间隔，无需改代码。
- DriverSetup.cs — 检测及安装固定哈希的签名 VDD 驱动，安装必须获得 Windows 管理员授权。
- JieCrop.iss — 安装向导、驱动检测和安装步骤、文件布局。
- tests — 自建测试窗口的回归与重连测试。

## 本地开发与重新构建
Windows 10 2004+ / 11 x64，Python 3.11 x64，使用适合自己的 Inno Setup 6 编译器。
在本目录下执行：
1. py -3.11 -m venv .venv
2. .\.venv\Scripts\python.exe -m pip install -r requirements.txt
3. .\.venv\Scripts\python.exe JieMirror.py
4. 若要重新制作安装包：.\Build.ps1 -InnoCompiler "C:\path\to\ISCC.exe"
5. 编译输出在 build-tools/release。运行库采用 PyInstaller onedir，Qt 动态 DLL 可替换。
6. 确保分享时仍带 LICENSE、LICENSE-SCOPE.md、licenses，以及对应第三方源代码获取方式。

构建脚本将 windows-capture 的 Python 包装层 cv2 从顶层导入改为仅在图像导出功能内导入；在本程序不使用导出功能的情况下排除 OpenCV/FFmpeg。保留 MIT 许可和上游源代码链接。其余镜像逻辑及原生捕获库不变。

源代码不包括本机开发目录、个人数据、缓存、Python 虚拟环境或历史试验。签名 VDD ZIP 原封不动，哈希由安装助手和构建脚本检查。Qt/PySide 本体依原 LGPL 授权。公开分发前应确保第三方许可证、对应源码访问和签名驱动完整。当前安装包未数字签名，Windows 可能显示未知发布者提示，请仅从可信发布源下载。

## v1.4.1：移屏方式与快捷键设置
右键托盘 → 设置：移屏方式、等待时间、快捷键。自动模式可调整等待时间（0.5–300 秒，默认 5 秒）；手动模式停用自动移动，只通过双向按钮移出或返回。支持录入新的全局热键，冲突时保留原热键，保存后立即生效并持久化到 settings.json。支持修饰键组合以及 F1–F24（F12 除外）。