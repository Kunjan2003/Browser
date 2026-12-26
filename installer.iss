; Build with: iscc /DVersion=0.3.0 installer.iss
[Setup]
AppId={{6C1D7C2B-5C0E-4D0B-9C55-7A1E3B0C9A41}
AppName=Traceleaf
AppVersion={#Version}
AppPublisher=Kunjan Herma
AppPublisherURL=https://github.com/Kunjan2003/Browser
DefaultDirName={autopf}\Traceleaf
DefaultGroupName=Traceleaf
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=release
OutputBaseFilename=Traceleaf-{#Version}-Setup
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
UninstallDisplayIcon={app}\Traceleaf.exe

[Files]
Source: "dist\Traceleaf\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Traceleaf"; Filename: "{app}\Traceleaf.exe"
Name: "{autodesktop}\Traceleaf"; Filename: "{app}\Traceleaf.exe"

[Run]
Filename: "{app}\Traceleaf.exe"; Description: "Open Traceleaf"; Flags: nowait postinstall
