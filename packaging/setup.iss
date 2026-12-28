; Installationsprogramm (Inno Setup 6). Aufruf: iscc /DVersion=0.2.0 packaging\setup.iss
; Installiert ohne Administratorrechte. Daten des Nutzers liegen getrennt unter
; %LOCALAPPDATA%\Allokations-Navigator und bleiben bei Update und Deinstallation erhalten.
[Setup]
AppId={{6E0C0A53-5C0B-4B39-9C6B-2D0E7A1F4C11}
AppName=Allokations-Navigator
AppVersion={#Version}
AppPublisher=Allokations-Navigator
DefaultDirName={autopf}\Allokations-Navigator
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Allokations-Navigator-Setup
SetupIconFile=navigator.ico
UninstallDisplayIcon={app}\Allokations-Navigator.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Allokations-Navigator\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Allokations-Navigator"; Filename: "{app}\Allokations-Navigator.exe"
Name: "{autodesktop}\Allokations-Navigator"; Filename: "{app}\Allokations-Navigator.exe"

[Run]
Filename: "{app}\Allokations-Navigator.exe"; Description: "Allokations-Navigator starten"; Flags: nowait postinstall skipifsilent
