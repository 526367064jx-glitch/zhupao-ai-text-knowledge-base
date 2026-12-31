# 知识轮盘 · 构建与刷新工具

本目录是 v1.29.0「知识轮盘 1:1 复刻」的完整构建套件，全部本地离线，不依赖外网。

## 目录

| 文件 | 作用 |
|---|---|
| `orig/site-v18.min.js` | 原项目 ai-skill-tree-2027 的原始渲染内核（185KB，未改动） |
| `orig/index.html` | 原项目原始入口页 |
| `_build_ast.js` | 把 `/api/kt/tree` 的结果转成轮盘内核的 AST.DATA 结构（领域→skill→resource） |
| `_patch_bundle.js` | 往原版内核里：替换 AST.DATA、中性化残留引用、把英文微文案逐条换成中文 |
| `_gen_orbit_index.js` | 用原版 index.html + 样式 + 字体 @font-face + `_orbit_app.js` 生成最终的 `app/web/orbit/index.html` |
| `_orbit_app.js` | 知识点详情下钻层（六段详情、关联跳转、`window.open('#kt-')` 重写、来源标签重写、筛选按钮中文化） |
| `_orbit_style.css` | 详情层样式 |
| `_orbit_fonts.css` | 本地字体 @font-face |
| `refresh_orbit.ps1` | 一键刷新：拉取知识树 → 重建 AST 数据 → 修补内核 → 重新生成 index.html |

## 仅刷新轮盘数据（新增/重拆知识后）

先在 live 服务（8765）运行的情况下执行：

```powershell
powershell -ExecutionPolicy Bypass -File "D:\01\文本数据库\源码与构建记录\tools\orbit\refresh_orbit.ps1"
```

产物写入 `app/web/orbit/src/site-v18.min.js` 与 `app/web/orbit/index.html`。
之后重新打包并重启程序才生效：

```powershell
# 1) 重打包（输出到 build\助跑AI 文本知识库.exe）
python "D:\01\文本数据库\源码与构建记录\tools\repack_exe.py"
# 2) 关掉正在运行的 助跑AI 文本知识库.exe（及其 python 子进程），
#    把 build\助跑AI 文本知识库.exe 复制覆盖到 D:\01\文本数据库\助跑AI 文本知识库.exe
# 3) 启动 exe（会解包新的 app/* 并启动 8765）
```

验证：`http://127.0.0.1:8765/api/health` 的 version 为最新；`http://127.0.0.1:8765/orbit/index.html` 打开为中文轮盘。

## 手动分步（与 refresh_orbit.ps1 等价）

```powershell
$kit = "D:\01\文本数据库\源码与构建记录\tools\orbit"
$node = "D:\01\文本数据库\运行环境\node-v22.14.0-win-x64\node.exe"
$app = "D:\01\文本数据库\源码与构建记录\app\web\orbit"

# 1) 拉知识树
Invoke-WebRequest "http://127.0.0.1:8765/api/kt/tree" -OutFile "$kit\_tree.json" -UseBasicParsing
# 2) 生成 AST 数据
& $node "$kit\_build_ast.js" "$kit\_tree.json" "$kit\_ast_data.json"
# 3) 修补内核
& $node "$kit\_patch_bundle.js" "$kit\orig\site-v18.min.js" "$kit\_ast_data.json" "$app\src\site-v18.min.js"
# 4) 生成 index.html
& $node "$kit\_gen_orbit_index.js" "$kit\orig\index.html" "$kit\_orbit_style.css" "$kit\_orbit_app.js" "$app\index.html" "$kit\_orbit_fonts.css"
```

## 注意事项

- 第 3 步必须用 `orig/site-v18.min.js`（原版）作为输入，不要拿已修补的 `app/...` 再补一遍。
- `_patch_bundle.js` 里的每条替换都检查出现次数，输出 `!! MISSING` 或 `!! COUNT` 说明原版文件不符或文案有变，需要先修正替换对。
- 轮盘上的领域/主题/知识点清单是构建时快照；知识点详情、关联、原文出处走 `/api/kt/points/<id>` 实时读库。
- `app/web/orbit/` 下的字体、CSS 等静态资产（除 index.html 与 site-v18.min.js）不在此套件内，它们保持原版不动。
