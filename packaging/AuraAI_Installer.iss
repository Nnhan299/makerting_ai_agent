; Script tạo bộ cài đặt Windows chuyên nghiệp (AuraAI_Setup.exe) bằng Inno Setup 6
; Trước khi biên dịch file .iss này, hãy chạy: py -3.11 build_desktop.py

#define MyAppName "AuraAI Marketing Studio"
#define MyAppVersion "3.3.0"
#define MyAppPublisher "AuraAI"
#define MyAppExeName "AuraAI.exe"

[Setup]
AppId={{8D6E7B9C-4E11-4F2B-9A3E-1C8A22B9F330}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AuraAI
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=Output
OutputBaseFilename=AuraAI_Setup_v{#MyAppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
1
[Tasks]
Name: "desktopicon"; Description: "Tao bieu tuong ngoai Desktop (Create a desktop icon)"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "..\dist\AuraAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Go cai dat {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Mo ngay {#MyAppName}"; Flags: nowait postinstall skipifsilent
