# 刷新知识轮盘：拉取 /api/kt/tree → 重建 AST 数据 → 修补内核 → 生成 index.html
# 前提：助跑AI 文本知识库 正在运行（8765）。刷新后仍需重打包 exe 并重启才能生效。
param(
  [string]$Server = "http://127.0.0.1:8765",
  [string]$Node = "D:\01\文本数据库\运行环境\node-v22.14.0-win-x64\node.exe"
)
$ErrorActionPreference = "Stop"
$kit = $PSScriptRoot
$record = Split-Path (Split-Path $kit -Parent) -Parent
$web = Join-Path $record "app\web\orbit"
if (-not (Test-Path $Node)) { $Node = "node" }

Write-Host "[1/4] 拉取知识树 $Server/api/kt/tree"
Invoke-WebRequest -Uri "$Server/api/kt/tree" -OutFile "$kit\_tree.json" -UseBasicParsing -TimeoutSec 120

Write-Host "[2/4] 生成 AST 数据"
& $Node "$kit\_build_ast.js" "$kit\_tree.json" "$kit\_ast_data.json"
if ($LASTEXITCODE -ne 0) { throw "build_ast failed" }

Write-Host "[3/4] 修补内核 site-v18.min.js"
& $Node "$kit\_patch_bundle.js" "$kit\orig\site-v18.min.js" "$kit\_ast_data.json" "$web\src\site-v18.min.js"
if ($LASTEXITCODE -ne 0) { throw "patch_bundle failed" }

Write-Host "[4/4] 生成 index.html"
& $Node "$kit\_gen_orbit_index.js" "$kit\orig\index.html" "$kit\_orbit_style.css" "$kit\_orbit_app.js" "$web\index.html" "$kit\_orbit_fonts.css"
if ($LASTEXITCODE -ne 0) { throw "gen_orbit_index failed" }

Write-Host "完成：请重打包 exe 并重启程序。"
