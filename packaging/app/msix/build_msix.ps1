# Build Store MSIX package for FocusDesk on Windows (Windows PowerShell 5.1, ASCII only).
# Run after build_windows.ps1 has produced ra\dist\FocusDesk:
#   powershell -ExecutionPolicy Bypass -File msix\build_msix.ps1
#   powershell -ExecutionPolicy Bypass -File msix\build_msix.ps1 -Test
param([switch]$Test)

$ErrorActionPreference = "Stop"

$MsixDir = $PSScriptRoot
$AppDir = Split-Path -Parent $MsixDir
$RaDir = Join-Path $AppDir "ra"
$DistDir = Join-Path $RaDir "dist\FocusDesk"
$StageDir = Join-Path $RaDir "msix"
$ManifestSrc = Join-Path $MsixDir "AppxManifest.xml"
$AssetsSrc = Join-Path $MsixDir "Assets"

function Invoke-Tool([string]$Exe, [string[]]$ToolArgs) {
    & $Exe @ToolArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $Exe $($ToolArgs -join ' ')"
    }
}

function Find-SdkToolDir {
    $roots = @(
        "${env:ProgramFiles(x86)}\Windows Kits\10\bin",
        "$env:ProgramFiles\Windows Kits\10\bin"
    ) | Where-Object { $_ -and (Test-Path $_) }

    $candidates = @()
    foreach ($root in $roots) {
        Get-ChildItem -Path $root -Directory | Where-Object { $_.Name -match '^\d+\.\d+\.\d+\.\d+$' } | ForEach-Object {
            $x64 = Join-Path $_.FullName "x64"
            if ((Test-Path (Join-Path $x64 "makepri.exe")) -and
                (Test-Path (Join-Path $x64 "makeappx.exe")) -and
                (Test-Path (Join-Path $x64 "signtool.exe"))) {
                $candidates += [pscustomobject]@{ Ver = [version]$_.Name; Dir = $x64 }
            }
        }
    }
    $best = $candidates | Sort-Object Ver -Descending | Select-Object -First 1
    if (-not $best) {
        throw "Windows 10 SDK x64 tools (makepri.exe, makeappx.exe, signtool.exe) not found."
    }
    return $best.Dir
}

if (-not (Test-Path $DistDir)) {
    throw "Missing build folder: $DistDir. Run build_windows.ps1 first."
}
if (-not (Test-Path (Join-Path $DistDir "FocusDesk.exe"))) {
    throw "Missing FocusDesk.exe in $DistDir."
}

$SdkDir = Find-SdkToolDir
$MakePri = Join-Path $SdkDir "makepri.exe"
$MakeAppx = Join-Path $SdkDir "makeappx.exe"
$SignTool = Join-Path $SdkDir "signtool.exe"

[xml]$ManifestXml = Get-Content -Path $ManifestSrc -Encoding UTF8
$Version = $ManifestXml.Package.Identity.Version
$Publisher = $ManifestXml.Package.Identity.Publisher

if (Test-Path $StageDir) {
    Remove-Item -Path $StageDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null
Copy-Item -Path (Join-Path $DistDir "*") -Destination $StageDir -Recurse -Force

$Forbidden = Get-ChildItem -Path $StageDir -Recurse -File -Filter "MicrosoftEdgeWebview2Setup.exe"
if ($Forbidden) {
    throw "MicrosoftEdgeWebview2Setup.exe must not be in the MSIX package."
}

# python-docx also ships its template unpacked, unused. Its [Content_Types].xml is a name MSIX keeps for itself.
$Unpacked = Join-Path $StageDir "_internal\docx\templates\default-docx-template"
if (Test-Path $Unpacked) { Remove-Item -Path $Unpacked -Recurse -Force }

Copy-Item -Path $ManifestSrc -Destination (Join-Path $StageDir "AppxManifest.xml") -Force
Copy-Item -Path $AssetsSrc -Destination (Join-Path $StageDir "Assets") -Recurse -Force

$PriConfig = Join-Path $RaDir "priconfig.xml"
$PriOut = Join-Path $StageDir "resources.pri"
Invoke-Tool $MakePri @("createconfig", "/cf", $PriConfig, "/dq", "vi-VN", "/o")
Invoke-Tool $MakePri @("new", "/pr", $StageDir, "/cf", $PriConfig, "/mn", (Join-Path $StageDir "AppxManifest.xml"), "/of", $PriOut, "/o")
if (Test-Path $PriConfig) {
    Remove-Item -Path $PriConfig -Force
}

$UnsignedMsix = Join-Path $RaDir "FocusDesk-$Version-x64.msix"
Invoke-Tool $MakeAppx @("pack", "/d", $StageDir, "/p", $UnsignedMsix, "/o")
Write-Host "Store MSIX (unsigned): $UnsignedMsix"

if ($Test) {
    $TestMsix = Join-Path $RaDir "FocusDesk-$Version-x64-test.msix"
    $TestCer = Join-Path $RaDir "FocusDesk-$Version-x64-test.cer"
    Copy-Item -Path $UnsignedMsix -Destination $TestMsix -Force

    $Cert = $null
    try {
        $Cert = New-SelfSignedCertificate `
            -Type Custom `
            -KeyUsage DigitalSignature `
            -Subject $Publisher `
            -FriendlyName "FocusDesk MSIX Test" `
            -CertStoreLocation "Cert:\CurrentUser\My" `
            -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}") `
            -NotAfter (Get-Date).AddDays(2)

        Export-Certificate -Cert $Cert -FilePath $TestCer -Type CERT | Out-Null
        Invoke-Tool $SignTool @("sign", "/fd", "SHA256", "/sha1", $Cert.Thumbprint, "/s", "My", $TestMsix)
        Write-Host "Test MSIX (signed): $TestMsix"
        Write-Host "Test certificate: $TestCer"
    }
    finally {
        if ($Cert -and $Cert.Thumbprint) {
            $CertPath = "Cert:\CurrentUser\My\$($Cert.Thumbprint)"
            if (Test-Path $CertPath) {
                Remove-Item -Path $CertPath -DeleteKey
            }
        }
    }
}
