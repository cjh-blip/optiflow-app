; 光枢 · 图纸导入 —— Inno Setup 安装脚本
;
; 用法（在 optiflow-app 根目录）：
;   "<ISCC.exe>" /Qp installer\guangshu.iss
; 或直接跑 build_installer.ps1（自动探测 ISCC、先调 build_exe.ps1）
;
; 产物：dist\安装\光枢图纸导入_v0.6.0_win64_setup.exe
;
; 设计要点：
; - PrivilegesRequired=lowest：双击即装、不弹 UAC。{autopf} 在最低权限下
;   自动落到当前用户的 Program Files（%LOCALAPPDATA%\Programs），卸载也干净。
; - 绿色版并行保留：dist\光枢图纸导入\ 那个目录不动，安装包只是另一种交付形态。
; - 程序目录只装 exe + backend\；日志与 WebView2 缓存由壳写到 %LOCALAPPDATA%\Guangshu。

#define MyAppName "光枢图纸导入"
#ifndef MyAppVersion
#define MyAppVersion "0.6.0"
#endif
#define MyAppPublisher "cjh"
#define MyAppExeName "光枢图纸导入.exe"
#define SourceDir "..\dist\光枢图纸导入"

[Setup]
; AppId 固定不变：升级时才能识别为同一个软件，而不是装两份
AppId={{6F1C2A90-8E4B-4B7A-9C3D-2A5E7B1F4D62}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\安装
OutputBaseFilename=光枢图纸导入_v{#MyAppVersion}_win64_setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
SetupIconFile=..\assets\guangshu.ico
; 无代码签名：SmartScreen 会提示「未知发布者」，说明书首页已预先交代

[Languages]
; Inno Setup 6.3 起官方把简体中文从 Unofficial 目录撤了（官方仓库里已无
; Chinese*.isl）。这里用「Default.isl + 自备中文覆盖」的串接写法：基础消息全来自
; Default.isl，installer\ChineseSimplified.isl 只覆盖已翻译的那部分（按钮与
; 高频文案），没列到的自动回退英文，不会导致编译失败。
Name: "chinesesimp"; MessagesFile: "compiler:Default.isl,ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
Source: "{#SourceDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\backend\*"; DestDir: "{app}\backend"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时只清程序目录，用户产物（%LOCALAPPDATA%\Guangshu 与工作目录里的 Guangshu）保留
Type: filesandordirs; Name: "{app}\backend"
