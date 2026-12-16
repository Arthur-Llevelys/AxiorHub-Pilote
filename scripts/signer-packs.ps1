<#
.SYNOPSIS
  Signe les packs de droit (archives ZIP) et leur catalogue avant de les publier (5.6.122, lot CJ2).

.DESCRIPTION
  Même clé et même format que les versions d'AxiorHub (scripts\signer-version.ps1) : signature SSHSIG d'OpenSSH, espace de noms
  axiorhub-release, clé privée restée sur ce poste. Le dossier contient packs-catalogue.json et les archives qu'il liste
  (axiorhub-<CODE>-v<N>.zip).

  Avant de signer, le dossier est contrôlé comme le fera le serveur, sans réseau : python scripts\banc-packs.py --distribution <dossier>
  (catalogue au format axiorhub-packs-1, chaque archive présente avec l'empreinte du catalogue, pack valide et complet, version conforme
  au registre de routage, aucune donnée personnelle ni terme de la liste personnelle .privacy-denylist). Le moindre écart arrête tout :
  rien n'est signé.

  Produit, à côté de chaque archive et du catalogue, sa signature « <fichier>.sig », vérifiée aussitôt avec la clé publique.

  Publication (à la main, seulement après l'accord de l'avocat et la relecture du pack par un praticien du droit concerné) : sur la page
  des versions du dépôt AxiorHub-Pilote, version d'étiquette « packs-de-droit », déposer le catalogue, les archives et toutes les
  signatures. Augmenter « revision » du catalogue à chaque publication : un catalogue plus ancien est refusé par les cabinets.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\signer-packs.ps1 -Dossier C:\packs
#>
param(
    [Parameter(Mandatory = $true)][string]$Dossier,
    [string]$Cle = (Join-Path $env:USERPROFILE '.ssh\axiorhub_release')
)
$ErrorActionPreference = 'Stop'
if (-not (Test-Path $Dossier)) { throw "Dossier introuvable : $Dossier" }
if (-not (Test-Path $Cle)) { throw "Clé privée introuvable : $Cle" }
if (-not (Test-Path "$Cle.pub")) { throw "Clé publique introuvable : $Cle.pub" }
$catalogue = Join-Path $Dossier 'packs-catalogue.json'
if (-not (Test-Path $catalogue)) { throw "Catalogue introuvable : $catalogue" }

# Contrôle préalable (aucun réseau) : le banc s'arrête au premier écart et rien n'est signé.
& python (Join-Path $PSScriptRoot 'banc-packs.py') --distribution $Dossier
if ($LASTEXITCODE -ne 0) { throw "Contrôle des packs en échec : rien n'est signé." }

$data = Get-Content $catalogue -Raw -Encoding UTF8 | ConvertFrom-Json
$noms = @($data.packs | ForEach-Object { $_.fichier }) + @('packs-catalogue.json')
$signataires = Join-Path $env:TEMP "axiorhub-signataires-$PID"
$publique = (Get-Content "$Cle.pub" -Raw).Trim().Split(' ')
Set-Content -Path $signataires -Value ('axiorhub-pilote namespaces="axiorhub-release" ' + $publique[0] + ' ' + $publique[1]) -Encoding ascii
$faits = 0
try {
    foreach ($nom in $noms) {
        $f = Join-Path $Dossier $nom
        if (Test-Path "$f.sig") { Remove-Item "$f.sig" }
        & ssh-keygen -Y sign -f $Cle -n axiorhub-release $f
        if ($LASTEXITCODE -ne 0) { throw "Signature refusée : $nom" }
        cmd /d /c "ssh-keygen -Y verify -f `"$signataires`" -I axiorhub-pilote -n axiorhub-release -s `"$f.sig`" < `"$f`""
        if ($LASTEXITCODE -ne 0) { throw "Vérification échouée : $nom" }
        Write-Host "signé et vérifié : $nom.sig"
        $faits++
    }
} finally {
    Remove-Item $signataires -ErrorAction SilentlyContinue
}
Write-Host "$faits signature(s), révision du catalogue $($data.revision). Publication seulement après accord : version « packs-de-droit » du dépôt."
