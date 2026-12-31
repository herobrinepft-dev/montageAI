<#
  MontageAI Studio — installation et lancement automatiques (Windows 10/11)

  Une seule commande (PowerShell) :
    irm https://raw.githubusercontent.com/herobrinepft-dev/montageAI/main/install.ps1 | iex

  Ou, depuis le dossier du dépôt :
    powershell -ExecutionPolicy Bypass -File install.ps1

  Étapes : Git → dépôt → Python → FFmpeg → dépendances Python → voix → raccourci bureau
           → connexion à Claude Code (MCP, si présent) → lancement.
  Options : -NoLaunch (ne pas lancer), -Dir <dossier> (emplacement du clone).
#>
param(
  [string]$Dir = "$HOME\montageAI",
  [switch]$NoLaunch
)
$ErrorActionPreference = "Stop"
$Repo = "https://github.com/herobrinepft-dev/montageAI.git"

function Step($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "    OK  $t" -ForegroundColor Green }
function Warn($t) { Write-Host "    !!  $t" -ForegroundColor Yellow }
function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}
function Has($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Winget-Install($id, $name) {
  if (-not (Has winget)) { throw "winget est introuvable : installez « $name » manuellement puis relancez." }
  Write-Host "    Installation de $name (winget)…"
  winget install -e --id $id --silent --accept-package-agreements --accept-source-agreements | Out-Null
  Refresh-Path
}

Write-Host "MontageAI Studio — installation automatique" -ForegroundColor Magenta

# ---------------------------------------------------------------- 1. code source
Step "Code source"
$here = if ($PSScriptRoot) { $PSScriptRoot } else { "" }
if ($here -and (Test-Path (Join-Path $here "main.py"))) {
  $Root = $here
  Ok "Dépôt local : $Root"
} else {
  if (-not (Has git)) { Winget-Install "Git.Git" "Git" }
  if (Test-Path (Join-Path $Dir ".git")) {
    git -C $Dir pull --ff-only | Out-Null
    Ok "Mis à jour : $Dir"
  } else {
    git clone --depth 1 $Repo $Dir
    Ok "Cloné dans $Dir"
  }
  $Root = $Dir
}
Set-Location $Root

# ---------------------------------------------------------------- 2. Python 3.11+
Step "Python"
function Find-Python {
  foreach ($c in @("py -3.13", "py -3.12", "py -3.11", "python", "python3")) {
    $parts = $c.Split(" ")
    try {
      $v = & $parts[0] $parts[1..9] -c "import sys;print('%d.%d'%sys.version_info[:2])" 2>$null
      if ($v -and [version]$v -ge [version]"3.11") { return ,$parts }
    } catch {}
  }
  return $null
}
$Py = Find-Python
if (-not $Py) {
  Winget-Install "Python.Python.3.12" "Python 3.12"
  $Py = Find-Python
  if (-not $Py) { throw "Python 3.11+ introuvable après installation. Ouvrez un nouveau terminal et relancez." }
}
function PyRun { & $Py[0] $Py[1..9] @args }
Ok ("Python " + (PyRun -c "import sys;print(sys.version.split()[0])"))

# ---------------------------------------------------------------- 3. FFmpeg
Step "FFmpeg"
if (-not (Has ffmpeg)) { Winget-Install "Gyan.FFmpeg" "FFmpeg" }
if (Has ffmpeg) { Ok "FFmpeg présent" } else { Warn "FFmpeg sera disponible au prochain terminal (repli imageio-ffmpeg en attendant)" }

# ---------------------------------------------------------------- 4. dépendances Python
Step "Dépendances Python (quelques minutes la première fois)"
PyRun -m pip install --upgrade pip --quiet --disable-pip-version-check
PyRun -m pip install -r requirements.txt imageio-ffmpeg --quiet --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw "Échec de l'installation des dépendances Python." }
Ok "Dépendances installées"
# Le rendu motion design utilise Microsoft Edge ; Chromium n'est téléchargé que si Edge est absent
$edge = Test-Path "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not $edge) { PyRun -m playwright install chromium | Out-Null; Ok "Navigateur de rendu installé" } else { Ok "Microsoft Edge détecté (rendu motion design)" }

