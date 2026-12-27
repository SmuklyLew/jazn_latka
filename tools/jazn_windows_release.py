"""Generate an Inno Setup project from a verified clean release, never a developer's home."""
from __future__ import annotations

import argparse
from pathlib import Path

from latka_jazn.version import PACKAGE_VERSION
from tools import jazn_installer as installer

# ISCC requires a publisher-configured signing tool named JaznPublisher.
# No unsigned distribution fallback, no elevation or execution-policy overrides.
RECIPE = r'''[Setup]
AppName=Jaźń
AppVersion=@VERSION@
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=lowest
CreateAppDir=no
Uninstallable=no
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
WizardStyle=modern
OutputBaseFilename=Jazn-@VERSION@-x64
SignTool=JaznPublisher
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Files]
Source: "payload\*"; DestDir: "{tmp}\SYSTEM"; Flags: recursesubdirs createallsubdirs

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
  Root: String;
begin
  if CurStep = ssPostInstall then
  begin
    Root := ExpandConstant('{tmp}\SYSTEM');
    if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
        '-NoProfile -File "' + Root + '\setup.ps1" -Mode gui',
        Root, SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) then
      RaiseException('Nie można uruchomić kreatora. Sprawdź wymagania Windows.');
    if ResultCode = 2 then
      Abort;
    if ResultCode <> 0 then
      RaiseException('Kreator nie potwierdził instalacji. Sprawdź komunikaty i ochronę Windows.');
  end;
end;
'''


def prepare(output: Path) -> Path:
    source = installer.setup.ROOT
    installer.integrity(source)
    installer.layout.target_check(source, output)
    output.mkdir()
    installer.deploy(source, None, output / "payload", register_copy=False)
    recipe = output / "Jazn.iss"
    recipe.write_text(RECIPE.replace("@VERSION@", PACKAGE_VERSION), encoding="utf-8-sig")
    return recipe


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New isolated directory outside the source tree")
    print(prepare(parser.parse_args().output))
