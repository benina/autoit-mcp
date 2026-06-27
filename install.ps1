<#
  install.ps1 — one-shot setup for the portable autoit-mcp on a new Windows box.

  What it does:
    1. finds Python 3 (py -3 / python),
    2. creates a self-contained venv inside this folder (.venv),
    3. installs requirements (mcp + PyAutoIt = bundled AutoItX DLL),
    4. smoke-tests the server (lists tools),
    5. writes mcp.snippet.json with the ABSOLUTE paths for THIS machine,
       ready to paste into your project's .mcp.json.

  Run from this folder:   powershell -ExecutionPolicy Bypass -File .\install.ps1
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
Write-Host "[autoit-mcp] install dir: $root" -ForegroundColor Cyan

# 1) locate python --------------------------------------------------------------
function Find-Python {
  $cands = @()
  $pyLauncher = (Get-Command py -ErrorAction SilentlyContinue)
  if ($pyLauncher) { $cands += "py -3" }
  foreach ($n in 'python','python3') {
    $c = Get-Command $n -ErrorAction SilentlyContinue
    if ($c) { $cands += $c.Source }
  }
  if (-not $cands) { throw "Python 3 not found. Install it from python.org (tick 'Add to PATH')." }
  return $cands[0]
}
$py = Find-Python
Write-Host "[autoit-mcp] using python: $py"

# 2) venv -----------------------------------------------------------------------
$venv = Join-Path $root '.venv'
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
  Write-Host "[autoit-mcp] creating venv .venv ..."
  if ($py -eq 'py -3') { & py -3 -m venv $venv } else { & $py -m venv $venv }
}
$vpy = Join-Path $venv 'Scripts\python.exe'

# 3) deps -----------------------------------------------------------------------
Write-Host "[autoit-mcp] installing requirements ..."
& $vpy -m pip install --upgrade pip --quiet
& $vpy -m pip install -r (Join-Path $root 'requirements.txt') --quiet
Write-Host "[autoit-mcp] deps installed." -ForegroundColor Green

# 4) smoke test -----------------------------------------------------------------
Write-Host "[autoit-mcp] smoke test ..."
$smoke = @"
import importlib.util,sys,asyncio
spec=importlib.util.spec_from_file_location('m',r'$root\server.py')
m=importlib.util.module_from_spec(spec); sys.argv=['server.py']; spec.loader.exec_module(m)
loop=asyncio.new_event_loop()
tools=loop.run_until_complete(m.mcp.list_tools())
print('TOOLS', len(tools))
"@
$tmp = Join-Path $env:TEMP 'autoit_mcp_smoke.py'
Set-Content -Path $tmp -Value $smoke -Encoding utf8
& $vpy $tmp
Remove-Item $tmp -ErrorAction SilentlyContinue

# 5) emit .mcp.json snippet -----------------------------------------------------
$serverPath = (Join-Path $root 'server.py')
$snippet = [ordered]@{
  mcpServers = [ordered]@{
    autoit = [ordered]@{
      command = $vpy
      args    = @($serverPath)
    }
  }
}
$snippetPath = Join-Path $root 'mcp.snippet.json'
$snippet | ConvertTo-Json -Depth 6 | Set-Content -Path $snippetPath -Encoding utf8

# optional: detect bundled full AutoIt
$bundled = Join-Path $root 'autoit3\AutoIt3_x64.exe'
$autoitMsg = if (Test-Path $bundled) { "bundled (autoit3\) -> au_run_au3 / au_compile_au3 enabled" }
             elseif ($env:AUTOIT3_EXE) { "env AUTOIT3_EXE = $env:AUTOIT3_EXE" }
             else { "NOT found -> 31 DLL tools work; au_run_au3 disabled until you add autoit3\ or set AUTOIT3_EXE" }

# 6) install the bundled skill -------------------------------------------------
$skillSrc = Join-Path $root 'skill\autoit-gui'
$skillMsg = "no bundled skill found"
if (Test-Path (Join-Path $skillSrc 'SKILL.md')) {
  $skillDst = Join-Path $env:USERPROFILE '.claude\skills\autoit-gui'
  New-Item -ItemType Directory -Force -Path $skillDst | Out-Null
  Copy-Item (Join-Path $skillSrc '*') $skillDst -Recurse -Force
  $skillMsg = "installed -> $skillDst (restart Claude Code to load)"
}

Write-Host ""
Write-Host "==================== DONE ====================" -ForegroundColor Green
Write-Host "Full AutoIt: $autoitMsg"
Write-Host "Skill 'autoit-gui': $skillMsg"
Write-Host "Snippet written: $snippetPath"
Write-Host ""
Write-Host "Next: merge mcp.snippet.json into your project's .mcp.json, then restart Claude Code and approve 'autoit'." -ForegroundColor Yellow
Write-Host "Snippet contents:" -ForegroundColor Cyan
Get-Content $snippetPath
