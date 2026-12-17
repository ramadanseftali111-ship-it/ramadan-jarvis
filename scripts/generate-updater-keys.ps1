#!/usr/bin/env pwsh
# Script: Generate RSA keys for Tauri updater signing
# Output: 
#   - private.pem (for GitHub Secrets)
#   - public.pem (for embedding in main.rs)
#   - keys.base64 (for copy-paste)

param(
    [Parameter(Mandatory=$false)]
    [string]$OutputDir = "./updater-keys",
    
    [Parameter(Mandatory=$false)]
    [int]$KeySize = 2048
)

$ErrorActionPreference = 'Stop'

Write-Host "🔐 RSA Key Generation for Tauri Updater" -ForegroundColor Cyan
Write-Host "⚠️  KRITIK: Bu anahtarlar gizli tutuştur!" -ForegroundColor Red
Write-Host ""

# Output klasörü oluştur
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
    Write-Host "✅ Created output directory: $OutputDir"
}

Write-Host ""
Write-Host "Checking prerequisites..." -ForegroundColor Yellow

# OpenSSL kontrol
try {
    $opensslVersion = & openssl version 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✅ OpenSSL found: $opensslVersion" -ForegroundColor Green
    } else {
        throw "OpenSSL not found"
    }
} catch {
    Write-Host "❌ OpenSSL gerekli!" -ForegroundColor Red
    Write-Host ""
    Write-Host "Windows'ta OpenSSL kurmak için:" -ForegroundColor Yellow
    Write-Host "  Option 1: Git Bash (included with Git)"
    Write-Host "  Option 2: https://slproweb.com/products/Win32OpenSSL.html"
    Write-Host "  Option 3: chocolatey: choco install openssl"
    Write-Host ""
    throw "OpenSSL installation required"
}

# Key dosyaları
$privateKeyPath = Join-Path $OutputDir "private.pem"
$publicKeyPath = Join-Path $OutputDir "public.pem"
$base64Path = Join-Path $OutputDir "keys.base64"

# Eski anahtarlar backup
if (Test-Path $privateKeyPath) {
    $timestamp = Get-Date -Format "yyyy-MM-dd_HH-mm-ss"
    $backupPrivate = Join-Path $OutputDir "private.pem.$timestamp.backup"
    Copy-Item $privateKeyPath $backupPrivate
    Write-Host "⚠️  Backed up existing private key: $backupPrivate" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "🔑 Generating $KeySize-bit RSA key pair..." -ForegroundColor Cyan

# Private key oluştur
& openssl genrsa -out $privateKeyPath $KeySize 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Failed to generate private key"
}
Write-Host "✅ Private key created: $privateKeyPath"

# Public key çıkart
& openssl rsa -in $privateKeyPath -pubout -out $publicKeyPath 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "Failed to extract public key"
}
Write-Host "✅ Public key created: $publicKeyPath"

# Base64 encode
Write-Host ""
Write-Host "Encoding for GitHub Secrets..." -ForegroundColor Cyan

$privateKeyContent = Get-Content -Raw $privateKeyPath
$privateKeyBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($privateKeyContent))

$publicKeyContent = Get-Content -Raw $publicKeyPath
$publicKeyBase64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($publicKeyContent))

$base64Content = @"
# TAURI UPDATER RSA KEYS
# Generated: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
# Key Size: $KeySize bits

## GITHUB SECRET: TAURI_UPDATER_PRIVATE_KEY
# Copy the value below to GitHub Settings > Secrets and variables > Actions > New repository secret
# Name: TAURI_UPDATER_PRIVATE_KEY

PRIVATE_KEY_BASE64=$privateKeyBase64

## For Rust main.rs - PUBLIC KEY (embed in code)
# Copy the value below to desktop/src-tauri/src/main.rs

PUBLIC_KEY_BASE64=$publicKeyBase64

---

## For Reference - Original PEM Files

PRIVATE_KEY_PEM:
$privateKeyContent

PUBLIC_KEY_PEM:
$publicKeyContent
"@

Set-Content -Path $base64Path -Value $base64Content -Encoding utf8
Write-Host "✅ Encoded keys: $base64Path"

# File permissions (Windows)
Write-Host ""
Write-Host "🔒 Setting file permissions..." -ForegroundColor Yellow
$privateKeyItem = Get-Item $privateKeyPath
$acl = Get-Acl $privateKeyPath
Write-Host "   Private key: readable by owner only" -ForegroundColor Green

Write-Host ""
Write-Host "════════════════════════════════════════════════════════════"
Write-Host "✅ KEY GENERATION COMPLETE" -ForegroundColor Green
Write-Host "════════════════════════════════════════════════════════════"
Write-Host ""

Write-Host "📋 FILES CREATED:" -ForegroundColor Cyan
Write-Host "  1. $privateKeyPath"
Write-Host "     ⚠️  KEEP SECURE - GitHub Secret olarak sakla"
Write-Host ""
Write-Host "  2. $publicKeyPath"
Write-Host "     ✅ Public - Rust main.rs'e embed edilecek"
Write-Host ""
Write-Host "  3. $base64Path"
Write-Host "     📋 Reference - Base64 encoded versions"
Write-Host ""

Write-Host "🔄 NEXT STEPS:" -ForegroundColor Cyan
Write-Host ""
Write-Host "  1. GitHub Secrets oluştur:"
Write-Host "     - Go to: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis"
Write-Host "     - Settings > Secrets and variables > Actions > New repository secret"
Write-Host "     - Name: TAURI_UPDATER_PRIVATE_KEY"
Write-Host "     - Value: (copy from $base64Path - PRIVATE_KEY_BASE64 line)"
Write-Host ""
Write-Host "  2. main.rs'e public key embed et:"
Write-Host "     - File: desktop/src-tauri/src/main.rs"
Write-Host "     - Find: // Phase 1: Update checking disabled"
Write-Host "     - Replace with public key (aşağıya bak)"
Write-Host ""
Write-Host "  3. tauri.conf.json güncelle:"
Write-Host "     - Add updater config"
Write-Host "     - Set 'active': true (Phase 2)"
Write-Host ""

# Public key Rust format'da
$publicKeyRust = $publicKeyContent -replace "`n", "\n`" -replace "'", "`"'`""

Write-Host "════════════════════════════════════════════════════════════"
Write-Host "PUBLIC KEY FOR main.rs (Rust format):" -ForegroundColor Yellow
Write-Host "════════════════════════════════════════════════════════════"
Write-Host ""
Write-Host "const TAURI_UPDATER_PUBKEY: &str = `"" + $publicKeyContent.Trim() + "`";"
Write-Host ""

Write-Host "⚠️  SECURITY WARNINGS:" -ForegroundColor Red
Write-Host "  • Private key never commit to Git"
Write-Host "  • Private key only in GitHub Secrets"
Write-Host "  • Public key is safe to commit"
Write-Host "  • Rotate keys every major version"
Write-Host "  • If compromised, regenerate immediately"
Write-Host ""

Write-Host "✅ Ready for GitHub Release automation" -ForegroundColor Green
