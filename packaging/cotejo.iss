; The installer for Windows, by Inno Setup 6, of the folder that `folder.py` makes:
;   ISCC /DVersion=1.1.0 /DFolder=C:\...\build\Cotejo /O<where it goes> packaging\cotejo.iss
; - For one user, with no password of administrator.
; - An update closes the program, takes out the old folder whole, as Python would load what was left of another version, and puts the new one.
; - The library is in another folder (`system.data_folder`), and nothing here touches it, not even to uninstall: it only says where it is.
; This file is in UTF-8 with a BOM, or the accents would be lost.

#ifndef Version
  #error Say which version: /DVersion=1.1.0
#endif
#ifndef Folder
  #error Say where the folder of folder.py is: /DFolder=...
#endif
#ifndef Pack
  #define Pack "lzma2/max"
#endif
#define Page "https://github.com/gsteiners/cotejo"
#define Run "-E -s -m app.desktop"

[Setup]
AppId={{7B0E5C52-5C0F-4B0B-9A83-6E1D3A6C4F21}
AppName=Cotejo
AppVersion={#Version}
AppPublisher=Gabriel Steiner
AppPublisherURL={#Page}
AppSupportURL={#Page}/issues
AppUpdatesURL={#Page}/releases
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\Cotejo
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\cotejo.ico
UninstallDisplayIcon={app}\cotejo.ico
UninstallDisplayName=Cotejo
WizardStyle=modern
Compression={#Pack}
SolidCompression=yes
OutputBaseFilename=Cotejo-Setup-{#Version}
; The program is closed by itself, in PrepareToInstall, and never by force.
CloseApplications=no

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
pt.Shortcut=Criar um atalho na Área de Trabalho
en.Shortcut=Create a shortcut on the Desktop
pt.Open=Abrir o Cotejo
en.Open=Open Cotejo
pt.StillOpen=O Cotejo continua aberto. Encerre-o pelo botão no alto da tela dele e tente de novo.
en.StillOpen=Cotejo is still open. Close it with the button at the top of its screen and try again.
pt.Another=A pasta %1 já tem outra coisa, que não é um Cotejo instalado. Nada foi mudado.
en.Another=The folder %1 already has something else, which is not an installed Cotejo. Nothing was changed.
pt.Kept=O Cotejo foi desinstalado. O seu acervo ficou, com os destaques, os códigos e as correções:%n%n%1%n%nSe você o instalar de novo, tudo volta como estava. Se não quiser mais o acervo, apague essa pasta.
en.Kept=Cotejo was uninstalled. Your library stayed, with the highlights, the codes and the corrections:%n%n%1%n%nIf you install it again, all will be as it was. If you do not want the library any more, delete that folder.

[Tasks]
Name: "desktop"; Description: "{cm:Shortcut}"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\LICENSES"

[Files]
Source: "{#Folder}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Cotejo"; Filename: "{app}\python\pythonw.exe"; Parameters: "{#Run}"; WorkingDir: "{app}\backend"; IconFilename: "{app}\cotejo.ico"
Name: "{userdesktop}\Cotejo"; Filename: "{app}\python\pythonw.exe"; Parameters: "{#Run}"; WorkingDir: "{app}\backend"; IconFilename: "{app}\cotejo.ico"; Tasks: desktop

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "{#Run}"; WorkingDir: "{app}\backend"; Description: "{cm:Open}"; Flags: nowait postinstall skipifsilent
; When the program itself asked for the update (`updates.py`), it opens again with no question.
Filename: "{app}\python\pythonw.exe"; Parameters: "{#Run}"; WorkingDir: "{app}\backend"; Flags: nowait; Check: Again

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\backend"

[Code]
const
  OpenStill = 3; { OPEN_STILL, in desktop.py }

function Again(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:ABRIR|0}') = '1');
end;

{ Closes the program that is open, which waits for what it is doing and may ask the user. One that does not run has nothing open. }
function Closed(): Boolean;
var
  Code: Integer;
begin
  Result := not Exec(ExpandConstant('{app}\python\pythonw.exe'), '{#Run} --encerrar', ExpandConstant('{app}\backend'), SW_HIDE, ewWaitUntilTerminated, Code)
    or (Code <> OpenStill);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if DirExists(ExpandConstant('{app}\backend')) and not FileExists(ExpandConstant('{app}\instalado')) then
    Result := FmtMessage(CustomMessage('Another'), [ExpandConstant('{app}')])
  else if not Closed() then
    Result := CustomMessage('StillOpen');
end;

function InitializeUninstall(): Boolean;
begin
  Result := Closed();
  if not Result then
    SuppressibleMsgBox(CustomMessage('StillOpen'), mbError, MB_OK, IDOK);
end;

{ Where the library is: `data_folder`, in system.py. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Left: String;
begin
  Left := ExpandConstant('{localappdata}\Cotejo');
  if (CurUninstallStep = usPostUninstall) and DirExists(Left) then
    SuppressibleMsgBox(FmtMessage(CustomMessage('Kept'), [Left]), mbInformation, MB_OK, IDOK);
end;
