; ForceDelete - Windows kurulum betiği (Inno Setup 6)
; build.py tarafından şu tanımlarla çağrılır: AppVersion, SourceDir, OutputDir, IconFile

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\ForceDelete"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "ForceDelete"
#define AppExe "ForceDelete.exe"

[Setup]
AppId={{7C2B5E91-3F4A-4D8E-A6B1-9E0F2C4D8A17}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=UsefulDesktopApps
VersionInfoVersion={#AppVersion}
; Kullanıcı başına kurulum: yönetici izni gerekmez. Sağ tık menüsü de kullanıcıya özel kaydedilir.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ForceDelete
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=ForceDelete-{#AppVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes
#ifdef IconFile
SetupIconFile={#IconFile}
#endif

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "contextmenu"; Description: "Sağ tık menüsüne “Kilidi aç ve sil” ekle"; GroupDescription: "Ek seçenekler:"
Name: "desktopicon"; Description: "Masaüstüne kısayol oluştur"; GroupDescription: "Ek seçenekler:"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--register"; Flags: runhidden waituntilterminated; Tasks: contextmenu
Filename: "{app}\{#AppExe}"; Description: "{#AppName} uygulamasını aç"; Flags: nowait postinstall skipifsilent unchecked

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--unregister"; Flags: runhidden waituntilterminated; RunOnceId: "UnregisterContextMenu"
