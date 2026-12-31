# Dong goi FocusDesk tren Windows. Chay trong thu muc nay:
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1
# Can: Python 3.13 ban 64-bit (python.org), Inno Setup (jrsoftware.org) neu muon ra file cai.
# File nay viet khong dau vi PowerShell 5.1 doc sai tieng Viet neu file thieu BOM.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# Moi lan build ghi de vao thu muc ra. Ket qua tung buoc nam trong ra\ket_qua.txt de gui lai.
New-Item -ItemType Directory -Force "ra" | Out-Null
$KetQua = Join-Path $PSScriptRoot "ra\ket_qua.txt"
Set-Content -Encoding UTF8 $KetQua "FocusDesk build thu, $(Get-Date -Format s), $([Environment]::OSVersion.VersionString), PowerShell $($PSVersionTable.PSVersion)"
function Ghi([string]$Dong) { Write-Host $Dong; Add-Content -Encoding UTF8 $KetQua $Dong }
trap { Ghi "LOI: $_"; Write-Host "Gui lai file: $KetQua"; exit 1 }
$Trong = (Get-PSDrive -Name (Get-Location).Drive.Name).Free
if ($null -ne $Trong -and $Trong -lt 3GB) { throw "O dia con duoi 3 GB, hay don bot roi chay lai." }

function Chay([string]$Exe, [string[]]$ThamSo) {
    & $Exe @ThamSo
    if ($LASTEXITCODE -ne 0) { throw "Loi (ma $LASTEXITCODE) khi chay: $Exe $ThamSo" }     # lenh ngoai loi thi PowerShell khong tu dung
}

$Py = ".venv\Scripts\python.exe"
if (-not (Test-Path $Py)) { Chay "py" @("-3.13", "-m", "venv", ".venv") }
Ghi "Python: $(& $Py -c 'import sys; print(sys.version)')"
Chay $Py @("-m", "pip", "install", "--quiet", "-r", "requirements-build.txt")
Chay $Py @("-m", "PyInstaller", "--noconfirm", "--distpath", "ra\dist", "--workpath", "ra\build", "focusdesk.spec")
Ghi "Build dat."

# Giay phep cua moi thu vien trong goi, man Gioi thieu doc
Chay $Py @("giay_phep.py", "ra\dist\FocusDesk")

# Khong duoc co .env, database, .git, test, thu vien AI trong goi
Chay $Py @("kiem_goi.py", "ra\dist\FocusDesk")
Ghi "Kiem goi dat."

# App khong co console nen phai dung Start-Process -Wait, goi thang thi PowerShell khong cho va khong lay duoc ma thoat
$env:FOCUSDESK_DATA = Join-Path $env:TEMP "focusdesk-self-test"
$p = Start-Process -FilePath "ra\dist\FocusDesk\FocusDesk.exe" -ArgumentList "--self-test" -Wait -PassThru
$Log = Join-Path $env:FOCUSDESK_DATA "logs\focusdesk.log"
Remove-Item Env:FOCUSDESK_DATA
if ($p.ExitCode -ne 0) { if (Test-Path $Log) { Get-Content $Log -Encoding UTF8 -Tail 40 | Tee-Object -Variable Cuoi | Write-Host; Add-Content -Encoding UTF8 $KetQua $Cuoi }; throw "Self-test khong dat (ma $($p.ExitCode))" }
Ghi "Self-test dat."

$Iscc = @("$env:ProgramFiles\Inno Setup 7", "${env:ProgramFiles(x86)}\Inno Setup 7", "$env:LOCALAPPDATA\Programs\Inno Setup 7",
          "$env:ProgramFiles\Inno Setup 6", "${env:ProgramFiles(x86)}\Inno Setup 6", "$env:LOCALAPPDATA\Programs\Inno Setup 6") |
        ForEach-Object { Join-Path $_ "ISCC.exe" } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { Ghi "Chua cai Inno Setup nen chua co file cai. Mo thu ra\dist\FocusDesk\FocusDesk.exe truoc."; exit 0 }
Chay $Iscc @("focusdesk.iss")
Get-ChildItem "ra\FocusDesk-Setup-*.exe" | ForEach-Object { Ghi "File cai: $($_.Name), $([math]::Round($_.Length / 1MB)) MB" }
