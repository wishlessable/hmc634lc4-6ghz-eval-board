param([string]$Python="",[int]$Workers=3,[string]$Output="")
$ErrorActionPreference="Stop"
if (-not $Python) {
    $cli=Get-Command kicad-cli.exe -ErrorAction SilentlyContinue
    $cand=@()
    if($cli){$cand += Join-Path (Split-Path $cli.Source) 'python.exe'}
    if($env:KICAD_DIR){$cand += Join-Path $env:KICAD_DIR 'bin\python.exe'}
    $cand += @('C:\Program Files\KiCad\10.0\bin\python.exe','C:\KiCad\10.0\bin\python.exe')
    $Python=$cand | Where-Object {Test-Path -LiteralPath $_} | Select-Object -First 1
}
if (-not $Python -or !(Test-Path -LiteralPath $Python)) {throw 'Supply -Python pointing to KiCad 10 bin/python.exe'}
if (-not $Output) {$Output=Join-Path $PSScriptRoot 'evidence-rebuilt'}
& $Python -B (Join-Path $PSScriptRoot 'run_all.py') --workers $Workers --out $Output
exit $LASTEXITCODE
