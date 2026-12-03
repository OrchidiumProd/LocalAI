# LocalAI — outil d'exploitation du POC (Windows, PowerShell 5.1+ ou 7+).
# Usage : powershell -ExecutionPolicy Bypass -File scripts\localai.ps1 <commande> [options]
param(
  [Parameter(Position = 0)][string]$Commande = "help",
  [Parameter(Position = 1, ValueFromRemainingArguments = $true)][string[]]$Reste = @()
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Projet = "localai"
$VolumeModeles = "${Projet}_ollama_data"

function Info($m) { Write-Host "[localai] $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "[localai] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "[localai] $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host "[localai] $m" -ForegroundColor Red; exit 1 }

function Invoke-Docker {
  # Exécute docker avec les arguments donnés et échoue proprement en cas d'erreur
  & docker @args
  if ($LASTEXITCODE -ne 0) { Fail "Échec de : docker $($args -join ' ')" }
}

function Show-Usage {
@"
Commandes :
  install [--offline]   Prépare .env, télécharge les images et le modèle, démarre la stack
  start                 Démarre la stack
  stop                  Arrête la stack (les données sont conservées)
  status                État des services et modèles chargés
  logs [service]        Journaux (ollama, n8n, n8n-import)
  pull [modele]         Télécharge un modèle (défaut : LOCALAI_MODEL du .env)
  test                  Test de bout en bout : appelle le workflow de synthèse
  reimport              Réimporte workflows et credential (ÉCRASE les modifications faites dans n8n)
  bundle                Crée un bundle hors ligne avec empreintes SHA-256 (images + modèles)
  restore <dossier>     Restaure un bundle sur une machine sans Internet
"@ | Write-Host
}

function Read-Env {
  if (-not (Test-Path .env)) { Fail "Fichier .env absent : lancez d'abord 'scripts\localai.ps1 install'." }
  $script:Conf = @{}
  foreach ($ligne in Get-Content .env) {
    if ($ligne -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
      $script:Conf[$Matches[1]] = $Matches[2].Trim()
      [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2].Trim(), "Process")
    }
  }
}

function Test-Docker {
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Fail "Docker est introuvable. Installez Docker Desktop, Rancher Desktop ou Podman Desktop (avec docker compose)."
  }
  & docker compose version *> $null
  if ($LASTEXITCODE -ne 0) { Fail "Le plugin 'docker compose' est introuvable." }
  & docker info *> $null
  if ($LASTEXITCODE -ne 0) { Fail "Le moteur Docker ne répond pas. Est-il démarré ?" }
}

function New-Cle {
  $octets = New-Object byte[] 32
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($octets)
  return -join ($octets | ForEach-Object { $_.ToString("x2") })
}

function Initialize-Env {
  if (-not (Test-Path .env)) {
    $cle = New-Cle
    (Get-Content .env.example) -replace '^N8N_ENCRYPTION_KEY=.*', "N8N_ENCRYPTION_KEY=$cle" |
      Set-Content -Encoding ASCII .env
    Ok ".env créé avec une clé de chiffrement n8n neuve (sauvegardez ce fichier)."
  } else {
    Info ".env existant conservé."
  }
}

function Test-OllamaConteneur { return ((",$($env:COMPOSE_PROFILES),") -like "*,ollama-conteneur,*") }

function Wait-Url($url, $libelle, $max = 180) {
  $t = 0
  while ($true) {
    try { Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 5 | Out-Null; return } catch { }
    Start-Sleep -Seconds 3; $t += 3
    if ($t -ge $max) { Fail "$libelle ne répond pas après ${max}s (voir : scripts\localai.ps1 logs)." }
  }
}