# ---------------------------------------------------------------- 5. voix & réglages
Step "Voix off"
$dataDir = Join-Path $HOME ".montageai"
New-Item -ItemType Directory -Force $dataDir | Out-Null
$settingsFile = Join-Path $dataDir "settings.json"
$settings = @{}
if (Test-Path $settingsFile) {
  try { (Get-Content $settingsFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $settings[$_.Name] = $_.Value } } catch {}
}
$motionStudio = Join-Path $env:APPDATA "Motion Studio\voix"
if (Test-Path (Join-Path $motionStudio "moteur\voicebox-server.exe")) {
  $settings["voices_dir"] = $motionStudio
  Ok "Moteur de voix Motion Studio détecté : voix clonées complètes"
} else {
  $settings["voices_dir"] = (Join-Path $Root "voix")
  Ok "Voix intégrées au dépôt : $(Join-Path $Root 'voix')"
  Warn "Pour les voix clonées, placez voicebox-server.exe dans voix\moteur\ (sinon : voix Windows hors ligne)"
}
($settings | ConvertTo-Json -Depth 6) | Set-Content -Encoding UTF8 $settingsFile

# ---------------------------------------------------------------- 6. raccourci bureau
Step "Raccourci bureau"
try {
  $pyw = PyRun -c "import sys,os;p=os.path.join(os.path.dirname(sys.executable),'pythonw.exe');print(p if os.path.exists(p) else sys.executable)"
  $sh = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "MontageAI Studio.lnk"))
  $sh.TargetPath = $pyw
  $sh.Arguments = "`"$(Join-Path $Root 'main.py')`""
  $sh.WorkingDirectory = $Root
  $ico = Join-Path $Root "ui\assets\icon.ico"
  if (Test-Path $ico) { $sh.IconLocation = $ico }
  $sh.Save()
  Ok "Raccourci « MontageAI Studio » créé sur le bureau"
} catch { Warn "Raccourci non créé : $($_.Exception.Message)" }

# ---------------------------------------------------------------- 7. Claude (MCP)
Step "Connexion à Claude (MCP)"
$mcp = Join-Path $Root "mcp_server.py"
$pyExe = PyRun -c "import sys;print(sys.executable)"
if (Has claude) {
  claude mcp remove montageai --scope user 2>$null | Out-Null
  claude mcp add montageai --scope user -- "$pyExe" "$mcp" | Out-Null
  Ok "Serveur MCP « montageai » ajouté à Claude Code"
} else {
  Warn "Claude Code absent. Pour Claude Desktop, ajoutez dans claude_desktop_config.json :"
  Write-Host ('    "montageai": { "command": "' + $pyExe.Replace('\','\\') + '", "args": ["' + $mcp.Replace('\','\\') + '"] }')
}

# ---------------------------------------------------------------- 8. lancement
Step "Vérification"
PyRun -c "import sys;sys.path.insert(0,'.');import app.ai.ops,app.generators.ops,app.integrations.ops,app.ai.director,app.motion.ops,app.ai.autopilot,app.ai.features;from app.core.editor import OPS;print('    OK ',len(OPS),'opérations chargées')"
if ($LASTEXITCODE -ne 0) { throw "Le logiciel ne se charge pas (voir l'erreur ci-dessus)." }

if (-not $NoLaunch) {
  Step "Lancement de MontageAI Studio"
  Start-Process -FilePath $Py[0] -ArgumentList ($Py[1..9] + @("`"$(Join-Path $Root 'main.py')`"")) -WorkingDirectory $Root
  Ok "Application lancée"
}
Write-Host "`nInstallation terminée." -ForegroundColor Magenta
