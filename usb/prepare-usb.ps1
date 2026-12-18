# Turns an Ubuntu Server USB stick (already written with Rufus) into a hands-free Homebox installer.
# Run in PowerShell on Windows:
#   cd $env:USERPROFILE\Downloads
#   irm https://raw.githubusercontent.com/apxbuild/homebox/main/usb/prepare-usb.ps1 -OutFile prepare-usb.ps1
#   powershell -ExecutionPolicy Bypass -File .\prepare-usb.ps1 -Drive E
# It adds autoinstall.yaml and a "homebox" folder (password, settings, Opawa Place, music) to the stick.
param(
  [Parameter(Mandatory = $true)][string]$Drive,
  [string]$World = "$env:USERPROFILE\Downloads\opawa-place-server.zip",
  [string]$Music = ""
)
$ErrorActionPreference = 'Stop'
$root = ($Drive.TrimEnd(':', '\')) + ':\'
if (-not (Test-Path (Join-Path $root 'casper'))) {
  throw "$root isn't an Ubuntu USB stick. Write Ubuntu Server 24.04 LTS to it with Rufus first (ISO image mode), then run this again."
}
$raw = 'https://raw.githubusercontent.com/apxbuild/homebox/main/usb'
$seed = Join-Path $root 'homebox'
New-Item -ItemType Directory -Force $seed | Out-Null
$utf8 = New-Object System.Text.UTF8Encoding $false

Write-Host "Adding the hands-free install settings..."
Invoke-WebRequest "$raw/autoinstall.yaml" -OutFile (Join-Path $root 'autoinstall.yaml') -UseBasicParsing

# Password for user "cam" on the box. Written to the stick only; the installer stores just a scrambled (hashed) copy.
while ($true) {
  $a = Read-Host 'Password for the homebox (user cam)' -AsSecureString
  $b = Read-Host 'Same password again' -AsSecureString
  $pa = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($a))
  $pb = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($b))
  if ($pa -ne $pb) { Write-Host "They didn't match, try again." -ForegroundColor Yellow; continue }
  if ($pa.Length -lt 8) { Write-Host "Use at least 8 characters." -ForegroundColor Yellow; continue }
  break
}
[IO.File]::WriteAllText((Join-Path $seed 'password.txt'), $pa, $utf8)
$pa = $null; $pb = $null

$secrets = Join-Path $seed 'secrets.env'
if (-not (Test-Path $secrets)) {
  Invoke-WebRequest "$raw/homebox/secrets.env.example" -OutFile $secrets -UseBasicParsing
}

$key = "$env:USERPROFILE\.ssh\id_ed25519.pub"
if (Test-Path $key) { Copy-Item $key (Join-Path $seed 'authorized_keys') -Force; Write-Host "Added your SSH key ($key)." }

if (Test-Path $World) { Write-Host "Copying Opawa Place ($World)..."; Copy-Item $World $seed -Force }
else { Write-Host "No Opawa Place zip at $World (use -World <path> to add it)." }

if ($Music -and (Test-Path $Music)) {
  Write-Host "Copying music from $Music (this can take a while)..."
  robocopy $Music (Join-Path $seed 'music') /E /NFL /NDL /NJH /NJS | Out-Null
}

Write-Host ""
Write-Host "Now fill in the settings you have (Tailscale key, Cloudflare, R2...). Blank ones are fine." -ForegroundColor Cyan
Start-Process notepad.exe $secrets -Wait
Write-Host ""
Write-Host "USB stick ready." -ForegroundColor Green
Write-Host "  1. Plug ethernet and the stick into the old PC, boot from the stick (F12/F11/Esc at power-on)."
Write-Host "  2. Answer 'yes' to 'Continue with autoinstall?'. That's the only question. It WIPES the PC's biggest disk."
Write-Host "  3. Leave it 20-45 minutes. The stick can come out once it reboots."
Write-Host "The stick now holds your password and keys in plain text: reformat it after the install."