function Invoke-Pull($modele) {
  Read-Env
  if (-not $modele) { $modele = $script:Conf["LOCALAI_MODEL"] }
  Info "Téléchargement du modèle $modele (plusieurs Go, une seule fois)..."
  if (Test-OllamaConteneur) { Invoke-Docker compose exec -T ollama ollama pull $modele }
  elseif (Get-Command ollama -ErrorAction SilentlyContinue) {
    & ollama pull $modele
    if ($LASTEXITCODE -ne 0) { Fail "Échec du téléchargement de $modele." }
  }
  else { Fail "Ollama natif introuvable. Installez-le ou utilisez COMPOSE_PROFILES=ollama-conteneur." }
  Ok "Modèle $modele disponible."
}

function Invoke-Install([switch]$Offline) {
  Test-Docker
  Initialize-Env
  Read-Env
  if (-not $Offline) {
    Info "Téléchargement des images épinglées (ollama $($script:Conf['OLLAMA_VERSION']), n8n $($script:Conf['N8N_VERSION']))..."
    Invoke-Docker compose pull
  }
  Info "Démarrage de la stack..."
  Invoke-Docker compose up -d
  if (-not $Offline) { Invoke-Pull $null }
  $port = $script:Conf["N8N_PORT"]
  Wait-Url "http://localhost:$port/healthz" "n8n" 240
  Ok "Stack prête."
  Write-Host ""
  Write-Host "  n8n        : http://localhost:$port   (créez le compte propriétaire au premier accès)"
  Write-Host "  Modèle     : $($script:Conf['LOCALAI_MODEL'])"
  Write-Host "  Test rapide: scripts\localai.ps1 test"
  Write-Host ""
}

function Invoke-Test {
  Read-Env
  $url = "http://localhost:$($script:Conf['N8N_PORT'])/webhook/synthese"
  Info "Appel de $url (sur CPU, comptez 10 à 60 s, plus au premier appel)..."
  $corps = @{
    format = "puces"
    texte  = "La direction lance un POC d'IA souveraine fonctionnant entièrement en local. Les modèles tournent sur les postes du bureau grâce à Ollama, et les automatisations sont construites dans n8n. En cas de coupure d'Internet, les usages vitaux comme la synthèse de documents et la recherche documentaire doivent continuer à fonctionner. Le pilote durera trois mois avec une vingtaine d'utilisateurs."
  } | ConvertTo-Json
  $chrono = [System.Diagnostics.Stopwatch]::StartNew()
  try {
    $rep = Invoke-RestMethod -Method Post -Uri $url -ContentType "application/json; charset=utf-8" `
      -Body ([System.Text.Encoding]::UTF8.GetBytes($corps)) -TimeoutSec 600
  } catch {
    Fail "Le workflow n'a pas répondu ($($_.Exception.Message)). Vérifiez qu'il est actif dans n8n et que le modèle est téléchargé."
  }
  $chrono.Stop()
  $rep | ConvertTo-Json -Depth 5 | Write-Host
  Ok ("Réponse reçue en {0:N0} s." -f $chrono.Elapsed.TotalSeconds)
}

function Invoke-Reimport {
  Read-Env
  Warn "Les workflows importés vont être écrasés par ceux du dépôt."
  $env:LOCALAI_FORCE_IMPORT = "1"
  Invoke-Docker compose run --rm n8n-import
  Remove-Item Env:LOCALAI_FORCE_IMPORT
  Invoke-Docker compose restart n8n
  Ok "Réimport terminé."
}

function Invoke-Bundle {
  Test-Docker
  Read-Env
  $dossier = Join-Path "bundle" ("localai-" + (Get-Date -Format "yyyyMMdd-HHmm"))
  New-Item -ItemType Directory -Force -Path $dossier | Out-Null
  $dossierAbs = (Resolve-Path $dossier).Path
  $images = @("n8nio/n8n:$($script:Conf['N8N_VERSION'])")
  if (Test-OllamaConteneur) { $images += "ollama/ollama:$($script:Conf['OLLAMA_VERSION'])" }
  Info "Export des images : $($images -join ', ')"
  Invoke-Docker save -o (Join-Path $dossier "images.tar") @images
  $fichiers = @("images.tar", "depot.tgz")
  if (Test-OllamaConteneur) {
    Info "Export des modèles (volume $VolumeModeles)..."
    Invoke-Docker run --rm -v "${VolumeModeles}:/data:ro" -v "${dossierAbs}:/out" `
      "ollama/ollama:$($script:Conf['OLLAMA_VERSION'])" tar czf /out/ollama-modeles.tgz -C /data .
    $fichiers += "ollama-modeles.tgz"
  } else {
    Warn "Ollama natif : exportez vos modèles depuis %USERPROFILE%\.ollama\models manuellement."
  }
  Info "Copie de la configuration du dépôt..."
  & tar -czf (Join-Path $dossier "depot.tgz") --exclude=./bundle --exclude=./.git --exclude=./.env .
  if ($LASTEXITCODE -ne 0) { Fail "Échec de l'archivage du dépôt (tar est inclus dans Windows 10 1803+)." }
  $lignes = foreach ($f in $fichiers) {
    $h = (Get-FileHash -Algorithm SHA256 (Join-Path $dossier $f)).Hash.ToLower()
    "$h  $f"
  }
  $lignes | Set-Content -Encoding ASCII (Join-Path $dossier "SHA256SUMS")
  Ok "Bundle prêt : $dossier"
  Info "Copiez ce dossier sur la machine cible (clé USB chiffrée), puis : scripts\localai.ps1 restore <dossier>"
}

