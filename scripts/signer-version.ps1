<#
.SYNOPSIS
  Signe les fichiers d'une version d'AxiorHub Pilote avant de les déposer sur la page des versions GitHub (5.6.61).

.DESCRIPTION
  Produit, à côté de chaque fichier, sa signature « <fichier>.sig » (format SSHSIG d'OpenSSH, espace de noms axiorhub-release) :
    axiorhub-mail-agent-<version>.tar.gz          (serveur Linux)
    AxiorHub-Pilote-Setup-<version>.exe           (Windows 11)
    axiorhub-pilote-poste_<version>_amd64.deb     (Ubuntu poste)
    axiorhub-pilote_<version>_all.deb             (paquet serveur, s'il est présent)
    AxiorHub-Pilote-<version>-macos-arm64.zip     (macOS Apple Silicon, 5.6.117, s'il est présent)
    AxiorHub-Pilote-<version>-macos-x86_64.zip    (macOS Intel, 5.6.117, s'il est présent)
    axiorhub-complement-word-<version>.zip        (complément Word, 5.6.126, s'il est présent)
    axiorhub-plugin-onlyoffice-<version>.plugin   (panneau ONLYOFFICE et Euro-Office, 5.6.126, s'il est présent)
  La clé privée reste sur ce poste ; ssh-keygen demande sa phrase de passe une fois par fichier (ou une seule fois si
  l'agent SSH de Windows la garde). Chaque signature est vérifiée aussitôt avec la clé publique.

  5.6.128 (décision D1) : avec -CertificatWindows (empreinte SHA-1 du certificat de signature de code d'une autorité, sur la
  carte ou dans le service de signature en ligne de l'autorité), l'installateur Windows reçoit D'ABORD sa signature de code
  (Authenticode, signtool, horodatée) : Windows affiche alors l'éditeur au lieu de « Éditeur inconnu ». Le code de la carte est
  demandé par la carte elle-même, jamais par ce script. Son .sha256 est ensuite refait, puis viennent les .sig comme avant
  (la signature SSHSIG porte donc sur l'installateur déjà signé). Un installateur déjà signé par ce certificat n'est pas resigné.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\signer-version.ps1 -Version 5.6.61 -Dossier C:\livraison
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\signer-version.ps1 -Version 5.6.128 -Dossier C:\livraison -CertificatWindows 0123ABCD…
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$Dossier,
    [string]$Cle = (Join-Path $env:USERPROFILE '.ssh\axiorhub_release'),
    [string]$CertificatWindows = $env:AXIORHUB_WIN_CERT_SHA1,
    [string]$Horodatage = $(if ($env:AXIORHUB_WIN_HORODATAGE) { $env:AXIORHUB_WIN_HORODATAGE } else { 'http://timestamp.digicert.com' }),
    [string]$Signtool = $env:AXIORHUB_SIGNTOOL
)
$ErrorActionPreference = 'Stop'
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Version invalide : $Version" }
if (-not (Test-Path $Cle)) { throw "Clé privée introuvable : $Cle" }
if (-not (Test-Path "$Cle.pub")) { throw "Clé publique introuvable : $Cle.pub" }

function Find-Signtool {
    if ($Signtool) { return $Signtool }
    $kits = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
    $trouve = Get-ChildItem -Path $kits -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\signtool\.exe$' } | Sort-Object FullName | Select-Object -Last 1
    if ($trouve) { return $trouve.FullName }
    throw "signtool.exe introuvable : installez le kit Windows (Windows SDK) ou indiquez -Signtool"
}

# 5.6.128 (D1) : signature de code de l'installateur Windows, avant les .sha256 et les .sig.
if ($CertificatWindows) {
    $empreinte = ($CertificatWindows -replace '\s', '').ToUpperInvariant()
    if ($empreinte -notmatch '^[0-9A-F]{40}$') { throw "Empreinte de certificat invalide (40 caractères hexadécimaux attendus)" }
    $setup = Join-Path $Dossier "AxiorHub-Pilote-Setup-$Version.exe"
    if (-not (Test-Path $setup)) { throw "Installateur Windows absent : $setup" }
    $actuelle = Get-AuthenticodeSignature -FilePath $setup
    if ($actuelle.Status -eq 'Valid' -and $actuelle.SignerCertificate.Thumbprint -eq $empreinte) {
        Write-Host "installateur déjà signé par ce certificat : signature de code conservée"
    } else {
        $outil = Find-Signtool
        & $outil sign /sha1 $empreinte /fd SHA256 /tr $Horodatage /td SHA256 $setup
        if ($LASTEXITCODE -ne 0) { throw "Signature de code refusée (carte absente, code refusé ou certificat introuvable)" }
        & $outil verify /pa $setup
        if ($LASTEXITCODE -ne 0) { throw "Signature de code non vérifiée : $setup" }
        Write-Host "signature de code faite et vérifiée : AxiorHub-Pilote-Setup-$Version.exe"
    }
    $somme = (Get-FileHash -Algorithm SHA256 -Path $setup).Hash.ToLowerInvariant()
    [System.IO.File]::WriteAllText("$setup.sha256", "$somme *AxiorHub-Pilote-Setup-$Version.exe`n", [System.Text.Encoding]::ASCII)
    Write-Host "empreinte refaite : AxiorHub-Pilote-Setup-$Version.exe.sha256"
}
$noms = @("axiorhub-mail-agent-$Version.tar.gz", "AxiorHub-Pilote-Setup-$Version.exe",
          "axiorhub-pilote-poste_$($Version)_amd64.deb", "axiorhub-pilote_$($Version)_all.deb",
          "AxiorHub-Pilote-$Version-macos-arm64.zip", "AxiorHub-Pilote-$Version-macos-x86_64.zip",
          "axiorhub-complement-word-$Version.zip", "axiorhub-plugin-onlyoffice-$Version.plugin")
$signataires = Join-Path $env:TEMP "axiorhub-signataires-$PID"
$publique = (Get-Content "$Cle.pub" -Raw).Trim().Split(' ')
Set-Content -Path $signataires -Value ('axiorhub-pilote namespaces="axiorhub-release" ' + $publique[0] + ' ' + $publique[1]) -Encoding ascii
$faits = 0
try {
    foreach ($nom in $noms) {
        $f = Join-Path $Dossier $nom
        if (-not (Test-Path $f)) { Write-Host "absent (ignoré) : $nom"; continue }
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
if ($faits -eq 0) { throw "Aucun fichier de la version $Version dans $Dossier" }
Write-Host "$faits signature(s). Déposer les fichiers .sig sur la page de la version v$Version, à côté des fichiers signés."
