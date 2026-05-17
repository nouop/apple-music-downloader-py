; Apple Music Downloader — Inno Setup 安装脚本
; 用法（在 Windows 上）:
;   1. 先运行 scripts/build_windows.ps1 构建 dist/am-dl-windows/
;   2. 安装 Inno Setup (https://jrsoftware.org/isdl.php)
;   3. 运行: iscc scripts/am-dl-setup.iss
;
; 生成产物: dist/am-dl-setup-{version}.exe

#define MyAppName "Apple Music Downloader"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "AM-DL Contributors"
#define MyAppURL "https://github.com/WorldObservationLog/apple-music-downloader-py"
#define MyAppExeName "am-dl.exe"
#define MyAppAssocName "Apple Music URL"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\AM-DL
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\dist\am-dl-windows\README.txt
OutputDir=..\dist
OutputBaseFilename=am-dl-setup-{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; 主程序
Source: "..\dist\am-dl-windows\am-dl.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\am-dl-windows\alacfix.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\am-dl-windows\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; 外部工具
Source: "..\dist\am-dl-windows\tools\ffmpeg.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\am-dl-windows\tools\mp4decrypt.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "..\dist\am-dl-windows\tools\MP4Box.exe"; DestDir: "{app}\tools"; Flags: ignoreversion

; 配置模板
Source: "..\dist\am-dl-windows\config.yaml.example"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Parameters: "--help"
Name: "{group}\{cm:ProgramOnTheWeb,{#MyAppName}}"; Filename: "{#MyAppURL}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--help"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
// 安装后自动配置 PATH
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    // 提示用户配置 config.yaml
    if not FileExists(ExpandConstant('{app}\config.yaml')) then
    begin
      FileCopy(
        ExpandConstant('{app}\config.yaml.example'),
        ExpandConstant('{app}\config.yaml'),
        False
      );
    end;
  end;
end;