function Invoke-Restore($dossier) {
  if (-not $dossier -or -not (Test-Path $dossier -PathType Container)) {
    Fail "Usage : scripts\localai.ps1 restore <dossier-du-bundle>"
  }
  Test-Docker
  $dossierAbs = (Resolve-Path $dossier).Path
  Info "Vérification des empreintes..."
  foreach ($ligne in Get-Content (Join-Path $dossierAbs "SHA256SUMS")) {
    if ($ligne -match '^([0-9a-f]{64})\s+\*?(.+)$') {
      $attendu = $Matches[1]; $f = $Matches[2]
      $reel = (Get-FileHash -Algorithm SHA256 (Join-Path $dossierAbs $f)).Hash.ToLower()
      if ($reel -ne $attendu) { Fail "Empreinte invalide pour $f : bundle corrompu ou modifié, restauration refusée." }
      Ok "OK  $f"
    }
  }
  Info "Chargement des images..."
  Invoke-Docker load -i (Join-Path $dossierAbs "images.tar")
  Initialize-Env
  Read-Env
  if (Test-Path (Join-Path $dossierAbs "ollama-modeles.tgz")) {
    Info "Restauration des modèles dans le volume $VolumeModeles..."
    Invoke-Docker volume create $VolumeModeles | Out-Null
    Invoke-Docker run --rm -v "${VolumeModeles}:/data" -v "${dossierAbs}:/in:ro" `
      "ollama/ollama:$($script:Conf['OLLAMA_VERSION'])" tar xzf /in/ollama-modeles.tgz -C /data
  }
  Invoke-Install -Offline
}

switch ($Commande.ToLower()) {
  "install"  { Invoke-Install -Offline:($Reste -contains "--offline") }
  "start"    { Test-Docker; Read-Env; Invoke-Docker compose up -d; Ok "Démarrée : http://localhost:$($script:Conf['N8N_PORT'])" }
  "stop"     { Test-Docker; Invoke-Docker compose stop; Ok "Arrêtée." }
  "status"   {
    Test-Docker; Read-Env; Invoke-Docker compose ps
    if (Test-OllamaConteneur) {
      Info "Modèles installés :"; & docker compose exec -T ollama ollama list
      Info "Modèles chargés en mémoire :"; & docker compose exec -T ollama ollama ps
    }
  }
  "logs"     { & docker compose logs -f --tail=100 @Reste }
  "pull"     { Test-Docker; Invoke-Pull ($Reste | Select-Object -First 1) }
  "test"     { Invoke-Test }
  "reimport" { Test-Docker; Invoke-Reimport }
  "bundle"   { Invoke-Bundle }
  "restore"  { Invoke-Restore ($Reste | Select-Object -First 1) }
  default    { Show-Usage }
}
