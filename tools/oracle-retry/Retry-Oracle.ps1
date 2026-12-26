#requires -Version 7.3
[CmdletBinding()]
param(
    [ValidatePattern('^ocid1\.tenancy\.[\w.-]+$')][string]$Tenancy,
    [ValidatePattern('^ocid1\.subnet\.[\w.-]+$')][string]$Subnet,
    [string]$PublicKey,
    [ValidatePattern('^[\w.-]+$')][string]$Profile = 'DEFAULT',
    [ValidateRange(5,1440)][int]$IntervalMinutes = 30,
    [ValidateRange(1,100)][int]$MaxAttempts = 12,
    [switch]$Launch,
    [switch]$ConfirmedFreeAllowance
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$region = 'ap-hyderabad-1'
$shape = 'VM.Standard.A1.Flex'
$name = 'docgems-staging'

function Get-ProfileTenancy($Path, $Section) {
    $active = $false
    $ids = @(foreach ($line in [IO.File]::ReadLines($Path)) {
        if ($line -match '^\s*\[(.+?)\]\s*$') { $active = $Matches[1] -ceq $Section }
        elseif ($active -and $line -match '^\s*tenancy\s*=\s*(\S+)\s*$') { $Matches[1] }
    })
    if ($ids.Count -ne 1 -or $ids[0] -notmatch '^ocid1\.tenancy\.[\w.-]+$') {
        throw 'Expected one tenancy in the selected OCI profile.'
    }
    return $ids[0]
}

function Invoke-OracleCli([string[]]$Arguments) {
    $exe = Join-Path $HOME 'bin/oci.exe'
    if (![IO.File]::Exists($exe)) { $exe = (Get-Command oci -CommandType Application).Source }
    return Invoke-OracleProcess $exe $Arguments
}

function Invoke-OracleProcess($exe, [string[]]$Arguments) {
    $info = [Diagnostics.ProcessStartInfo]::new($exe)
    $info.UseShellExecute = $false
    $info.RedirectStandardOutput = $info.RedirectStandardError = $info.RedirectStandardInput = $true
    foreach ($arg in ($Arguments + @('--region',$region,'--profile',$Profile,'--config-file',$config,
                                     '--auth','api_key','--output','json','--no-retry'))) {
        $info.ArgumentList.Add($arg)
    }
    $proc = [Diagnostics.Process]::new()
    try {
        $info.Environment['OCI_CLI_PASSPHRASE'] = $credential.GetNetworkCredential().Password
        $proc.StartInfo = $info
        [void]$proc.Start()
        [void]$info.Environment.Remove('OCI_CLI_PASSPHRASE')
        $proc.StandardInput.Close()
        $out = $proc.StandardOutput.ReadToEndAsync()
        $err = $proc.StandardError.ReadToEndAsync()
        if (!$proc.WaitForExit(180000)) { $proc.Kill($true); throw 'OCI CLI timed out.' }
        if (!$proc.ExitCode -and !$out.Result.Trim() -and ($Arguments[0..2] -join ' ') -eq 'compute instance list') {
            # The installed CLI may suppress empty lists and emit unrelated warnings.
            # Verify using the signed list endpoint, never infer absence from silence.
            Write-RetryEvent 'Checking empty instance list against the OCI Compute API.'
            $uri = "https://iaas.ap-hyderabad-1.oraclecloud.com/20160918/instances?compartmentId=$([uri]::EscapeDataString($Tenancy))"
            return Invoke-OracleCli @('raw-request','--http-method','GET','--target-uri',$uri)
        }
        if (!$proc.ExitCode -and !$out.Result.Trim() -and $err.Result.Trim()) {
            throw 'Empty OCI response with diagnostics. Check the CLI configuration.'
        }
        $raw = if ($proc.ExitCode) { $err.Result + $out.Result } else { $out.Result }
        return Read-OracleResult $Arguments $proc.ExitCode $raw
    } finally {
        [void]$info.Environment.Remove('OCI_CLI_PASSPHRASE')
        $proc.Dispose()
    }
}

function Read-OracleResult([string[]]$Arguments, [int]$exit, [string]$raw) {
    if ($exit -ne 0) {
        if ($Arguments[2] -eq 'launch' -and $raw -match '(?i)"message"\s*:\s*"(?:Out of (?:host )?capacity|Out of capacity for shape)\b') {
            throw 'OCI_CAPACITY'
        }
        throw "OCI $($Arguments[0..2] -join ' ') failed (exit $exit). Check access and configuration."
    }
    # OCI CLI 3.99 suppresses stdout for successful lists with no rows.
    if (!$raw.Trim() -and $Arguments[2] -eq 'list') { return }
    try {
        $response = ConvertFrom-Json -InputObject $raw -Depth 100
        if ($Arguments[0] -eq 'raw-request') {
            if ($response.status -notmatch '^200(?: |$)' -or $response.headers -isnot [pscustomobject] -or
                $response.headers.PSObject.Properties['opc-next-page'] -or $response.data -isnot [array]) {
                throw 'Unverified list'
            }
            foreach ($row in $response.data) {
                if (!$row.lifecycleState -or !$row.shape -or !$row.displayName) { throw 'Incomplete instance' }
            }
            foreach ($row in $response.data) {
                [pscustomobject]@{'lifecycle-state'=$row.lifecycleState; 'display-name'=$row.displayName; shape=$row.shape}
            }
            return
        }
        if ($null -eq $response.data) { throw 'missing' }
        return $response.data
    } catch { throw 'Unexpected OCI response. Check the console before continuing.' }
}

function Write-RetryEvent([string]$Event) {
    $line = "$(Get-Date -AsUTC -Format o) $Event"
    Add-Content -LiteralPath $log -Value $line
    Write-Host $line
}

function Start-OracleRetry([string]$StateRoot = $HOME) {
    if ($Launch -and !$ConfirmedFreeAllowance) { throw 'Verify unused Free Tier allowances before enabling launch.' }
    $config = Join-Path $StateRoot '.oci/config'
    $profileId = Get-ProfileTenancy $config $Profile
    if ($Tenancy -and $Tenancy -ne $profileId) { throw 'Tenancy does not match profile.' }
    $Tenancy = $profileId
    if (!$PublicKey) {
        $PublicKey = Join-Path $StateRoot '.ssh/docgems-staging.key.pub'
        if (![IO.File]::Exists($PublicKey)) { throw 'No staging public key in .ssh. Supply -PublicKey explicitly.' }
    }
    $key = (Resolve-Path -LiteralPath $PublicKey).ProviderPath
    if (![IO.File]::Exists($key) -or $key -notmatch '\.pub$' -or
        [IO.File]::ReadAllText($key).Trim() -notmatch '^ssh-(rsa|ed25519) [A-Za-z0-9+/]+={0,2}([ \t][^\r\n]*)?$') {
        throw 'Supply one OpenSSH public key (.pub).'
    }
    $folder = Join-Path $StateRoot '.oci/docgems-retry'
    [void][IO.Directory]::CreateDirectory($folder)
    $log = Join-Path $folder 'events.log'
    $pending = Join-Path $folder 'launch.pending'
    $secret = $null
    $lock = [IO.File]::Open((Join-Path $folder 'run.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    try {
        if (Test-Path -LiteralPath $pending) { throw 'Prior launch unresolved. Check the console.' }
        $secret = Read-Host 'OCI API signing key passphrase' -AsSecureString
        if (!$secret.Length) { throw 'An API passphrase is required.' }
        $credential = [pscredential]::new('oci',$secret)
        $regions = @(Invoke-OracleCli @('iam','region-subscription','list','--tenancy-id',$Tenancy))
        if (!($regions | Where-Object { $_.'region-name' -eq $region -and $_.'is-home-region' -eq $true })) {
            throw 'Hyderabad must be the tenancy home region.'
        }
        if (!$Subnet) {
            $matchesFound = @(Invoke-OracleCli @('network','subnet','list','--compartment-id',$Tenancy,'--all') |
                Where-Object { $_.'display-name' -in @('docgems-staging-subnet','public subnet-docgems-staging-vcn') -and
                    $_.'lifecycle-state' -eq 'AVAILABLE' -and $_.'prohibit-public-ip-on-vnic' -eq $false })
            if ($matchesFound.Count -ne 1) { throw 'Expected one available staging public subnet. Check OCI or supply -Subnet.' }
            $Subnet = $matchesFound[0].id
        }
        $network = Invoke-OracleCli @('network','subnet','get','--subnet-id',$Subnet)
        if ($network.'compartment-id' -ne $Tenancy -or $network.'lifecycle-state' -ne 'AVAILABLE' -or
            $network.'display-name' -notin @('docgems-staging-subnet','public subnet-docgems-staging-vcn') -or $network.'prohibit-public-ip-on-vnic' -ne $false) {
            throw 'Expected the available public DocGems staging subnet in the root compartment.'
        }
        $vcn = Invoke-OracleCli @('network','vcn','get','--vcn-id',$network.'vcn-id')
        if ($vcn.'display-name' -ne 'docgems-staging-vcn' -or $vcn.'compartment-id' -ne $Tenancy -or
            $network.'cidr-block' -ne '10.0.0.0/24') { throw 'Unexpected staging VCN or public CIDR.' }
        $domains = @(Invoke-OracleCli @('iam','availability-domain','list','--compartment-id',$Tenancy) |
            Where-Object { $_.name -match ':AP-HYDERABAD-1-AD-1$' })
        if ($domains.Count -ne 1) { throw 'Hyderabad AD-1 unavailable.' }
        $images = @(Invoke-OracleCli @('compute','image','list','--compartment-id',$Tenancy,'--shape',$shape,
            '--operating-system','Canonical Ubuntu','--all') |
            Where-Object { $_.'display-name' -match '^Canonical-Ubuntu-24\.04-Minimal-aarch64-' -and
                $_.'lifecycle-state' -eq 'AVAILABLE' -and $null -eq $_.'compartment-id' } |
            Sort-Object 'time-created' -Descending)
        if (!$images.Count) { throw 'Compatible Ubuntu 24.04 Minimal ARM platform image unavailable.' }
        Write-RetryEvent 'Validated Hyderabad AD-1, public subnet and Ubuntu ARM image. Plan: A1 2 OCPUs, 12 GB, 50 GB boot, no public IP.'
        for ($i = 1; $i -le $MaxAttempts; $i++) {
            $existing = @(Invoke-OracleCli @('compute','instance','list','--compartment-id',$Tenancy,'--all') |
                Where-Object { $_.'lifecycle-state' -ne 'TERMINATED' -and
                    ($_.'display-name' -eq $name -or $_.shape -eq $shape) })
            if ($existing.Count) {
                Write-RetryEvent 'Stopped: existing staging name or A1 instance. Inspect the console.'
                return
            }
            if (Test-Path -LiteralPath $pending) { throw 'Prior launch unresolved. Inspect OCI and launch.pending before restarting.' }
            if (!$Launch) { Write-RetryEvent 'Preflight only. No launch attempted.'; return }
            Write-RetryEvent "Attempt $i of $MaxAttempts"
            [void](New-Item -ItemType File -Path $pending -Value (Get-Date -AsUTC -Format o))
            try {
                $vm = Invoke-OracleCli @('compute','instance','launch','--compartment-id',$Tenancy,
                    '--availability-domain',$domains[0].name,'--display-name',$name,'--shape',$shape,
                    '--shape-config','{"ocpus":2,"memoryInGBs":12}','--image-id',$images[0].id,
                    '--subnet-id',$Subnet,'--assign-public-ip','false','--boot-volume-size-in-gbs','50',
                    '--is-pv-encryption-in-transit-enabled','true','--ssh-authorized-keys-file',$key)
                if (!$vm.id) { throw 'Missing instance ID.' }
            } catch {
                if ($_.Exception.Message -ne 'OCI_CAPACITY') {
                    Write-RetryEvent 'Launch stopped. Verify outcome in OCI before clearing pending marker.'
                    throw
                }
                Remove-Item -LiteralPath $pending
                Write-RetryEvent 'Out of host capacity.'
                if ($i -eq $MaxAttempts) { throw 'Attempt limit reached. No launch accepted.' }
                Start-Sleep -Seconds ($IntervalMinutes * 60)
                continue
            }
            Write-RetryEvent 'Launch accepted. Stopping. Check instance state in OCI.'
            Remove-Item -LiteralPath $pending
            return
        }
    } catch {
        Write-RetryEvent 'Stopped with an error. Review the console before restarting.'
        throw
    } finally { if ($secret) { $secret.Dispose() }; $lock.Dispose() }
}
if ($MyInvocation.InvocationName -ne '.') { Start-OracleRetry }
