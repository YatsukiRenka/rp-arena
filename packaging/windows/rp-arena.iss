; SPDX-License-Identifier: AGPL-3.0-only
; Inno Setup 安装器：程序文件按用户安装；运行期 data/ 首次默认写入
; %LOCALAPPDATA%\RP Arena，但用户可在通用设置迁移到任意专用目录。

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "build\windows\dist\RP Arena"
#endif
#ifndef OutputDir
  #define OutputDir "build\release"
#endif

[Setup]
AppId={{24A9B9A1-4E78-4EEF-9907-98D6A2CF8D9B}
AppName=RP Arena
AppVersion={#AppVersion}
AppPublisher=Yatsuki Renka
AppPublisherURL=https://github.com/YatsukiRenka/rp-arena
AppSupportURL=https://github.com/YatsukiRenka/rp-arena/issues
DefaultDirName={localappdata}\Programs\RP Arena
DefaultGroupName=RP Arena
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=rp-arena-v{#AppVersion}-windows-installer
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\RP Arena.exe

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\RP Arena"; Filename: "{app}\RP Arena.exe"
Name: "{autodesktop}\RP Arena"; Filename: "{app}\RP Arena.exe"

[Run]
Filename: "{app}\RP Arena.exe"; Description: "启动 RP Arena"; Flags: nowait postinstall skipifsilent
