param(
    [switch]$Restore,
    [switch]$Status
)

# Enable/restore a local-only Mosquitto installation for an isolated LAN demo.
# All output is ASCII so Windows PowerShell 5.1 is reliable regardless of code page.
$ErrorActionPreference = 'Stop'
$serviceName = 'mosquitto'
$ruleName = 'IoT MQTT Broker TCP 1883 (LocalSubnet)'
$confPath = Join-Path $env:ProgramFiles 'mosquitto\mosquitto.conf'
$backupPath = "$confPath.iot-backup"
$mosquittoExe = Join-Path (Split-Path -Parent $confPath) 'mosquitto.exe'
$markerBegin = '# IOT_COURSE_LAN_BEGIN'
$markerEnd = '# IOT_COURSE_LAN_END'

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Show-BrokerStatus {
    Write-Host ''
    Write-Host '=== IoT Broker status ==='
    $svc = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        Write-Host "Service '$serviceName': NOT INSTALLED" -ForegroundColor Red
        return
    }
    Write-Host ("Service: {0} / {1}" -f $svc.Name, $svc.Status)
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 1883 -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) {
        Write-Host 'Listening on TCP 1883: NONE' -ForegroundColor Red
    } else {
        $addresses = $listeners | ForEach-Object { $_.LocalAddress } | Sort-Object -Unique
        Write-Host ("Listening on TCP 1883: {0}" -f ($addresses -join ', '))
        if ($addresses -contains '0.0.0.0') {
            Write-Host 'LAN binding: OK (all IPv4 interfaces)' -ForegroundColor Green
        } else {
            Write-Host 'LAN binding: ONLY LOOPBACK. Run setup_broker_lan.cmd as administrator.' -ForegroundColor Yellow
        }
    }
    $rule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if ($null -eq $rule) {
        Write-Host 'Windows Firewall rule: not installed' -ForegroundColor Yellow
    } else {
        Write-Host ("Windows Firewall rule: {0} / {1}" -f $rule.Enabled, $rule.Action)
    }
    Write-Host 'IPv4 addresses on this computer (pick the one on the same LAN as classmates):'
    $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.AddressState -eq 'Preferred' } |
        Sort-Object InterfaceAlias)
    foreach ($ip in $ips) {
        Write-Host ("  {0}: {1}/{2}" -f $ip.InterfaceAlias, $ip.IPAddress, $ip.PrefixLength)
    }
    Write-Host ''
}

if ($Status) {
    Show-BrokerStatus
    exit 0
}

if (-not (Test-IsAdministrator)) {
    Write-Host 'ERROR: Administrator rights are required.' -ForegroundColor Red
    Write-Host 'Right-click setup_broker_lan.cmd (or restore_broker_local.cmd) and choose Run as administrator.'
    exit 1
}

if ($Restore) {
    $svc = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        Write-Host "ERROR: Mosquitto service '$serviceName' was not found." -ForegroundColor Red
        exit 1
    }
    if ($svc.Status -eq 'Running') {
        Stop-Service -Name $serviceName -Force
    }
    $rule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if ($null -ne $rule) {
        Remove-NetFirewallRule -DisplayName $ruleName
        Write-Host 'Firewall rule removed.'
    }
    if (Test-Path -LiteralPath $backupPath) {
        Copy-Item -LiteralPath $backupPath -Destination $confPath -Force
        Write-Host 'Original Mosquitto configuration restored.'
    } else {
        Write-Host 'Backup configuration was not found; leaving mosquitto.conf unchanged.' -ForegroundColor Yellow
    }
    Start-Service -Name $serviceName
    Start-Sleep -Seconds 2
    Show-BrokerStatus
    Write-Host 'Restore complete: Mosquitto is back to its pre-demo configuration.'
    exit 0
}

try {
    $svc = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
    if ($null -eq $svc) {
        throw "Mosquitto service '$serviceName' was not found. Install the official Windows build first."
    }
    if (-not (Test-Path -LiteralPath $confPath)) {
        throw "Mosquitto config not found: $confPath"
    }
    if (-not (Test-Path -LiteralPath $mosquittoExe)) {
        throw "mosquitto.exe not found: $mosquittoExe"
    }

    if (-not (Test-Path -LiteralPath $backupPath)) {
        Copy-Item -LiteralPath $confPath -Destination $backupPath -Force
        Write-Host "Backup created: $backupPath"
    }

    $text = [System.IO.File]::ReadAllText($confPath)
    if ($text.IndexOf($markerBegin) -lt 0) {
        $block = @"

# IOT_COURSE_LAN_BEGIN
# Temporary LAN settings for the IoT course demo. Restore with restore_broker_local.cmd.
listener 1883 0.0.0.0
allow_anonymous true
persistence false
# IOT_COURSE_LAN_END
"@
        [System.IO.File]::AppendAllText($confPath, $block + "`r`n", (New-Object System.Text.ASCIIEncoding))
        Write-Host 'LAN listener added to mosquitto.conf (port 1883, all IPv4 interfaces, anonymous allowed).'
    } else {
        Write-Host 'LAN listener block already exists in mosquitto.conf.'
    }

    $existingRule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if ($null -ne $existingRule) {
        Remove-NetFirewallRule -DisplayName $ruleName
    }
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP `
        -LocalPort 1883 -Program $mosquittoExe -RemoteAddress LocalSubnet -Profile Any `
        -Description 'Temporary IoT course MQTT demo rule. Only Mosquitto.exe on TCP 1883 from local subnet.' | Out-Null
    Write-Host 'Windows Firewall rule installed: allow mosquitto.exe TCP 1883 from local subnet only.'

    if ((Get-Service -Name $serviceName).Status -eq 'Running') {
        Restart-Service -Name $serviceName -Force
    } else {
        Start-Service -Name $serviceName
    }
    Start-Sleep -Seconds 2
    $lanListeners = @(Get-NetTCPConnection -State Listen -LocalPort 1883 -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalAddress -eq '0.0.0.0' })
    if ($lanListeners.Count -eq 0) {
        Show-BrokerStatus
        throw 'Mosquitto did not bind 0.0.0.0:1883. Inspect the service log/configuration, or run restore_broker_local.cmd.'
    }
    Show-BrokerStatus
    Write-Host 'SUCCESS: Broker is ready for LAN demo.' -ForegroundColor Green
    Write-Host 'Give classmates the IPv4 address on the SAME network as you, then they run:'
    Write-Host '  scripts\run_analysis.cmd <YOUR_IP>'
    Write-Host '  scripts\run_subscriber.cmd <YOUR_IP>'
    Write-Host '  scripts\run_publisher.cmd <YOUR_IP>'
    Write-Host 'After the trial, restore local-only mode with restore_broker_local.cmd (Run as administrator).'
    exit 0
}
catch {
    Write-Host ("ERROR: {0}" -f $_.Exception.Message) -ForegroundColor Red
    Write-Host 'You can run restore_broker_local.cmd as administrator to roll back the broker configuration.'
    exit 1
}
