[CmdletBinding()]
param([switch]$Build, [switch]$Resend)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$state = Join-Path $root '.preview'
$backend = Join-Path $root 'backend'
$front = Join-Path $root 'frontend'
$python = Join-Path $backend '.venv/Scripts/python.exe'
$inbox = [IO.Path]::GetFullPath((Join-Path $state 'mailpit/mailpit.exe'))
New-Item -ItemType Directory -Force -Path $state | Out-Null

if (!(Test-Path $python)) {
    python -m venv (Join-Path $backend '.venv')
    if ($LASTEXITCODE) { throw 'Python environment creation failed' }
    & $python -m pip install -e "${backend}[dev]"
    if ($LASTEXITCODE) { throw 'Backend dependencies failed to install' }
}
if ($Build -or !(Test-Path (Join-Path $front 'out/index.html'))) {
    Push-Location $front
    try {
        if (!(Test-Path node_modules/.bin/next.cmd)) {
            npm.cmd ci
            if ($LASTEXITCODE) { throw 'Frontend dependencies failed to install' }
        }
        npm.cmd run build
        if ($LASTEXITCODE) { throw 'Frontend build failed' }
    } finally { Pop-Location }
}
if (!$Resend -and !(Test-Path $inbox)) {
    $zip = Join-Path $state 'mailpit.zip'
    curl.exe -fLsS --retry 3 'https://github.com/axllent/mailpit/releases/download/v1.34.1/mailpit-windows-amd64.zip' -o $zip
    if ($LASTEXITCODE -or (Get-FileHash $zip).Hash -ne '6A562CB4D37D5806FA024E0614DE7513E0B132934D47BD9B249BED1FF31ECED3') { throw 'Mailpit download verification failed' }
    Expand-Archive -LiteralPath $zip -DestinationPath (Split-Path $inbox -Parent) -Force
}
$site = 'http://127.0.0.1:18100'
$apiListener = Get-NetTCPConnection -State Listen -LocalPort 18100 -ErrorAction SilentlyContinue
if ($apiListener) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing "$site/preview-status"
        $preview = [Text.Encoding]::UTF8.GetString($response.RawContentStream.ToArray()) | ConvertFrom-Json
    } catch { $preview = $null }
    if ($preview.project -eq $root -and $preview.mail -eq $(if ($Resend) { 'smtp' } else { 'mailpit' })) {
        Write-Output "LIS Frontier  $site"
        if (!$Resend) { Write-Output 'Mailpit       http://127.0.0.1:18025' }
        return
    }
    throw 'Port 18100 is in use. Stop the existing preview before changing mail settings.'
}

function Start-PreviewService($program, $arguments, $label, $directory) {
    $process = Start-Process -FilePath $program -ArgumentList $arguments -WorkingDirectory $directory -PassThru -WindowStyle Hidden -RedirectStandardOutput (Join-Path $state "$label.out.log") -RedirectStandardError (Join-Path $state "$label.err.log")
    return $process
}

$env:DATABASE_URL = 'sqlite:///' + (Join-Path $state 'library.db').Replace('\','/')
$env:PUBLIC_SITE_URL = $site
$env:APP_ENV = 'development'
$secret = Join-Path $state 'code.key'
if (!(Test-Path $secret)) { & $python -c 'import secrets; print(secrets.token_urlsafe(48))' | Set-Content -Encoding ascii $secret }
$env:AUTH_CODE_SECRET = (Get-Content -Raw -LiteralPath $secret).Trim()
if (!$Resend) {
    $env:SMTP_HOST = '127.0.0.1'
    $env:SMTP_PORT = '11025'
    $env:SMTP_STARTTLS = 'false'
    $env:SMTP_USER = ''
    $env:SMTP_PASSWORD = ''
    $env:MAIL_FROM = 'LIS Frontier <preview@localhost>'
} else {
    $env:SMTP_HOST = 'smtp.resend.com'
    $env:SMTP_PORT = '587'
    $env:SMTP_STARTTLS = 'true'
    $env:SMTP_USER = 'resend'
    & $python -c 'from app.config import get_settings; s=get_settings(); assert s.smtp_password and s.mail_from'
    if ($LASTEXITCODE) { throw 'Set SMTP_PASSWORD and MAIL_FROM in .env before starting with -Resend' }
}
Push-Location $backend
try {
    & $python -m alembic upgrade head
    if ($LASTEXITCODE) { throw 'Database migration failed' }
} finally { Pop-Location }

if (!$Resend) {
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 11025,18025 -ErrorAction SilentlyContinue)
    if ($listeners.Count) {
        $other = @($listeners | Where-Object { (Get-Process -Id $_.OwningProcess).Path -ne $inbox -or $_.LocalAddress -ne '127.0.0.1' })
        if ($listeners.Count -ne 2 -or $other.Count) { throw 'Mailpit ports are already in use' }
    } else {
        $mail = Start-PreviewService $inbox @('--listen','127.0.0.1:18025','--smtp','127.0.0.1:11025') 'mailpit' $state
        Start-Sleep -Milliseconds 400
        if ($mail.HasExited) { throw 'Mailpit failed to start; see .preview/mailpit.err.log' }
    }
}
$server = Start-PreviewService $python @('-m','uvicorn','local_preview:app','--app-dir',('"'+$PSScriptRoot+'"'),'--host','127.0.0.1','--port','18100') 'site' $backend
foreach ($attempt in 1..30) {
    Start-Sleep -Milliseconds 500
    if ($server.HasExited) { throw 'Preview failed to start; see .preview/site.err.log' }
    try {
        if ((Invoke-RestMethod "$site/api/v1/health").status -eq 'ok') {
            Write-Output "LIS Frontier  $site"
            if (!$Resend) { Write-Output 'Mailpit       http://127.0.0.1:18025' }
            return
        }
    } catch { }
}
throw 'Preview did not become ready; see .preview/site.err.log'
