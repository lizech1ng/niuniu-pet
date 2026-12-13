#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

#define MyAppName "咕咕嘎嘎视频桌宠"
#define MyAppEnName "GogaPet"
#define MyAppPublisher "zhx-ic"
#define MyAppURL "https://github.com/zhx-ic/goga-pet"
#define MyAppExeName "GogaPet.exe"

[Setup]
AppId={{8C9B6E4A-2D3F-4E7B-9A1C-5F0D2E8B4A11}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppEnName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=GogaPet-Windows-Setup
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 只支持 Windows 10/11 64 位：运行包内含 python3xx.dll + PyQt6 x64
MinVersion=10.0
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 默认「仅为我安装」，装到 %LOCALAPPDATA%\Programs，不需要管理员权限
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; 桌宠正在运行时提示先退出，避免覆盖正在使用的 dll
AppMutex=Global\VideoPet_SingleInstance_v1
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional options:"
Name: "autostart"; Description: "Start GogaPet automatically when Windows starts"; GroupDescription: "Additional options:"; Flags: unchecked

[Files]
; 整包来自 PyInstaller 产物（含 _internal 里的 Python 运行时与全部依赖），
; 目标机器无需预装 Python / PyQt6 / OpenCV。
Source: "..\dist\GogaPet\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} 环境自检"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--check"; Flags: runminimized
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "GogaPet"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 只清理运行日志；config\ 里的用户设置保留，便于重装后继续使用
Type: filesandordirs; Name: "{app}\logs"
