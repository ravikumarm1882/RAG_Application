#requires -Version 7.3
param([ValidateSet('start','test','status','stop')][string]$Action = 'status')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$docker = Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe'
if (!(Test-Path $docker)) { $docker = (Get-Command docker -CommandType Application).Source }
$oldPath = $env:Path
$env:Path = "$(Split-Path $docker);$oldPath"
$stage = 'Docker Desktop'
$passed = 0
$timer = [Diagnostics.Stopwatch]::StartNew()
Push-Location $PSScriptRoot
try {
    $lab = @('--context','desktop-linux','compose','--env-file','deploy/development.env',
             '-p','docgems-lab','-f','compose.lab.yaml')
    $endpoint = & $docker context inspect desktop-linux --format '{{.Endpoints.docker.Host}}'
    if ($endpoint -ne 'npipe:////./pipe/dockerDesktopLinuxEngine') { throw 'Local Docker Desktop required.' }
    switch ($Action) {
        start { & $docker @lab up -d --build --wait --wait-timeout 180 }
        status { & $docker @lab ps }
        stop { & $docker @lab down }
        test {
            $lab += @('--progress','quiet')
            $checks = [ordered]@{
                'DocGems API health' = @('exec','-T','api','python','-m','rag_training.server','--probe')
                'Qdrant vector isolation' = @('run','--rm','--no-deps','checks','check_vector_server.py')
                'PostgreSQL and account tests' = @('run','--rm','--no-deps','checks','-m','unittest','-q','test_accounts')
                'Monitoring and archive safeguards' = @('run','--rm','--no-deps','checks','-m','unittest','-q','test_operations','test_storage_workers')
                'Isolated restore and tenant retrieval' = @('run','--rm','--no-deps','checks','rehearse_restore.py')
            }
            foreach ($stage in $checks.Keys) {
                $command = $checks[$stage]
                if ($command[-1] -eq 'rehearse_restore.py') {
                    $id = & $docker @lab run -d --rm --no-deps restore-vector
                    if ($id -notmatch '^[a-f0-9]{64}$') { throw 'Restore server did not start' }
                    try { & $docker @lab @command }
                    finally { & $docker --context desktop-linux stop $id | Out-Null }
                } else { & $docker @lab @command }
                if ($LASTEXITCODE) { throw "Docker exited with code $LASTEXITCODE" }
                $passed++
                Write-Host "[PASS] $stage"
            }
            Write-Host ("PASSED - {0}/{1} checks in {2:N1}s" -f $passed,$checks.Count,$timer.Elapsed.TotalSeconds)
        }
    }
} catch {
    if ($Action -eq 'test') {
        [Console]::Error.WriteLine("FAILED - $stage ($passed checks passed)")
    }
    throw
} finally { $env:Path = $oldPath; Pop-Location }
