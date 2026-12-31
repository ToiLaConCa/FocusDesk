; Bo cai FocusDesk: cai cho rieng nguoi dung hien tai, khong can quyen quan tri.
; Go cai dat KHONG xoa %LOCALAPPDATA%\FocusDesk (du lieu nguoi hoc).
#define Ten "FocusDesk"
#define PhienBan "1.0.0"
; Ten nguoi dung doc. PhienBan la so ky thuat. Ban cong khai dem lai tu 1.0.0, sau cac ban rieng toi 1.2.1.
#define TenBan "Beta 1.0.0"
#define KhoaWV "Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

[Setup]
; AppId giu nguyen mai mai: doi AppId thi ban moi khong ghi de len ban cu
AppId={{5E0B7B0C-7D5B-4B0E-9C57-2B6F0C1D9A41}
AppName={#Ten}
AppVersion={#PhienBan}
AppVerName={#Ten} {#TenBan}
VersionInfoVersion={#PhienBan}
LicenseFile=..\..\LICENSE
AppPublisher=ToiLaConCa
PrivilegesRequired=lowest
; Universal C Runtime la cua Windows 10 tro len, goi khong kem theo
MinVersion=10.0
DefaultDirName={autopf}\{#Ten}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=ra
OutputBaseFilename=FocusDesk-Setup-{#PhienBan}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
SetupIconFile=icon\focusdesk.ico
UninstallDisplayIcon={app}\FocusDesk.exe

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "ra\dist\FocusDesk\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; Bootstrapper WebView2 cua Microsoft, dat canh file nay. Thieu thi bo cai van chay, chi khong tu cai WebView2 duoc.
Source: "MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall skipifsourcedoesntexist; Check: ThieuWebView2

[InstallDelete]
; Xoa thu vien cua ban cu truoc khi chep ban moi, tranh lan file
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#Ten}"; Filename: "{app}\FocusDesk.exe"
Name: "{autodesktop}\{#Ten}"; Filename: "{app}\FocusDesk.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; Check: ThieuWebView2; Flags: skipifdoesntexist
Filename: "{app}\FocusDesk.exe"; Description: "{cm:LaunchProgram,{#Ten}}"; Flags: nowait postinstall skipifsilent

[Code]
function CoWebView2(Goc: Integer; Duong: String): Boolean;
var V: String;
begin
  Result := RegQueryStringValue(Goc, Duong, 'pv', V) and (V <> '') and (V <> '0.0.0.0');
end;

function ThieuWebView2: Boolean;
begin
  Result := not (CoWebView2(HKLM, 'SOFTWARE\WOW6432Node\{#KhoaWV}') or CoWebView2(HKCU, 'Software\{#KhoaWV}'));
end;
