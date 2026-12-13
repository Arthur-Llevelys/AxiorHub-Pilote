<#
.SYNOPSIS
  Signe le catalogue des versions d'Open WebUI essayées avec AxiorHub (openwebui-versions.json) avant de le publier (5.6.121, lot OW7).

.DESCRIPTION
  Même clé et même format que les versions d'AxiorHub (scripts\signer-version.ps1) : signature SSHSIG d'OpenSSH, espace de noms
  axiorhub-release, clé privée restée sur ce poste. Avant de signer, le fichier est contrôlé comme le fera le serveur : dépôt officiel
  ghcr.io/open-webui/open-webui, « revision » entière (à augmenter à chaque publication : un catalogue plus ancien est refusé), chaque
  version au format X.Y.Z avec son empreinte sha256:… relevée sur le registre (jamais devinée). La signature est vérifiée aussitôt.

  Publication (à la main, après un essai réel réussi sur un serveur d'essai) : sur la page des versions du dépôt AxiorHub-Pilote, version
  d'étiquette « openwebui-catalogue », déposer openwebui-versions.json et openwebui-versions.json.sig (remplacer les précédents).
  Le serveur les lit une fois par semaine (Paramètres › Open WebUI, « Vérifier maintenant » pour tout de suite), revérifie la signature
  et chaque empreinte, et seulement alors propose la version au bouton « Mettre à jour ».

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\signer-catalogue-openwebui.ps1 -Catalogue C:\livraison\openwebui-versions.json
#>
param(
    [Parameter(Mandatory = $true)][string]$Catalogue,
    [string]$Cle = (Join-Path $env:USERPROFILE '.ssh\axiorhub_release')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Catalogue)) { throw "Catalogue introuvable : $Catalogue" }
if (-not (Test-Path $Cle)) { throw "Clé privée introuvable : $Cle" }
if (-not (Test-Path "$Cle.pub")) { throw "Clé publique introuvable : $Cle.pub" }
$data = Get-Content $Catalogue -Raw -Encoding UTF8 | ConvertFrom-Json
if ($data.depot -ne 'ghcr.io/open-webui/open-webui') { throw "Dépôt refusé : $($data.depot)" }
if (-not ($data.revision -is [int] -or $data.revision -is [long]) -or $data.revision -lt 1) { throw "« revision » entière et positive requise" }
$vues = @{}
foreach ($v in $data.versions) {
    if ($v.version -notmatch '^\d{1,3}\.\d{1,3}\.\d{1,3}$') { throw "Version invalide : $($v.version)" }
    if ($v.empreinte -cnotmatch '^sha256:[0-9a-f]{64}$') { throw "Empreinte invalide pour $($v.version)" }
    if ($vues.ContainsKey($v.version)) { throw "Version en double : $($v.version)" }
    $vues[$v.version] = $true
}
if ($vues.Count -eq 0) { throw "Aucune version dans le catalogue" }
$signataires = Join-Path $env:TEMP "axiorhub-signataires-$PID"
$publique = (Get-Content "$Cle.pub" -Raw).Trim().Split(' ')
Set-Content -Path $signataires -Value ('axiorhub-pilote namespaces="axiorhub-release" ' + $publique[0] + ' ' + $publique[1]) -Encoding ascii
try {
    if (Test-Path "$Catalogue.sig") { Remove-Item "$Catalogue.sig" }
    & ssh-keygen -Y sign -f $Cle -n axiorhub-release $Catalogue
    if ($LASTEXITCODE -ne 0) { throw "Signature refusée" }
    cmd /d /c "ssh-keygen -Y verify -f `"$signataires`" -I axiorhub-pilote -n axiorhub-release -s `"$Catalogue.sig`" < `"$Catalogue`""
    if ($LASTEXITCODE -ne 0) { throw "Vérification échouée" }
} finally {
    Remove-Item $signataires -ErrorAction SilentlyContinue
}
Write-Host "Catalogue signé et vérifié (révision $($data.revision), $($vues.Count) version(s)) : $Catalogue.sig"
Write-Host "Déposer openwebui-versions.json et openwebui-versions.json.sig sur la page des versions, étiquette « openwebui-catalogue »."
