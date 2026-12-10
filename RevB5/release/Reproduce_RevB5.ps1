# Rev B5 verification. No source file edits, upload or manufacturing authorization.
# Compatible argument handling for Windows PowerShell 5.1 and PowerShell 7.
param(
  [Parameter(Mandatory=$true)][string]$KiCadBin,
  [Parameter(Mandatory=$true)][string]$BaselineB4,
  [Parameter(Mandatory=$true)][string]$Project,
  [Parameter(Mandatory=$true)][string]$Output,
  [string]$Stem = 'HMC634LC4_6GHz_RevB5',
  [string]$MatlabExe,
  [int]$Workers = 2
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$Source = Split-Path -Parent $PSScriptRoot
$KiCadBin = (Resolve-Path -LiteralPath $KiCadBin).ProviderPath
$BaselineB4 = (Resolve-Path -LiteralPath $BaselineB4).ProviderPath
$Project = (Resolve-Path -LiteralPath $Project).ProviderPath
$Output=[System.IO.Path]::GetFullPath($Output)
foreach ($root in @($BaselineB4,$Project,$Source)) {
  if ($Output -eq $root -or $Output.StartsWith(($root + '\'),[System.StringComparison]::OrdinalIgnoreCase)) {
    throw 'Use a fresh output directory outside both source projects and this script package.'
  }
}
if (Test-Path -LiteralPath $Output) { throw 'Use a fresh output directory for auditability.' }
[void](New-Item -ItemType Directory -Path $Output)
$py=Join-Path $KiCadBin 'python.exe'
$cli=Join-Path $KiCadBin 'kicad-cli.exe'
$env:KICAD_DIR=Split-Path -Parent $KiCadBin
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$sch=Join-Path $Project ($Stem+'.kicad_sch')
$pcb=Join-Path $Project ($Stem+'.kicad_pcb')
$staged=Join-Path $Output 'staged'
$simdir=Join-Path $Output 'sim'
$rfout=Join-Path $Output 'rf'
$matout=Join-Path $Output 'matlab_stage'
$table=Join-Path $PSScriptRoot 'IMPEDANCE_AND_FAB_TABLE.png'
$script:Failed=New-Object 'System.Collections.Generic.List[string]'
function Run-Check {
  param([string]$Name,[string]$App,[string[]]$ArgsList)
  if (-not (Test-Path -LiteralPath $App)) { $script:Failed.Add("$Name missing: $App");return $false }
  Write-Host ('=== '+$Name)
  & $App @ArgsList | Out-Host
  if ($LASTEXITCODE -ne 0) { $script:Failed.Add("$Name failed: $LASTEXITCODE");return $false }
  return $true
}
$thruBoard=Join-Path $BaselineB4 'THRU_SingleEnd_W18/THRU_SingleEnd_W18.kicad_pcb'
# Construct the CJK segment without relying on PowerShell 5.1's UTF-8/BOM default.
$mfgName=-join [char[]](0x5236,0x9020,0x6587,0x4EF6)
$thruZip=Join-Path (Join-Path $BaselineB4 $mfgName) 'THRU_RevB_Gerber.zip'
$erc=Run-Check 'schematic ERC' $cli @('sch','erc','--severity-all','--exit-code-violations','--format','json','-o',(Join-Path $Output 'ERC.json'),$sch)
$drc=Run-Check 'PCB DRC/parity' $cli @('pcb','drc','--schematic-parity','--severity-all','--exit-code-violations','--format','json','-o',(Join-Path $Output 'DRC.json'),$pcb)
[void](Run-Check 'schematic PDF' $cli @('sch','export','pdf','-o',(Join-Path $Output 'HMC634LC4_6GHz_RevB5_Schematic.pdf'),$sch))
$xml=Join-Path $Output 'RevB5_Netlist.xml'
$bom=Join-Path $Project 'HMC634LC4_6GHz_RevB5_BOM.csv'
if (Run-Check 'fresh schematic XML' $cli @('sch','export','netlist','--format','kicadxml','-o',$xml,$sch)) {
  [void](Run-Check 'schematic PCB BOM parity' $py @('-B',(Join-Path $PSScriptRoot 'check_source_parity.py'),'--xml',$xml,'--pcb',$pcb,'--bom',$bom,'--out',(Join-Path $Output 'source_parity.json')))
}
$b4Board=Join-Path $BaselineB4 'HMC634LC4_6GHz_RevA.kicad_pcb'
[void](Run-Check 'mechanical and edge geometry' $py @('-B',(Join-Path $PSScriptRoot 'check_board_geometry.py'),'--pcb',$pcb,'--baseline',$b4Board,'--out',(Join-Path $Output 'board_geometry.json')))
[void](Run-Check 'RF copper and stackup lock' $py @('-B',(Join-Path $PSScriptRoot 'check_rf_lock.py'),'--board',$pcb,'--baseline',$b4Board,'--out',(Join-Path $Output 'RF_structure.json')))
$geom=Run-Check 'RF extraction/THRU' $py @('-B',(Join-Path $Source 'rf/extract_revb_profiles.py'),'--board',$pcb,'--baseline',$BaselineB4,'--thru',$thruBoard,'--thru-zip',$thruZip,'--out',$rfout)
[void](Run-Check 'transient matrices, 33+21 regressions, one-second faults and DC' $py @('-B',(Join-Path $Source 'sim/run_all.py'),'--out',$simdir,'--workers',([string]$Workers)))
if ($geom) {
  if (-not $MatlabExe) { $script:Failed.Add('MATLAB executable must be provided; RF Toolbox is required.') }
  elseif (Run-Check 'stage MATLAB' $py @('-B',(Join-Path $Source 'rf/stage_matlab.py'),'--baseline',$BaselineB4,'--profiles',$rfout,'--out',$matout)) {
    $mfile=(Join-Path $matout 'MainBoard_MATLAB').Replace("'","''")
    if (Run-Check 'native MATLAB RF replay' $MatlabExe @('-batch',("addpath('"+$mfile+"'); verify_revb_full_copper"))) {
      [void](Run-Check 'MATLAB result gate' $py @('-B',(Join-Path $Source 'rf/stage_matlab.py'),'--baseline',$BaselineB4,'--profiles',$rfout,'--out',$matout,'--check-only'))
    }
  }
}
if ($erc -and $drc -and $geom -and $script:Failed.Count -eq 0) {
  if (Run-Check 'fabrication staging' $py @('-B',(Join-Path $PSScriptRoot 'pack_revb5_gerbers.py'),'--pcb',$pcb,'--table',$table,'--out',$staged)) {
    [void](Run-Check 'independent Gerber export check' $py @('-B',(Join-Path $PSScriptRoot 'check_gerbers.py'),'--cli',$cli,'--pcb',$pcb,'--zip',(Join-Path $staged 'HMC634LC4_RevB5_Gerber.zip'),'--table',$table,'--out',(Join-Path $Output 'gerber_export_parity.json')))
  }
} else { Write-Host 'No manufacturing ZIP generated by this run: a prerequisite is open.' }
if ($script:Failed.Count -gt 0) {
  $script:Failed | Set-Content -LiteralPath (Join-Path $Output 'NO_RELEASE.txt') -Encoding utf8
  exit 1
}
Write-Host 'Automated checks passed. Review geometry exceptions, BOM and the release record before ordering. Never fit U1 just because this script passed.'
exit 0
