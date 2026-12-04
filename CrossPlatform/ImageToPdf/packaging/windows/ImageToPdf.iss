; Image to PDF - Windows kurulum betiği (Inno Setup 6)
; build.py tarafından şu tanımlarla çağrılır: AppVersion, SourceDir, OutputDir, IconFile

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\ImageToPdf"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "Image to PDF"
#define AppExe "ImageToPdf.exe"

[Setup]
AppId={{B3E2F4A7-6C1D-4E8B-9A57-2D4C8E1F7A30}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=UsefulDesktopApps
VersionInfoVersion={#AppVersion}
; Kullanıcı başına kurulum: yönetici izni gerekmez.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ImageToPdf
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=ImageToPdf-{#AppVersion}-windows-setup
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
Name: "desktopicon"; Description: "Masaüstüne kısayol oluştur"; GroupDescription: "Ek seçenekler:"; Flags: unchecked
Name: "sendto"; Description: "Sağ tık › Gönder menüsüne ekle (seçili görselleri doğrudan uygulamaya gönderir)"; GroupDescription: "Ek seçenekler:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon
Name: "{usersendto}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: sendto

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#AppName} uygulamasını başlat"; Flags: nowait postinstall skipifsilent
