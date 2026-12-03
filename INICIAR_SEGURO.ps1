# PCN V4 - Inicio local no Windows sem guardar palavra-passe em ficheiros.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        Write-Host 'A preparar o ambiente Python da aplicacao...' -ForegroundColor Cyan
        if (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3 -m venv (Join-Path $PSScriptRoot '.venv')
        } elseif (Get-Command python -ErrorAction SilentlyContinue) {
            & python -m venv (Join-Path $PSScriptRoot '.venv')
        } else {
            throw 'Python nao encontrado. Instala Python 3.11 ou mais recente e ativa Add Python to PATH.'
        }
        if ($LASTEXITCODE -ne 0) { throw 'Nao foi possivel criar o ambiente Python.' }
    }

    & $python -c 'import streamlit, pandas, requests' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'A instalar as dependencias do site...' -ForegroundColor Cyan
        & $python -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar as dependencias.' }
    }

    Write-Host ''
    Write-Host 'PCN | Sistema de Seguimento' -ForegroundColor Cyan
    Write-Host 'Escolhe uma palavra-passe com pelo menos 12 caracteres.'
    Write-Host 'Ela sera usada para entrar no site nesta execucao.'
    $secure = Read-Host 'Palavra-passe (nao sera apresentada)' -AsSecureString
    $ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
        if ([string]::IsNullOrWhiteSpace($value) -or $value.Length -lt 12) {
            throw 'Palavra-passe demasiado curta. Volta a abrir o iniciador e escolhe pelo menos 12 caracteres.'
        }
        $env:APP_PASSWORD = $value
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
        $value = $null
        $secure = $null
    }

    Write-Host 'A abrir a aplicacao em http://localhost:8501 (apenas neste computador).' -ForegroundColor Green
    & $python -m streamlit run (Join-Path $PSScriptRoot 'app.py') --server.address=127.0.0.1 --server.port=8501
} catch {
    Write-Host "ERRO: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    Remove-Item Env:\APP_PASSWORD -ErrorAction SilentlyContinue
}
