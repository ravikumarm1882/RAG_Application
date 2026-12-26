#requires -Version 7.3
$ErrorActionPreference = 'Stop'
$root = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid()))).FullName
[void][IO.Directory]::CreateDirectory("$root/.oci")
[void][IO.Directory]::CreateDirectory("$root/.ssh")
Set-Content "$root/.oci/config" @('[ALT]','tenancy=ocid1.tenancy.oc1.other','[DEFAULT]','tenancy=ocid1.tenancy.oc1.test')
$pub = Join-Path $root '.ssh/docgems-staging.key.pub'
function Read-Host($Prompt,[switch]$AsSecureString) {
    $script:prompts++
    return ConvertTo-SecureString 'synthetic-test' -AsPlainText -Force
}
Set-Content $pub 'ssh-rsa AAAA test'
. "$PSScriptRoot/Retry-Oracle.ps1" -MaxAttempts 2
function Start-Sleep($Seconds) {
    if ($Seconds -ne 1800) { throw 'Unexpected delay' }
    $script:waits++
}
function Invoke-OracleCli([string[]]$Arguments) {
    switch ($Arguments[1]) {
        'region-subscription' { return @{'region-name'=$region;'is-home-region'=($case -ne 'region')} }
        'availability-domain' { return @{name='test:AP-HYDERABAD-1-AD-1'} }
        'vcn' { return @{'display-name'=$(if ($case -eq 'wrongvcn') {'other'} else {'docgems-staging-vcn'});'compartment-id'=$Tenancy} }
        'subnet' {
            if ($Tenancy -ne 'ocid1.tenancy.oc1.test') { throw 'Profile mismatch' }
            if ($Arguments[2] -eq 'list' -and $case -eq 'duplicate') {
                @{'display-name'='docgems-staging-subnet';'lifecycle-state'='AVAILABLE';'prohibit-public-ip-on-vnic'=$false}
            }
            return @{'vcn-id'='vcn';'cidr-block'='10.0.0.0/24';id='ocid1.subnet.oc1.test';'compartment-id'=$Tenancy;'lifecycle-state'='AVAILABLE';'display-name'=$(if ($case -in 'wizard','private') {'public subnet-docgems-staging-vcn'} elseif ($case -eq 'other') {'unrelated'} else {'docgems-staging-subnet'});'prohibit-public-ip-on-vnic'=($case -eq 'private')} }
        'image' { return @{'display-name'='Canonical-Ubuntu-24.04-Minimal-aarch64-test';'lifecycle-state'='AVAILABLE';'compartment-id'=$null;id='image'} }
        'instance' {
            if ($Arguments[2] -eq 'list') {
                if ($case -eq 'existing' -or ($case -eq 'race' -and $calls)) {
                    return @{'display-name'=$name;'lifecycle-state'='PROVISIONING';shape=$shape}
                }
                return Read-OracleResult $Arguments 0 '{"data":[]}'
            }
            $script:calls++
            if ($Arguments -notcontains '{"ocpus":2,"memoryInGBs":12}') { throw 'Unexpected shape' }
            if ($case -eq 'timeout') { return Read-OracleResult $Arguments 1 'timeout' }
            if ($calls -eq 1 -or $case -eq 'limit') {
                return Read-OracleResult $Arguments 1 'ServiceError: {"message": "Out of host capacity."}'
            }
            return Read-OracleResult $Arguments 0 '{"data":{"id":"test"}}'
        }
        default { throw 'Unexpected command' }
    }
}
function Test-Scenario($case, $expectedCalls, $expectedWaits, $failure = '') {
    $script:prompts = $script:calls = $script:waits = 0
    $Launch = $case -ne 'preview'
    $ConfirmedFreeAllowance = $case -ne 'unconfirmed'
    $message = ''
    try { Start-OracleRetry $root } catch { $message = $_.Exception.Message }
    if ($prompts -ne [int]($case -notin @("pending","unconfirmed"))) { throw "Unexpected prompt count $prompts" }
    if ($calls -ne $expectedCalls -or $waits -ne $expectedWaits -or
        (!$failure -and $message) -or ($failure -and $message -notlike "$failure*")) {
        throw "$case failed: calls=$calls waits=$waits message=$message"
    }
    Write-Host "PASS $case"
}
function Test-Process {
    $config = Join-Path $root '.oci/config'
    $credential = [pscredential]::new('oci',(ConvertTo-SecureString 'test-only' -AsPlainText -Force))
    $before = $env:OCI_CLI_PASSPHRASE
    $fake = Join-Path $root 'fake.ps1'
    Set-Content $fake @'
        if ($env:OCI_CLI_PASSPHRASE -ne 'test-only' -or $args -contains 'test-only') { exit 4 }
        '{"data":{"ok":true}}'
'@
    $result = Invoke-OracleProcess ([Environment]::ProcessPath) @('-NoProfile','-File',$fake)
    if (!$result.ok -or $before -cne $env:OCI_CLI_PASSPHRASE) { throw 'Child process isolation failed' }
    Write-Host 'PASS child process'
    if (@(Read-OracleResult @('compute','instance','list') 0 '').Count) { throw 'Expected empty list' }
    Write-Host 'PASS empty list'
}
Test-Process
Test-Scenario duplicate 0 0 'Expected one available'
Test-Scenario wrongvcn 0 0 'Unexpected staging'
Test-Scenario preview 0 0
Test-Scenario wizard 2 1
Test-Scenario other 0 0 'Expected one available'
Test-Scenario unconfirmed 0 0 'Verify unused'
Test-Scenario region 0 0 'Hyderabad'
Test-Scenario private 0 0 'Expected one available'
Test-Scenario existing 0 0
Test-Scenario race 1 1
Test-Scenario success 2 1
Test-Scenario limit 2 1 'Attempt limit'
Test-Scenario timeout 1 0 'OCI compute instance launch failed'
Test-Scenario pending 0 0 'Prior launch unresolved'


$rawArgs = @('raw-request','--http-method','GET')
if (@(Read-OracleResult $rawArgs 0 '{"status":"200 OK","headers":{},"data":[]}').Count) { throw 'Empty response' }
Write-Host 'PASS verified empty'
$row = Read-OracleResult $rawArgs 0 '{"status":"200 OK","headers":{},"data":[{"displayName":"docgems-staging","lifecycleState":"PROVISIONING","shape":"VM.Standard.A1.Flex"}]}'
if ($row.'display-name' -ne $name -or $row.'lifecycle-state' -ne 'PROVISIONING') { throw 'Instance missing' }
Write-Host 'PASS verified existing'
foreach ($bad in @('{"status":"403 Forbidden","headers":{},"data":[]}',
                   '{"status":"200 OK","headers":{"opc-next-page":"more"},"data":[]}',
                   '{"status":"200 OK","headers":{},"data":null}')) {
    $rejected = $false
    try { Read-OracleResult $rawArgs 0 $bad } catch { $rejected = $true }
    if (!$rejected) { throw 'Unsafe response accepted' }
    Write-Host 'PASS refused uncertain response'
}