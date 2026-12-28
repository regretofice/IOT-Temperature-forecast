param()

# Generate a local course-demo CA, server certificate, Mosquitto password file,
# and least-privilege ACL for MQTTS on port 8883.
# Requires either openssl in PATH or WSL Ubuntu (openssl), plus Mosquitto's
# mosquitto_passwd.exe. No administrator rights are required for localhost mode.

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$certDir = Join-Path $root 'config\certs'
New-Item -ItemType Directory -Force -Path $certDir | Out-Null

function Convert-ToWslPath([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    $drive = $full.Substring(0, 1).ToLowerInvariant()
    return "/mnt/$drive/" + ($full.Substring(3).Replace('\', '/'))
}

$openssl = Get-Command openssl -ErrorAction SilentlyContinue
$wsl = Get-Command wsl -ErrorAction SilentlyContinue
if (-not $openssl -and -not $wsl) {
    throw 'openssl or WSL Ubuntu is required to generate certificates.'
}

function Invoke-Ossl([string[]]$Arguments) {
    if ($openssl) {
        & $openssl.Source @Arguments
        if ($LASTEXITCODE -ne 0) { throw "openssl failed with exit code $LASTEXITCODE" }
        return
    }
    $mapped = @()
    foreach ($item in $Arguments) {
        if ($item -match '^[A-Za-z]:\\') {
            $mapped += Convert-ToWslPath $item
        } else {
            $mapped += $item
        }
    }
    & wsl -d Ubuntu -u root -- openssl @mapped
    if ($LASTEXITCODE -ne 0) { throw "WSL openssl failed with exit code $LASTEXITCODE" }
}

$caKey = Join-Path $certDir 'ca.key'
$caCert = Join-Path $certDir 'ca.crt'
$serverKey = Join-Path $certDir 'server.key'
$serverCsr = Join-Path $certDir 'server.csr'
$serverCert = Join-Path $certDir 'server.crt'
$serverExt = Join-Path $certDir 'server.ext'

if (-not (Test-Path -LiteralPath $caCert) -or -not (Test-Path -LiteralPath $caKey)) {
    Write-Host 'Generating CA certificate...'
    Invoke-Ossl @(
        'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
        '-keyout', $caKey, '-out', $caCert, '-days', '3650',
        '-subj', '/CN=IoT Course Demo CA',
        '-addext', 'basicConstraints=critical,CA:TRUE',
        '-addext', 'keyUsage=critical,keyCertSign,cRLSign'
    )
} else {
    Write-Host 'CA certificate already exists.'
}

if (-not (Test-Path -LiteralPath $serverCert) -or -not (Test-Path -LiteralPath $serverKey)) {
    Write-Host 'Generating server certificate...'
    Invoke-Ossl @(
        'req', '-newkey', 'rsa:2048', '-nodes',
        '-keyout', $serverKey, '-out', $serverCsr,
        '-subj', '/CN=iot-broker'
    )
    $san = @('DNS:localhost', 'IP:127.0.0.1')
    $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.AddressState -eq 'Preferred' } |
        Select-Object -ExpandProperty IPAddress -Unique)
    foreach ($ip in $ips) { $san += "IP:$ip" }
    @(
        "subjectAltName=$($san -join ',')",
        'extendedKeyUsage=serverAuth',
        'keyUsage=digitalSignature,keyEncipherment'
    ) | Set-Content -LiteralPath $serverExt -Encoding ASCII
    Invoke-Ossl @(
        'x509', '-req', '-in', $serverCsr,
        '-CA', $caCert, '-CAkey', $caKey, '-CAcreateserial',
        '-out', $serverCert, '-days', '825', '-extfile', $serverExt
    )
} else {
    Write-Host 'Server certificate already exists.'
}

$mp = Join-Path $env:ProgramFiles 'mosquitto\mosquitto_passwd.exe'
if (-not (Test-Path -LiteralPath $mp)) {
    throw "mosquitto_passwd.exe not found: $mp"
}
$passwd = Join-Path $certDir 'passwd'
if (Test-Path -LiteralPath $passwd) { Remove-Item -LiteralPath $passwd -Force }
& $mp -b -c $passwd iot_publisher 'IotPub#2026'
if ($LASTEXITCODE -ne 0) { throw 'Failed to create publisher password entry.' }
& $mp -b $passwd iot_subscriber 'IotSub#2026'
if ($LASTEXITCODE -ne 0) { throw 'Failed to create subscriber password entry.' }
& $mp -b $passwd iot_analyst 'IotAna#2026'
if ($LASTEXITCODE -ne 0) { throw 'Failed to create analyst password entry.' }

$acl = @"
# Least-privilege MQTT ACL for the course demo.
# Publisher can only write telemetry topics; subscriber/analyst can only read.
user iot_publisher
topic write iot/+/+/+

user iot_subscriber
topic read iot/+/+/+

user iot_analyst
topic read iot/+/+/+
"@
Set-Content -LiteralPath (Join-Path $certDir 'aclfile') -Value $acl -Encoding ASCII

Write-Host ''
Write-Host 'TLS material created under config\certs:'
Write-Host '  ca.crt, server.crt, server.key, passwd, aclfile'
Write-Host 'Demo accounts:'
Write-Host '  iot_publisher  / IotPub#2026'
Write-Host '  iot_subscriber / IotSub#2026'
Write-Host '  iot_analyst    / IotAna#2026'
Write-Host ''
Write-Host 'Start the secure broker from the repository root:'
Write-Host '  "C:\Program Files\mosquitto\mosquitto.exe" -c config\mosquitto.secure.conf'
Write-Host 'Then start the three pages with IOT_TLS_ENABLED=1 and port 8883 (or fill the sidebar).'
