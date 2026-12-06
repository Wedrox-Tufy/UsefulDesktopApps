; Clipboard Manager - Windows kurulum betiği (Inno Setup 6)
; build.py tarafından şu tanımlarla çağrılır: AppVersion, SourceDir, OutputDir, IconFile

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\ClipboardManager"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

#define AppName "Clipboard Manager"
#define AppExe "ClipboardManager.exe"

[Setup]
AppId={{6F1B6A51-2C8E-4C8E-9C1E-5A3B0E8C2D11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=UsefulDesktopApps
VersionInfoVersion={#AppVersion}
; Kullanıcı başına kurulum: yönetici izni gerekmez.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\ClipboardManager
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=ClipboardManager-{#AppVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=force
#ifdef IconFile
SetupIconFile={#IconFile}
#endif

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "autostart"; Description: "Windows açıldığında otomatik başlat"; GroupDescription: "Ek seçenekler:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ClipboardManager"; ValueData: """{app}\{#AppExe}"""; Tasks: autostart
; Kullanıcı otomatik başlatmayı sonradan uygulamadan açmış olsa da kaldırırken temizle.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "ClipboardManager"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#AppExe}"; Description: "{#AppName} uygulamasını başlat"; Flags: nowait postinstall skipifsilent
; Otomatik güncelleme: sessiz kurulum /RELAUNCH ile çağrılınca uygulamayı yeniden aç.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: WizardSilent and IsRelaunch

[Code]
function IsRelaunch: Boolean;
begin
  Result := Pos('/RELAUNCH', UpperCase(GetCmdTail)) > 0;
end;

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "StopClipboardManager"
