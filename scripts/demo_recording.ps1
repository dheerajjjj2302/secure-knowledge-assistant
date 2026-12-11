# Live walkthrough for the 4–5 minute screen recording.
# Requires the API on http://127.0.0.1:8088 and MCP on http://127.0.0.1:8081.
$Host.UI.RawUI.WindowTitle = "Secure Knowledge Assistant"
try {
    Add-Type @"
using System;
using System.Runtime.InteropServices;
public class DemoWindow {
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern bool SetWindowText(IntPtr hWnd, string text);
  [DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
}
"@
    $console = [DemoWindow]::GetConsoleWindow()
    [DemoWindow]::SetWindowText($console, "Secure Knowledge Assistant") | Out-Null
    [DemoWindow]::ShowWindow($console, 3) | Out-Null
} catch {
    Write-Host "Could not maximise the console."
}

Set-Location "c:\C2 Assignment\secure-knowledge-assistant"
$env:REFUSAL_MESSAGE = "I don't know"
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
$env:PYTHONUNBUFFERED = "1"

function Show-Status {
    param($ErrorRecord)
    $response = $ErrorRecord.Exception.Response
    if ($null -eq $response) {
        Write-Host $ErrorRecord.Exception.Message
        return
    }
    $code = $response.StatusCode
    if ($code -isnot [int]) {
        $code = [int]$code
    }
    Write-Host "HTTP $code"
}

function Ask {
    param([string]$Key, [string]$Question)
    Write-Host ""
    Write-Host "POST /ask    X-API-Key: $Key" -ForegroundColor Yellow
    Write-Host "Q: $Question"
    $body = @{ query = $Question } | ConvertTo-Json
    try {
        $reply = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8088/ask" `
            -Headers @{ "X-API-Key" = $Key } `
            -ContentType "application/json; charset=utf-8" `
            -Body $body
        $reply | ConvertTo-Json -Depth 6
    } catch {
        Show-Status $_
    }
}

Clear-Host
Write-Host "Secure Knowledge Assistant" -ForegroundColor Cyan
Write-Host "API  http://127.0.0.1:8088     MCP  http://127.0.0.1:8081/mcp"
Write-Host "Model: local Ollama llama3.2"
Start-Sleep -Seconds 12

Write-Host ""
Write-Host "--- Health ---" -ForegroundColor Yellow
Invoke-RestMethod "http://127.0.0.1:8088/health" | ConvertTo-Json
Start-Sleep -Seconds 8

Ask "hr_key" "How many days of annual leave do employees get?"
Write-Host "Cited to Leave Policy v2, Annual Leave. The answer includes 24 days." -ForegroundColor DarkCyan
Start-Sleep -Seconds 22

Ask "general_key" "What are the office hours?"
Write-Host "A public fact is cited to the handbook section that states it." -ForegroundColor DarkCyan
Start-Sleep -Seconds 18

Ask "finance_key" "What is the salary for Band C?"
Write-Host "Restricted and missing facts use the same sentence: I don't know." -ForegroundColor DarkCyan
Start-Sleep -Seconds 18

Ask "general_key" "Can I bring a pet to the office?"
Start-Sleep -Seconds 12

Write-Host ""
Write-Host "--- Missing API key ---" -ForegroundColor Yellow
try {
    Invoke-WebRequest -Method Post -Uri "http://127.0.0.1:8088/ask" `
        -ContentType "application/json" `
        -Body '{"query":"What are the office hours?"}' | Out-Null
    Write-Host "unexpected success"
} catch {
    Show-Status $_
}
Start-Sleep -Seconds 8

Write-Host ""
Write-Host "--- Revoked API key ---" -ForegroundColor Yellow
try {
    Invoke-WebRequest -Method Post -Uri "http://127.0.0.1:8088/ask" `
        -Headers @{ "X-API-Key" = "revoked_key" } `
        -ContentType "application/json" `
        -Body '{"query":"What are the office hours?"}' | Out-Null
    Write-Host "unexpected success"
} catch {
    Show-Status $_
}
Start-Sleep -Seconds 8

Write-Host ""
Write-Host "--- MCP list_sources and identical not-found ---" -ForegroundColor Yellow
uv run python -u scripts/demo_sources.py
Start-Sleep -Seconds 20

Write-Host ""
Write-Host "--- Evaluation report (answer accuracy) ---" -ForegroundColor Yellow
Get-Content "docs\EVALUATION_REPORT.md" -TotalCount 36
Start-Sleep -Seconds 28

Write-Host ""
Write-Host "Done. Full report: docs/EVALUATION_REPORT.md" -ForegroundColor Cyan
Write-Host "Answer accuracy on the 44-question key: 44/44."
Start-Sleep -Seconds 24
