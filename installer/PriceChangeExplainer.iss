; Inno Setup script for the Windows installer (DEVELOPING.md, "Build the installer").
; Build the program with PyInstaller first, then from the project folder:
;   iscc /DAppVersion=1.0.0 installer\PriceChangeExplainer.iss
; Output: dist\PriceChangeExplainer-Setup-<version>.exe
;
; The installer holds: the program (Python runtime and libraries bundled by PyInstaller), the page,
; the prompts and the small fictional sample. It never holds a key, .env, logs or the full legacy data.
; The user's settings and data live in %APPDATA%\PriceChangeExplainer, outside the install folder,
; so an update keeps them; the uninstaller asks before removing them (default: keep).

#ifndef AppVersion
  #define AppVersion "1.0.1"
#endif
#define AppName "Price Change Explainer"
#define AppExe "PriceChangeExplainer.exe"
#define DataFolder "PriceChangeExplainer"

[Setup]
AppId={{6C1E7C5B-3F4A-4E0B-9A8D-2B7E51C4D9A1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=price-change-explainer (Capstone 1, Scenario 1)
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; per-user install: no administrator rights needed
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=PriceChangeExplainer-Setup-{#AppVersion}
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\prompts\*.md"; DestDir: "{app}\prompts"; Attribs: readonly; Flags: ignoreversion overwritereadonly uninsremovereadonly
Source: "..\sample_data\exports\*"; DestDir: "{app}\sample_data\exports"; Attribs: readonly; Flags: ignoreversion recursesubdirs overwritereadonly uninsremovereadonly
Source: "..\sample_data\company_files\*"; DestDir: "{app}\sample_data\company_files"; Attribs: readonly; Flags: ignoreversion recursesubdirs createallsubdirs overwritereadonly uninsremovereadonly
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#AppExe}"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\{#DataFolder}');
    if DirExists(DataDir) then
      if MsgBox('Also remove my data?' #13#10 #13#10 +
                'This deletes your saved settings (including your AI key), the cleaned data and the AI log in ' +
                DataDir + '.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
