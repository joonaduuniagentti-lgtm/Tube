[Setup]
AppId=fi.tube.app
AppName=Tube
AppVersion={#Version}
DefaultDirName={localappdata}\Programs\Tube
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
DisableDirPage=yes
DisableWelcomePage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=no
UsePreviousAppDir=no
OutputDir=..\dist
OutputBaseFilename=TubeSetup
WizardStyle=modern
WizardSizePercent=118
Compression=lzma2/fast
SolidCompression=yes
ArchiveExtraction=full
UninstallDisplayName=Tube
CloseApplications=no

[Languages]
Name: "fi"; MessagesFile: "compiler:Languages\Finnish.isl"

[Files]
#include "..\dist\packages.iss"
Source: "..\dist\TubeHost\*"; DestDir: "{app}\desktop"; Flags: ignoreversion recursesubdirs
Source: "..\ui\*"; DestDir: "{app}\ui"; Flags: ignoreversion recursesubdirs

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\fi.tube.app"; ValueType: string; ValueName: ""; ValueData: "{app}\desktop\fi.tube.app.json"; Flags: uninsdeletevalue uninsdeletekeyifempty
Root: HKCU; Subkey: "Software\BraveSoftware\Brave-Browser\NativeMessagingHosts\fi.tube.app"; ValueType: string; ValueName: ""; ValueData: "{app}\desktop\fi.tube.app.json"; Flags: uninsdeletevalue uninsdeletekeyifempty

[Code]
var
  Folder: TNewEdit;
  CopyButton, OpenButton: TNewButton;

procedure CopyPath(Sender: TObject);
begin
  Folder.SelectAll;
  SendMessage(Folder.Handle, $301, 0, 0);
  CopyButton.Caption := 'Polku kopioitu';
end;

procedure OpenBrave(Sender: TObject);
var
  Path: String;
  Code: Integer;
begin
  Path := ExpandConstant('{localappdata}\BraveSoftware\Brave-Browser\Application\brave.exe');
  if not FileExists(Path) then
    Path := ExpandConstant('{pf64}\BraveSoftware\Brave-Browser\Application\brave.exe');
  if not FileExists(Path) then
    Path := ExpandConstant('{pf32}\BraveSoftware\Brave-Browser\Application\brave.exe');
  if not FileExists(Path) then
    MsgBox('Avaa Brave ja kirjoita osoiteriville brave://extensions', mbInformation, MB_OK)
  else if not Exec(Path, 'brave://extensions/', '', SW_SHOWNORMAL, ewNoWait, Code) then
    MsgBox('Avaa Bravessa brave://extensions', mbInformation, MB_OK);
end;

procedure InitializeWizard;
begin
  Folder := TNewEdit.Create(WizardForm);
  Folder.Parent := WizardForm.FinishedPage;
  Folder.ReadOnly := True;
  Folder.Left := WizardForm.FinishedLabel.Left;
  Folder.Width := WizardForm.FinishedLabel.Width;
  CopyButton := TNewButton.Create(WizardForm);
  CopyButton.Parent := Folder.Parent;
  CopyButton.Caption := 'Kopioi kansiopolku';
  CopyButton.OnClick := @CopyPath;
  OpenButton := TNewButton.Create(WizardForm);
  OpenButton.Parent := Folder.Parent;
  OpenButton.Caption := 'Avaa Brave';
  OpenButton.OnClick := @OpenBrave;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID <> wpFinished then exit;
  WizardForm.FinishedHeadingLabel.Caption := 'Tube on asennettu';
  WizardForm.FinishedLabel.Caption :=
    '1. Kopioi alla oleva kansiopolku.' + #13#10 +
    '2. Avaa Bravessa brave://extensions ja ota kehittäjätila käyttöön.' + #13#10 +
    '3. Valitse Lataa pakkaamaton laajennus (Load unpacked). Liitä polku kansiokenttään ja hyväksy valinta.';
  WizardForm.FinishedLabel.Height := ScaleY(108);
  Folder.Text := ExpandConstant('{app}\ui');
  Folder.Top := WizardForm.FinishedLabel.Top + WizardForm.FinishedLabel.Height + ScaleY(4);
  CopyButton.SetBounds(Folder.Left, Folder.Top + Folder.Height + ScaleY(9),
    (Folder.Width - ScaleX(8)) div 2, ScaleY(26));
  OpenButton.SetBounds(CopyButton.Left + CopyButton.Width + ScaleX(8),
    CopyButton.Top, CopyButton.Width, CopyButton.Height);
end;
