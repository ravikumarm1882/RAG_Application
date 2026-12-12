# Run in a dedicated terminal. Use the portable runtime when available.
$ErrorActionPreference = 'Stop'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NUM_PARALLEL = '1'
$portable = Join-Path $PSScriptRoot '.rag\ollama\ollama.exe'
if (Test-Path -LiteralPath $portable) {
    $env:OLLAMA_MODELS = Join-Path $PSScriptRoot '.rag\ollama\models'
    & $portable serve
} else {
    ollama serve
}
exit $LASTEXITCODE
