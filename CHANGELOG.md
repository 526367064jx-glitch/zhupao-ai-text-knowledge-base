## v1.32.0 · 2026-12-30

「知识轮盘 · 纸墨编辑风」重做：视觉基准来自 https://aiskilltree.xyz/ ，把原来高饱和彩虹配色 + 渐变投影的土味样式，换成纸底、墨字、单一绛红强调、1px 细线、四角十字记号的编辑排版语言。

### 设计令牌（`app/web/orbit2/orbit2.css` 整份重写）
- 纸底 `#f8f6f0` / surface `#efece3` / 卡片 `#ffffff` / 墨 `#181818` / 次级 `#5b5750` / 弱 `#837e75`。
- 唯一强调色绛红 `#a51c30`（hover `#891627`），不再有多色渐变与彩色阴影；圆角 6px / 10px 两档。
- 字体三层：Newsreader（衬线，只用于标题与大字号）、Inter（界面与画布小字）、JetBrains Mono（8.5px 大写小标签、数字）。
- 移除了旧的 `.topbar` / `.brand` / `.seal` 顶栏与印章图标。

### 本地字体（离线可用）
- 下载并去重到 `app/web/orbit2/fonts/`：`Inter-var-latin.woff2`(85,164B)、`Newsreader-var-latin.woff2`(86,608B)、`Newsreader-italic-latin.woff2`(95,540B)、`JetBrainsMono-var-latin.woff2`(11,624B)，全部 `font-display:swap`。
- 实测 `document.fonts` 三个家族均 `loaded`，断网也能正常显示。

### HUD 版式（`app/web/orbit2/index.html`）
- 画布全幅，四角 `.corner` 十字记号；左上为面包屑 `.crumb`（带 mono 大写 `.level-tag`），右上 `返回 [Esc]` 与 `检索 [F]` 两个 `.btn`。
- 左下 `.hud-bl`：衬线标题「每一篇文章，都拆成可以再组合的知识。」+ 说明；进入下一层后自动加 `.faded` 淡出。
- 右下 `.hud-br.stats`：11px 弱色标签 + 18px 500 数字（tabular-nums）。
- 底部居中 `.controls` 胶囊条：缩放、速度滑杆、方向切换，100% 视野内居中不再压住统计。
- 删掉了占位用的「轮盘 / 掌握」lens 页签（后端没有掌握度数据，不做假功能）。

### 画布配色与绘制（`app/web/orbit2/orbit2.js`）
- 调色板由高饱和彩虹（`#0ea5c6` / `#7c4ddb` / `#d97706` …）改为低彩度墨色系：10 个领域改为 `#33465c` `#5a4459` `#35544a` `#8a3a3a` `#7a5a2b` `#8a5a1f` `#8a4a3a` `#33543f` `#4a4566` `#6b3a50`；`FALLBACK_COLORS` / `BRANCH_COLORS` / `SWATCHES` 同步换成同族低彩度色。
- 全库替换 60 处纸棕 `rgba(120,95,60,…)` 与 `#8a6f4d`、`#3a3025`、`#998a74` 等旧色为墨色/弱灰；画布字体 `"Noto Serif SC"`→`"Newsreader"`（2 处）、`"Noto Sans SC"`→`"Inter"`（7 处）。
- `drawHub()`：去掉径向渐变，改为白底 + 1px 领域色细线 + 外圈一道淡环。
- `fillBand()`：去掉径向渐变，改为平涂淡色（常态 0.2 / 悬停 0.34 alpha）+ 外缘一道实线，形成细带。
- `drawBackdrop()`：参考环改为实线细环，并新增 72 道建筑刻度（每 5° 短划、每 30° 长划）。
- 总览分支梳线由 `clamp(bw*R*0.035, 0.9, 2.6)` 收细为 `clamp(bw*R*0.022, 0.7, 1.7)`，alpha 0.48→0.3；领域节点圆点 5→3.8px（悬停 6.5→5）；领域名标签字体从衬线改为 Inter 500。

### 交互补齐
- 新增 `#btnBack` 绑定 `goUp()`，并在 `updateCrumbs()` 内按层级切换可见性（总览隐藏）。
- `updateCrumbs()` 末尾同步 `#introBlock` 的 `.faded`。
- 侧栏 `.rail-inner` 顶部留白由 `78px` 收回 `26px`（旧值是在给已删除的顶栏让位）。

### 实测（Playwright + msedge headless，1600×900，http://127.0.0.1:8765/orbit2/index.html）
- 总览：10 个领域、底部统计「领域 10 · 分支 590 · 知识点 5,477 · 原文 882 篇」，面包屑「总览 / 全部知识」，返回按钮隐藏，无 `pageerror`。
- 进入「叙事写作」：面包屑三段，左侧介绍已淡出，返回按钮显示，侧栏 95 行。
- 进入「人物塑造」：`.workspace.half` 生效，画布 640px / 面板 960px。
- 点知识点：主张「写苦难别直写哭闹，反写懂事更催泪」，文档 `scrollHeight` 900 = 视口高度，无整页滚动条。
- 画布像素审计：背景 `rgb(248,246,240)`，高饱和像素占比 5.1%（改版前为彩虹配色）。
- `node --check app/web/orbit2/orbit2.js` exit 0。

## exe 启动壳修正 · 2026-12-30（载荷仍为 v1.32.0）

把「换掉载荷、旧机器却还在跑旧 app」和「升级后后端起不来」两条分发链路问题一并修掉。

### 升级只认载荷指纹，不再只判断 .ready 是否存在
- `launcher_app.cs` 新增 `PayloadSig()`：读尾部 16 字节得 ZIP 起始偏移（`start`），长度由文件总长推出，指纹 = `start:len`。
- `Run()` 改为比对指纹：`have != sig` 即重解包；marker 里写的不再是 `APP_VER` 而是指纹。
- `ExtractWithSplash(marker, sig)` 解包前 `Directory.Delete(CacheDir, true)`：.NET Framework 的 `ZipFile.ExtractToDirectory` 遇到同名文件抛 `IOException`，覆盖不了升级包。

### 启动失败的真实原因：环境变量字典大小写冲突
- 现象：升级后 exe 起来只弹一个 `#32770` 对话框，文字是「启动失败：已添加项。字典中的关键字:"NO_PROXY"所添加的关键字:"no_proxy"」，8765 完全无监听，也没有 python 子进程。
- 原因：`ProcessStartInfo.EnvironmentVariables` 是大小写不敏感的 `StringDictionary`，取该属性会把当前进程环境复制进去；系统环境里同时存在 `NO_PROXY` 与 `no_proxy`（代理/VPN 工具很常见）时复制即抛异常，`StartServer()` 直接中断。
- 修法：不再碰 `EnvironmentVariables`。改为在 `CacheDir\_run_server.cmd` 写一段 `set "ZP_DATA_DIR=…"` / `ZP_LIB_DIR` / `ZP_OUT_DIR` / `TEXTDB_NO_UI=1` / `PYTHONIOENCODING=utf-8`，末行 `"python.exe" "server.py" >> "<数据目录>\logs\server.log" 2>&1`，用 `cmd.exe /c` 启动；后端标准输出从此有日志可查。

### 收尾子进程
- `StopServer()` 由 `server.Kill()` 改为 `taskkill /PID <id> /T /F`：`server` 现在是 cmd 外壳，只杀外壳会留下孤儿 python 继续占用 8765。
- `tools/repack_exe.py` 支持 `ZP_STUB` 环境变量指向新编译的外壳；此前 stub 只能取现有 exe 的前 `start` 字节，改了 `launcher_app.cs` 根本落不了地。

### 编译与实测
- 编译：`csc /target:winexe /platform:anycpu /optimize+ /win32icon:app.ico` + WebView2 三个 DLL 引用 → `build\stub_new.exe`（143,360 B）。
- 新 exe：3,370,548,039 B，`start=143360`，payload 3,370,404,663 B（app 95 个文件、保留 2,572 个条目）。
- 载荷未变、缓存内容已对齐，故 `.ready` 直接写新指纹 `143360:3370404663` 跳过重复解包。
- 启动 2 秒内 `/api/health` → `version=1.32.0`；python 子进程父进程为 cmd；`/orbit2/index.html` 200（3,185 B）、`fonts/Newsreader-var-latin.woff2` 200（86,608 B）。
- headless Edge（1576×780）复验：背景 `rgb(248,246,240)`，Inter / Newsreader / JetBrains Mono 三字体均 loaded，统计「领域 10 · 分支 590 · 知识点 5,477 · 原文 882 篇」，标题「每一篇文章，都拆成可以再组合的知识。」，无 `pageerror`。
- `助跑AI_数据\logs\server.log` 已生成（内含健康检查轮询触发的 `ConnectionResetError`，属正常噪音）。

## v1.31.0 · 2026-12-30

「知识轮盘 · 半圆收缩 + 流动连线」迭代：把 orbit2 自研轮盘从「静态圆盘 + 侧栏」升级为「点一层进一层，进到分支自动变半圆，右侧直接看正文」。

### 轮盘版式（半圆模式）
- 新增 `setHalf(on)`：进入分支/知识点时自动开启，回到领域/总览时自动关闭。
- `computeGeom()` 半圆分支：`R = min(W*0.86, H*0.45)*zoom`，圆心贴左（`cx = W*0.19`），只画右半圈；导航靠顶部面包屑，外围领域胶囊在半圆下不再绘制。
- `.workspace.half`：画布固定 40%（窄屏 34%），右侧面板 `flex:1`（1600×900 实测画布 628px / 面板 930px），半圆下隐藏底部统计与速度调节。
- `drawBackdrop()` 半圆版：只画右半环的三条同心弧（0.94 / 0.68 / 0.34）与竖向中线。
- 分支内知识点沿右半圈铺开（`span = PI*0.9`），半径错落（`rf = 0.46 + 0.46*((j*0.6180339887)%1)`），不再挤成一条线。

### 流动连线（原项目联动感）
- 新增 `flowCurve(p1, p2, pull, color, width, alpha, dashSpeed, hot)`：底层淡色贝塞尔 + `lineDashOffset = -(S.flow*34*dashSpeed) % (dash+gap)` 的流动虚线，点中/悬停时加快加亮（dash 5 / gap 13）。
- 总览跨领域、领域内分支共现、领域到外围胶囊、分支内知识点幅条全部换成 `flowCurve`。
- 新增 `topicPointLinks(lay)`：同分支内共享标签的知识点相邻配对（上限 44 条），画成知识点之间的串联流动线。
- `frame()` 每帧 `S.flow += dt/1000`，静止时连线也在流动。

### 正文优先的知识点详情
- 详情页顺序改为：主张 → 正文（`body`，缺失回退 `evidence` → 命中句）→ 证据与原文引用 → 同分支其他知识点 → 原文范围 → 跨领域串联。
- 「主题脉络」从占块卡片改为默认折叠的 `details.synth-fold`，不再抢正文的位置。
- 原「展开论述」块名改为「正文」。

### 中心 ＋ 新建分支
- 新增 `hubPlusPos(g, rFrac)` / `drawHubPlus()`：总览、领域、分支三层的 hub 底部都有一个虚线圈的加号，悬停实色。
- 点加号直接弹「新建分支」（命名 + 选色 + 选领域），建完可用「移动到…」把知识点整组放进去。
- `drawHub()` 支持 `opt.plusSlot`，文字自动上移给加号让位；中心小字简化为「N 知识点 · M 篇原文」。

### 自动自转（随机变速 + 自动换向）
- `frame()` 重写：每 1.9–5.0 秒抽一个新目标角速度 `spdTarget = 0.05 + random*0.40`，并以 `1 - exp(-dt/430)` 平滑追赶。
- 24% 概率自动翻转方向并同步按钮文案（`syncDirUI()`）；悬停、拖拽、弹窗、加载中自动停转。

### 实测（Playwright + msedge headless 1600×900，测试服务 8788）
- 进领域 → 悬停加号命中 `plus` → 弹出「新建分支」弹窗（字段就位）。
- 进分支「人物塑造」：`half=true`，画布 628px / 面板 930px，分支内 160 个知识点在右半圈。
- 点知识点：面板首屏即为主张 + 「正文」，主题脉络为默认折叠。
- `S.flow` 两帧 6.74 → 7.34（连线在流）；自动转两次采样方向从 +1 变 -1，角速度 0.162 → 0.118（随机变速生效）。
- `node --check app/web/orbit2/orbit2.js` exit 0。

### 内置界面：不再唤起外部浏览器
- `server.py` 的 `main()` 原先无条件 `webbrowser.open(http://host:port)`；改为仅当没有内置外壳时才打开：
  `if not os.environ.get("DSH_TEXTDB_NO_BROWSER") and not os.environ.get("TEXTDB_NO_UI"):`。
- exe 外壳（`source/launcher_app.cs`）启动后端时已注入 `TEXTDB_NO_UI=1`，界面全部由 WinForms + WebView2 承载，不再跳出系统浏览器窗口。

### 存储位置可配置（产出目录）
- `aikb.py` 新增模块级 `_OUT_OVERRIDE` 与 `set_out_dir(path)`：空值回落默认，非空自动建目录。
- `out_dir()` 优先级：`_OUT_OVERRIDE` → `ZP_OUT_DIR` → 由 `ZP_DATA_DIR` 推 `<exe目录>\助跑AI_产出` → `BASE_DIR\助跑AI_产出`；仍自动建 知识图 / 整理库 / 会话记录 / 导出 四个子目录。
- `server.py` 新增 `_apply_workspace(cfg=None)`，`main()` 启动时与 `api_settings_set` 保存后都会应用到运行期；`api_settings_get` 返回 `workspace.output_dir_effective`。
- 设置页新增「存储位置」卡片：输入框 `#wOut`、`#wOutPick`（浏览）、`#wOutReset`（恢复默认）、`#wOutSave`（保存）、`#wOutEff`（显示当前生效路径）。默认即软件目录下的 `助跑AI_产出`，旧文件不搬家。

### 侧栏与文档高度修正
- `apple.css` 的 `.sidebar` 由 `height:100vh` 改为 `height:100%`（侧栏在 `.app` 内，100vh 会多撑出顶部 AI 栏的 52px）。
- `chat.css` 顶部由 `body .app{margin-top:var(--aiDockH)}` 改为 `html,body{height:100%;overflow:hidden}` + `body{padding-top:var(--aiDockH);box-sizing:border-box}` + `body .app{margin-top:0 !important}`，消除文档级 52px 溢出滚动条。
- `app.js` 的 `renderOrbit()` iframe 高度定为 `calc(100vh - 140px)`（1576×760 实测 1284×620，轮盘与底部统计完整可见）。
- 复验：首页 / 查重 / 文件库 / 轮盘四个视图 `document.documentElement.scrollHeight` 均等于视口高度，无 `pageerror`。

### 实测（exe 内运行，http://127.0.0.1:8765）
- `/api/health` → version 1.31.0；`/api/settings` → `workspace.output_dir=""`、`output_dir_effective=D:\01\文本数据库\助跑AI_产出`。
- 设置页实测「存储位置」卡片在位，生效路径正确，无脚本报错。
- 外部文件夹 → 本地库链路验证：`POST /api/folders`（临时目录两个文件）→ `/api/folders/scan` count=2 new=2 → `/api/folders/import` 创建条目 927/928；随后 `DELETE /api/entries/927`、`DELETE /api/entries/928`、`DELETE /api/folders/5` 清理干净，统计回到 897 篇。

## v1.30.0 · 2026-12-30

「去重查重 · 同页面直接处理」迭代：不再进二级页面，导入文件时强制先查重，重复内容逐条决定保留还是丢弃。

- 新增同页查重视图：`app/web/dedup.js` + `dedup.css`，`app.js` 内 `renderDedupView()`，导航 `data-view="dedup"`，访问 `/dedup.html` 自动跳回 `/#/dedup`。
- 导入强制查重：`server.py` 的 `_find_import_duplicates()`、`_import_review_payload()`、`_split_import_decisions()`；`api_folders_import` 与 `api_import_files` 均先分析后确认；`db.bulk_import` 支持 `allow_duplicates`。
- 弹层默认「不保留·不入库」，可逐条或批量切为保留，确认时带 `{confirm:true, decisions:{path:'keep'|'skip'}}`。
- 实测（Playwright 1576×900，11 步）：36 组重复渲染、统计对齐（5477/36/64）、合并一组、删除一组、全部合并至空态、阈值 0.9 写入 localStorage、深色主题均通过。

## v1.29.0 · 2026-12-30

「知识轮盘 · 1:1 真复刻」迭代：v1.28 是简化重写版；本次回到原项目 ai-skill-tree-2027 的渲染内核与交互（原版 `site-v18.min.js` + `site.min.css` + `responsive.css` + 全部本地字体），只把数据与文案换成助跑AI 文本知识库的中文内容，并把「点开看内容与脉络」完整落到每个知识节点。

### 轮盘与交互（回到原版）
- 引入原版静态站点到 `app/web/orbit/`：`src/site-v18.min.js`、`src/site.min.css`、`src/responsive.css` 与 16 个 woff2 字体文件，全部离线，无外网依赖。
- 数据映射：`domain → 领域(10)`、`topic → 主题(590)`、`point → 知识点(5,477)`，`resource.url = #kt-<点id>`、`skill.resourceCount = 该主题知识点数`。数据以 AST.DATA 快照内联在 `site-v18.min.js` 中（10 领域 / 590 主题 / 5477 点 / 原文 882 篇）。
- 点领域 → 轮盘画布停靠左侧（原版聚焦动画）+ 右侧滑出 424px 知识面板（`.sidebar.open`）；点主题 → 列出该主题知识点；点知识点 → 在侧栏内下钻详情（不跳转新窗口）。Esc 逐级返回。原版标签筛选、搜索、全屏自适应与移动端断点保持。

### 中文本地化（内核文案替换）
- 将原版英文界面文案逐条替换为中文：返回 [Esc]、搜索 [F]、知识轮盘、返回全景、… / … 已掌握 · N 个知识点、主题、全部 / 精华、搜索 N 个知识点…、搜索结果（领域 / 主题 / 知识点）、加载更多（剩余 N 个）、加载中 / 失败重试、空状态、tooltip（领域 / 知识点，已掌握·点击打开 / 点击打开）、画布与面板里的 material → 知识点等。
- 搜索面板快捷标签改为本库领域：叙事写作 / 内容创作 / AI应用 / 认知方法 / 商业思维。字体（Inter / JetBrains Mono / Newsreader）与原版样式保留。
- 知识点列表的筛选按钮显示「全部 / 精华」；tooltip 的「个知识点 · 点击打开」。

### 知识点详情（点开看内容与脉络）
- 侧栏内下钻层一次展示：**知识点**（论点 + 正文 + 标签）、**文章范围 / 出处**（原文标题、分类、字数、文章 #id、原文引文）、**主题脉络**（该主题的综合导读 topic_synthesis）、**相关知识 · 跨文档**（带关系徽章）、**同一篇文章里的其它知识点**（标签「同源」）、**同一主题下的其它知识点**（标签「重点」/「同主题」）、**可继续追问**；关联卡片可继续点击跳转（去重，跨文档 ≤10、同源 ≤10、同主题 ≤8）。
- 画布节点与搜索结果里的知识点都**在侧栏内打开**：重写 `window.open('#kt-…')`，并重写 `AST.getSourceInfo` 让来源显示为「助跑AI」图标/标签（不再显示 WE / Web）。

### 集成
- 左侧导航「知识轮盘」`data-view="orbit"` → `renderOrbit()` 内嵌 `iframe /orbit/index.html`（新窗口打开废弃）。iframe 内为完整原版页面，高度 `calc(100vh - 140px)`（宿主 1576×727 窗口实测 1284×587，轮盘与底部统计完整可见、无需外层滚动）。

### 实测（headless Edge 1576×727；测试源服务 8799，宿主 `/#/orbit`）
- 初始：领域 10 / 主题 590 / 知识点 5,477 / 已掌握 0 / 原文篇数 882；控制台无异常。
- 点「AI应用」→ 面板「AI应用 · 0 / 96 已掌握 · 808 个知识点」，96 个主题；点「认知方法 → 认知边界」→ 57 个知识点。
- 点知识卡 #kt-393 → 侧栏内详情（六段结构齐全，可滚动 2190px），点「同源」卡跳转到另一知识点，Esc 返回主题。
- 搜索「经典教材」→ 1 条资源结果「经典教材是认知锚点：先建底层逻辑再谈AI · 助跑AI · 认知方法 · 经典教材」，点击后在侧栏内打开详情；搜索「认知」→ 20 条（领域 + 各主题知识点）。
- 宿主 `http://127.0.0.1:8799/#/orbit`：iframe 正常渲染 10 领域轮盘，中文文案生效；真实鼠标点「AI应用」→ 面板滑出中文主题列表。截图见工作区 `_orbit_v4_*.png`、`_orbit_v6_host_l2.png`。

### 说明
- v1.28 的「54vw 轮盘 + 46vw 面板」是中间稿，已被本条目替代（以原版侧栏布局为准）。
- 轮盘数据是构建时快照；大量新增/重拆知识后需要重新生成 AST.DATA 并重打包才能在轮盘上出现。
- 版本 1.28.0 → 1.29.0；重新打包 exe 并重启 live 8765。

## v1.28.0 · 2026-12-30

「知识轮盘 · 复刻重构」迭代：按 ai-skill-tree-2027 原项目 100% 复刻轮盘交互与动画，内容替换为本库的「领域 → 主题 → 知识点」，并改为内嵌 iframe 在本程序内浏览（不再新开标签页）。

### 复刻与数据
- 引入原项目静态站点到 `app/web/orbit/`：`src/site.min.css`、`src/responsive.css`、`src/site-v18.min.js`（外科手术式替换内嵌的 `window.AST.DATA` 为本库数据，并把原作残留的 `orbitalTools=[]`、`addDescriptions({原id…})` 两处注入中性化，避免 `k[id]` undefined 抛错导致渲染中断）。
- AST 映射：`domain → discipline(10)`、`topic → skill(590)`、`point → resource(5477)`；`resource.url = #kt-<点id>`，`skill.resourceCount = 该主题知识点数`。
- 生成内联数据 `_ast_data.json`（0.9MB→ 打包进 bundle），全离线、无网络依赖；配套 `src/details.min.js` 置 `detailsReady`。

### 布局（关键体验改进）
- 选中任一领域后，轮盘 canvas **停靠左侧**（`54vw`），右侧滑出**宽幅 46vw** 知识面板；点击主题再列知识点。
- 用 `body.orbit-open` 类（由 MutationObserver 同步侧栏 `.open`）驱动 CSS，兼容旧内核的 `:has` 缺失。
- 知识点点击改为**右侧下钻覆盖层**（不再跳出/返回）：展示标题、论点、正文、标签、**文章范围/出处（标题+字数+原文引文）**、**主题脉络**、**跨文档相关知识**。

### 集成
- 左侧导航「知识轮盘」改为 `data-view="orbit"`（原 `/wheel.html` 新窗口链接废弃）。
- `app.js` 新增 `VIEW_META.orbit`、`renderOrbit()`（iframe 内嵌 `/orbit/index.html`）。
- 版本 1.27.0 → 1.28.0。

### 实测（本机 1600×900）
- 轮盘正常渲染 10 领域 / 590 主题 / 5477 知识点，控制台无异常。
- 展开领域：轮盘居左、面板居右，主题卡与知识点计数正确。
- 知识点 338：详情层正确显示出处《7号房的礼物》拉片课 21509 字、主题脉络与 10 条跨文档关联。
- 宿主程序内 `#/orbit` 嵌入显示正常，无需新窗口。

## v1.26.0 · 2026-12-30

「知识梳理/拆解 增量记忆」迭代：拆解环节也做成增量——只对「新增」或「内容已改动」的文档重新拆解，其余直接复用已有知识点，不再每次全库重跑。

### 增量记忆
- `kt_docs` 新增 `doc_hash`（原文标题+正文的 sha1），记录"这条知识点是从哪个版本的原文拆出来的"。
- `knowtree.pending_entries` 改为按 `doc_hash` 比对：已拆且原文未改动的文档直接跳过，只在新增/改动时才列入待拆。
- `decompose_entry`（单篇穿透明细）同样先比对 `doc_hash`，未改动直接返回已有点数、不调 LLM；需要强制重拆可传 `force`。
- `stats` 增加 `docs_changed`（已拆但原文又改动的文档数），`docs_pending` = 新增 + 改动。
- 升级迁移：`ensure()` 自动建列并回填现有 done 文档的 `doc_hash`，升级后不会把整库当成"已改动"重拆一遍。

### 实测
- 迁移后 882 篇已拆文档全部回填 hash，`pending_entries` 仅命中 1 篇（确为改动过的）。
- 对未改动文档调用 `decompose_entry` 复用：0.000s 返回已有点数（7 点），不触发 LLM。

### 接口
- `POST /api/kt/decompose/{eid}` 支持 `{ "force": true }` 强制重拆；默认走增量复用。
- 版本 1.25.0 → 1.26.0。

## v1.25.0 · 2026-12-30

「文件导入瞬间化 + 内容级去重 + 记忆缓存」迭代：解决文件工作台导入转圈卡慢，新增内容级 SimHash 去重（导入前对新文本与全库比对，重复自动跳过），并把文件指纹、内容指纹持久化进库，实现"导入过的重新打开不重算"的记忆能力。

### 导入提速（瞬间完成）
- `db.bulk_import` 重写：每条用 `SAVEPOINT` 包裹，整批只 `conn.commit()` 一次，终结 N 次 fsync；支持 `near_dup_fn` 注入去重。
- `server.api_folders_import`：先按 `路径+mtime` 过滤未改动文件（连内容都不读）；改动文件用线程池（`_read_files_concurrent`，max 8）并发读取；再批量入库。
- 实测：3 文件首次导入 0.11s，二次导入（全未改动）0.05s，改动单文件 0.07s。

### 内容级去重（重复不再入库）
- 新增 `app/dedup_text.py`：64 位 SimHash（CJK 单字 + 字母数字，超长采样 2000 token），汉明距离 ≤6 判为高度相似。
- 新增 `content_fingerprints` 表 + `rebuild_missing` 增量补算（只给无指纹条目算，一次性 889 条约 16s，之后持久化不再重算）。
- `server._dedupe_items`：导入前对每个新文件在"全库池 + 本批 seen"里查重，命中则跳过并标注 `内容高度相似《标题》N%`。
- 修复：64 位无符号指纹存入 SQLite 触发 `OverflowError`，改为有符号存储 / 读回 `& 0xFFFF…` 还原。
- 实测：近似重复文件（仅差标点）导入被正确跳过（created 0 / skip "内容高度相似《a》100%"）。

### 记忆能力
- 文件指纹（路径+mtime）与内容指纹都落在 `knowledge.sqlite`，重启后仍在：再次打开/导入同批文件，只做 hash 比对，不重读、不重算、不重复入库。

### 接口
- `POST /api/folders/import` 返回 `created_count / skipped_count / error_count`，`skipped` 含原因（`已导入且未修改` / `内容高度相似《…》N%`）。
- 版本 1.24.0 → 1.25.0。

## v1.18.0 · 2026-12-29

「强制分类 + 知识级跨文件串联」迭代：把所有未分类知识点按内容强制归入真实领域·主题；把知识树从“按文件归类”升级为“按知识归类”，并在知识点页表达「和谁串联」。

### 强制分类（未分类 → 真实领域·主题）
- 新增 `knowtree.reclassify_unclassified(conn, use_ai, refresh_weak)`：把 domain 为空/`未分类` 的知识点按内容强制分类；`refresh_weak=True` 时连 `综合归档/待细分/其他` 兜底分类一并重判。
- 分类优先用 LLM（按原文标题+知识点批量判定领域/主题）；LLM 不可用时用关键词分类器 `_guess_domain_topic`（领域规则 + 主题规则）兜底，绝不返回「未分类」。
- 去重兜底：纯字幕时间轴/转写残片等无意义知识点自动 `archived`，不污染知识树。
- 本次已在现有库执行：265 个未分类点全部归类（其中 13 个纯转写残片归档），全库未分类 = 0、弱分类 = 0。
- 新增接口 `POST /api/kt/reclassify`（body: `use_ai`, `refresh_weak`）；知识树总览页出现「强制分类」按钮（存在未分类/弱分类时显示）。

### 以后新增也强制分（无壁垒）
- `add_manual_point`：落点为空/`未分类`/`综合`/`待归档` 时，先按内容判定真实领域·主题再入库（`classify_point`）。
- 文档穿透：`_build_prompt`/`_norm_points`/`_write_doc` 支持“每篇文档的每个知识点各自定 domain”，一篇文件可同时拆出思维模型、商业洞察等多类知识并分属不同领域。
- 一键拆解 `decompose_text`：block 为 `未分类/综合归档` 时按内容兜底归类。

### 知识级跨文件串联（按知识而非按文件）
- `knowtree._related_points`：按「标签重叠 + 标题/主张关键词相似度」计算跨文件、跨主题、跨领域的知识关联，附关系标签：同题异文 / 同标签印证 / 结论相近 / 同域延伸 / 跨域联想，并标注来源文件与是否跨文件。
- 知识点详情页新增「知识脉络 · 和谁串联」（同题异文 + 跨文件关联）与「本文知识串联」（同一篇原文拆出的其他知识点），均可点击跳转到对应知识点。

### 分类→文件→内容 跳转
- `domain_detail` 新增 `sources`（该领域下所有来源文件去重），领域页直接列出「分类下的文件」；主题页列出「来源文件」；点文件即打开原文阅读。

## v1.17.0 · 2026-12-28

MCP 多平台接入：让 MCP 服务器同时支持 stdio 与 HTTP（Streamable HTTP + 旧版 HTTP+SSE），
从而可被 DeepSeek(DSH)、ChatGPT 自定义连接器、豆包、WorkBuddy、Claude Desktop、Cursor 等客户端接入。

### 传输层
- `mcp_server.py` 重写为双传输：默认 `python mcp_server.py` 走 stdio（本地客户端拉起进程）；
  `python mcp_server.py --http --port 8766` 走 HTTP。
- HTTP 端点：`POST /mcp`（Streamable HTTP，JSON-RPC 一次请求一次响应，回 `Mcp-Session-Id`）、
  `GET /sse` + `POST /messages?session_id=`（旧版 HTTP+SSE 订阅/上行）、`GET /health` 说明页。
- 协议协商：`initialize` 回显客户端 `protocolVersion`，默认最高 2025-06-18；补全 `resources/list`、`prompts/list` 空实现；通知按规范回 202。
- 安全：可选 `ZP_MCP_TOKEN` Bearer 鉴权；CORS 全开；默认仅监听 127.0.0.1，云访问需隧道。

### 文档 / 启动
- 新增 `docs/MCP多平台接入指南.md`：DeepSeek/DSH、ChatGPT、豆包、WorkBuddy、Claude Desktop、Cursor 的逐平台配置与隧道（cloudflared/ngrok）说明。
- 新增根目录 `启动MCP服务.bat` 一键以 HTTP 模式启动 MCP（端口 8766）。

## v1.16.0 · 2026-12-28

「一键拆解」迭代：把一段混杂多方面、互不相关内容的文本，自动按语义拆成多个知识流，分别归入不同领域·主题并写入知识树。

### 一键拆解（自由文本 → 多知识流）
- 新增 `knowtree.decompose_text(conn, text, title, use_ai)`：先把长文本按语义切分成若干【独立知识流 block】（各 block 主题自洽、彼此无关），每个 block 自行判定 domain/topic，再拆成原子知识点写入 `kt_points`（mode='text'）。
- 超长文本按句边界自动分段（默认 6000 字/段）逐段拆解再合并；写库前经 `_bucket_dup` 去重，不会重复上树。
- 无 LLM 时离线兜底：按空行/标题切段粗拆。

### 前端页面
- 新增 `app/web/split.html`，侧边栏「创作」分组加入「一键拆解」入口（新标签打开）：粘贴文本 → 一键拆解 → 按知识流分区展示「领域·主题」与新增知识点。

### 接口 / MCP / 智能体
- 新增 `POST /api/ai/split {text, title, use_ai}` → `{ok, mode, chunks, blocks[], total_points}`。
- 对话智能体新增工具 `split_text`；用户粘贴混杂长文说「拆解/分门别类」时自动调用。
- MCP 新增工具 `kb_split {text, title, use_ai}`。

## v1.15.0 · 2026-12-28

「知识库去重」迭代：防止重复知识点反复上树，支持扫描、提示、按选择删除/合并，保证知识库干净、运行流畅稳定。

### 自动去重（写入即拦截，杜绝重复上树）
- 拆解入库：`_write_doc` 在写入每条知识点前，先在「同领域·同主题」桶内做归一化比对；若已存在相同标题或相同主张的知识点，则不再新建，而是把当前文档作为「又一来源」并入已有知识点（`kt_sources`），跨文档重复自动收敛为多点来源，不产生重复节点。
- 手动挂载：`add_manual_point` 新增 `force` 参数；默认检测到重复时返回 `{ok, duplicate:true, existing:{id,title,...}, hint}` 并阻止写入，智能体据此如实告知用户「已有相近知识点」；用户明确要求时才 `force=true` 强制新增。

### 查重去重页（新增 · 可视化清理）
- 新增 `app/web/dedup.html`，并在侧边栏「知识」分组加入「查重去重」入口（新标签打开）。
- 一键扫描全库重复/近似重复知识点（阈值可调 0.5~0.999，默认 0.85），按簇展示：每簇标明数量、最低相似度、建议保留项（重要度最高者）；可逐条勾选删除，或把重复项「合并到保留项」（保留其原文来源后再删除）；支持「按建议全部合并」。
- 判定：标题/主张归一化后完全相同，或同领域·同主题桶内 title+thesis 相似度 ≥ 阈值。

### 后端接口与 MCP
- 新增 `GET /api/kt/duplicates?threshold=` → `{scanned, group_count, redundant, groups[]}`（只读扫描）。
- 新增 `POST /api/kt/duplicates/delete {ids:[]}` 删除重复知识点；`POST /api/kt/duplicates/merge {keep, remove:[]}` 合并去重。
- `POST /api/ai/kb/add` 支持 `force`；对话智能体新增 `find_duplicates` / `delete_knowledge` 工具。
- MCP 新增工具 `kb_duplicates`、`kb_delete`；`kb_add` 支持 `force`。
- 核心算法在 `app/knowtree.py`：`_norm_key` / `_bucket_dup` / `find_duplicates` / `delete_points` / `merge_points`。

## v1.14.0 · 2026-12-28

「知识库智能体」迭代：把知识树打通为可对话、可挂载、可被 AI 直接驱动的一体化知识底座（无壁垒）。

### 常驻顶部对话窗口（新增 · 全局固定）
- 顶部新增始终可见的「知识库智能体」输入栏（`#aiDock`，52px 固定顶条，所有页面常驻）；按 Enter 或「发送」即提问，⌄ 展开/收起会话面板（`#aidPanel`）。
- 对话即检索：后端 `/api/ai/chat` 让模型自主调用工具（列知识树 / 检索 / 读知识点 / 读原文 / 存知识），多轮（默认最多 6 轮），答案用【知识点id】【文章id】标注引用，前端把引用渲染成可点击链接，点击直接跳到知识树对应知识点或打开原文。
- 对话即挂载：说「把这条想法记下来：……」时，智能体调用 add_knowledge 把它作为一条知识点挂到知识树的对应「领域·主题」下（领域/主题不存在自动创建），前端显示「已挂到知识树」标签，点击直达。
- 历史会话存 localStorage（保留最近 16 条），刷新不丢；内置快捷问题（知识库总览 / 检索知识 / 记一条想法 / 做一次发散）。
- 文件：新增 `app/web/chat.css`、`app/web/chat.js`、`app/aiagent.py`；`app/web/index.html` 引入顶栏结构与脚本。

### HTTP API（供外部 AI/程序驱动）
- `POST /api/ai/chat` `{message, history}` → `{ok, answer, actions, rounds, model}`：带工具编排的多轮对话。
- `POST /api/ai/answer` `{question, top_k}` → 基于本地知识库检索并直答（带引用）。
- `GET|POST /api/ai/search` `{query, limit}` → `{query, points[], entries[]}`：知识点 + 原文联合检索。
- `POST /api/ai/kb/add` `{title, thesis, body, domain, topic, tags, questions, importance}` → 挂载新知识点，返回 `{ok, id, uid, domain, topic, title}`。
- `GET /api/ai/kb/tree` → 知识树总览；`GET /api/ai/kb/point/{id}` → 知识点详情（含来源、相关、二次创作问题）。

### MCP 服务器（DeepSeek / DSH / Claude 直连）
- 新增 `app/mcp_server.py`：纯标准库实现的 MCP（stdio/JSON-RPC 2.0）桥接服务，把 MCP 调用转成本机 HTTP API，让支持 MCP 的 AI 客户端直接检索、读取、挂载知识库。
- 暴露工具：`kb_search`、`kb_tree`、`kb_point`、`kb_add`、`kb_ask`、`kb_chat`。
- 配置示例见 `docs/迭代v1.14_MCP与API说明.md` 与根目录 `mcp.json.example`；主程序需运行（默认 `http://127.0.0.1:8765`）。

### 知识树打通
- 知识拆解（穿透）能力继续覆盖全部文档；新增手动挂载与检索接口后，AI/对话/API/MCP 四条入口产出的知识点与自动拆解的知识点统一进 `kt_points` 知识树，同一套领域→主题→知识点→原文脉络，无独立孤岛。

## v1.13.0 · 2026-12-21

性能与逻辑优化（实测对比，数据 889 篇 / 162MB）：

- 列表接口瘦身：/api/entries 新增 rief=1（不读/不传正文），前端所有列表/选择类调用改用 brief；
aw_content 不再下发；db.list_entries(brief=...)、
ow_to_entry 同步。
- 统计与分类：/api/stats 由多次全表扫描合并为单条聚合（537ms → 14ms）；/api/categories 395ms → 17ms。
- 索引：新增 idx_entries_status_cat / status_derived / status_created、idx_speakers_name_entry、idx_relations_type；db.get_conn 加 usy_timeout=5000、synchronous=NORMAL。
- 组织架构：uild_orgchart 改用 brief 条目（894ms → 160ms）；/api/speakers 59ms → 18ms；人物文章列表不再携带正文。
- 启动：init_db 仅在 FTS 表为空时 rebuild（触发器已同步），启动约 13s → 1~7s。
- 思维风暴 / 视角重构：修复推理模型 max_tokens 被 reasoning 吃光导致空返回/JSON 截断而回落离线的问题——llm.chat 输出为空时自动抬预算重试一次，各函数预算上调；/api/brainstorm、/api/restructure 支持 entry_ids（服务端读取正文），前端流水线多选不再拼整篇全文上传。
- 验证：brief 列表 742ms/27.9MB → 75ms/571KB；/api/engine 面板各视图 DOM 回归通过；brainstorm / restructure 均走 AI 返回（mode=ai）。

# 文本数据库 · 更新记录

## v1.12.0 · 2026-12-21

### 知识架构页优化
- 领域卡片直接横向排列在知识架构树上方（重新加载领域 / 验证数据 / 改名 / 合并 / 删除 / 新建），不再单独占一屏。
- 取消「选一个节点看它的来龙去脉」侧栏/抽屉，把空间完整让给知识架构画布（全宽全高展示，层级 主干→枝→细枝→叶→花→果 与关联关系都在画布上）。

### 知识图谱页重构
- 左侧新增竖向索引列：分类 / 领域 / 节点列表可上下滚动，点击某一项在右侧画布高亮对应节点与连线。
- 画布节点放大，按知识体系统一配色：同一领域/分类同一色系，不同分支用同色系深浅变化区分（上下与架构图颜色统一）。
- 与上方知识架构联动，图谱页同时可切换「知识架构图 / 知识图谱」。

### 人物库按人名重做
- 自动识别改为只保留真实人名（姓氏校验、过滤模型名/机构名/字段名/口语片段），按人名聚合：出现在多少篇文章、出现多少次、涉及多少个分类、多少字。
- 点击某个人物，右侧直接列出全部关联文章以及 TA 在文中的每一处出现位置与上下文片段；支持搜索人名与重新识别人物。
- 单篇文章中仅出现一次的 ASR 误听不进榜单。

### 内容流水线 · 执行官分发
- 新增「执行官分发」页签并作为默认页签：AI执行官（AI 学习 / AI 使用 / AI 教育）与 美发执行官（发型判断 / 脸型发质 / 门店获客）两套角色。
- 按《全平台自媒体完整方案.md》设计分发：4 种视角（第一人称·实操者 / 顾问·诊断体 / 学员提问·问答体 / 反常识·拆解体）× 9 个平台（X、YouTube、Instagram、小红书、Facebook、TikTok、B站、公众号、视频号），每个平台带角色定位、形态、标题公式、钩子、注意点、字数与标签策略。
- 分发前对原文去口水化、换视角改写，结合平台规则让 AI 生成可直接使用的平台稿；AI 失败或未配置时回落离线版。
- 修复 AI 改写空响应：max_tokens 6000 → 9000 重试，并将实际执行模式正确写回（实测 19.7s 产出 1029 字）。
- 版本号 1.12.0。

## v1.11.0 · 2026-12-20

### 转换文本库（统一入口）
- 左侧栏原来竖排的「音频转文本 / 视频转文本 / 图片转文本 / 网页视频下载」四个入口合并为一个「转换文本库」；点击直接进入转换页。
- 转换页顶部 4 个页签：音频转文本、视频转文本、图片转文本、网页视频下载；页签内是原来的转写工坊 / 图片 OCR 工具与任务列表，转写任务轮询在新页面同样生效。
- 旧路由 `#/transcribe`、`#/ocr` 仍然可用；总览快捷入口与内容流水线的转写按钮会跳到「转换文本库」。

### 创作区「自由模板」加号
- 「创作」分组下方新增「自由模板 ＋」入口，点击直接打开新建自由模板弹窗（与侧栏底部自由模板卡片的 ＋ 功能一致）。

## v1.10.0 · 2026-12-20

### 产出资产包（侧栏最下方）
- 新增按钮「产出资产包」与弹窗：可选导出范围（全部 / 仅未分类 / 按分类多选）与内容开关（文本库 Markdown、整理数据库、合并全文、索引 CSV、知识架构大纲、知识图谱、Word 合集）。
- 新模块 `app/assetpack.py` + 接口 `POST /api/assetpack`，输出 zip 到 exe 同级 `助跑AI_产出\资产包`；启动器新增 `ZP_OUT_DIR`，`aikb.out_dir()` 兼容由 `ZP_DATA_DIR` 推导 exe 同级目录。
- 包内结构：
  - `文本库\<分类>\<id>_<标题>.md`：带 YAML frontmatter（标题/分类/标签/来源/链接/作者/平台/字数/时间），Obsidian 可直接作为仓库打开；
  - `整理数据库\<id>_<类型>_<标题>.md`：AI 穿透/整理/问答成果（摘要、结构、论点、问题与解答、正文）；
  - `合并全文\分类_<分类>.md`：按分类合并的大文件；
  - `索引.csv`（UTF-8 BOM）与 `manifest.json`（条目索引、文件列表、统计）；
  - `知识架构\知识架构.md`（主干/枝/细枝/叶/花/果 层级 + 关联关系）；
  - `知识图谱\知识图谱.html`（交互图谱）、`知识图谱.canvas`（Obsidian）、`知识图谱.json`；
  - `Word版\文本库合集.docx`（纯 OOXML 轻量写入，速度快）；
  - `00_开始使用.md`：Obsidian / Notion / Google 文档 / 飞书 / 腾讯文档 导入步骤；声明包内不含 API 密钥与程序配置。
- 生成结果登记到 outputs（整理数据库可见）。
- 版本号 1.10.0。

## v1.9.0 · 2026-12-20

### 自由模板（自定义技能）
- 侧栏底部「自由模板」卡，与 AI/引擎状态卡并排；点 ＋ 新建模板（最多 8 个），内置 5 个预设（费曼学习法 / SQ3R / 康奈尔 / 卡片盒 / 逻辑结构大纲），可填名称、约束/步骤/输出要求。
- 选择任意文本套用模板：调用 AI（未配置时离线结构化整理），产出保存到整理库与 `文件库\09_自由模板`；接口 `GET/POST /api/skills`、`DELETE /api/skills/:id`、`POST /api/skills/:id/apply`。

### 转换文本库分组
- 侧栏新增「转换文本库」分组（在文件库下方）：音频转文本、视频转文本、图片转文本、网页下载视频；总览对应入口收敛到该分组，页面内可切换类型。

### 文本库四栏
- 文件夹 / 分类 / 文章列表 / 预览 四列并排（`.lib4`），待整理标签与 AI 全量扫描联动，修复切换视图后回调问题。

---

## v1.8.0 · 2026-12-20

### 文本库四栏：文件夹 / 分类 / 文章 / 预览
- 最左侧新增「文件夹」列：`+` 添加任意文件夹路径，递归扫描全部子文件夹与可识别文件，目录树展示，可整夹重扫、整目录全选、单选、导入所选或全部导入「未分类」。
- 导入后条目分类为未分类（category_id 为空）并自动加「待整理」标签；分类列顶部显示待整理数量。
- 新增表 `watch_folders` / `watch_files`，接口 `GET/POST/DELETE /api/folders`、`POST /api/folders/import`；条目新增 `starred` 收藏字段。

### 去口水化一键替换原文
- 条目详情「去口水化」改为：先弹确认框（列出清理规则与预计变化）→ 确定后 `/api/clean`（mode=detalk）并 `PUT /api/entries/:id` 直接替换正文为干净版本，保留标题/列表/段落结构，删除字幕时间轴、语气词、口水重复。

### 音频 / 视频转文本窗口
- 总览页新增「音频转文本」「视频转文本」入口；转写页支持音频/视频切换、本地文件拖拽或选择上传（base64 提交 `/api/transcribe`）或链接、标题/语言设置。
- 修复无 CUDA 环境转写报 `Library cublas64_12.dll is not found`：`transcribe.py` 失败自动回退 CPU，`media.py` 将 auto/空设备视为 cpu，配置默认 cpu。

### 沉浸阅读外观可自定义 + AI 调整
- 阅读页主题（白天/夜读/纸感/雾青/自定义）、字体（系统/宋体/黑体/仿宋）、字号 A-/A+；自定义弹窗可调背景色、文字色、行高、宽度；自动保存到用户设置。
- 新会话支持自然语言调整阅读外观（示例：「把阅读背景改成米黄，文字颜色黑色，字号调大一点」），AI 返回 `reader_theme` 动作立即应用。

### 设置持久化
- 用户设置从程序缓存目录的 `app\config.json` 改为写入数据目录 `助跑AI_数据\data\config.json`（`ZP_DATA_DIR`）；`app\config.json` 只提供默认值并深合并，`app_name/version` 以程序为准。版本升级、解压新缓存目录不再丢失 API 配置与外观设置。

### 其他
- 「AI 全量扫描」从「未分类」触发时默认勾选「仅处理未分类」。
- 版本号 1.8.0（exe / 启动器 / config.json / 页面 / 接口）。

## v1.7.1 · 2026-12-20

### 文本库列表体验重做
- 单击文章条目 → 在**右侧直接预览**标题/标签/正文片段，不再整页跳转；点击预览区、按钮「阅读全文」或双击条目才进入完整阅读页。
- 搜索框升级：放大镜图标 + 一键清除，占位文案改为「搜索标题、正文或标签（输入即过滤）」，输入后下方实时显示命中篇数。
- 行首勾选框默认隐藏：多选/全选入口收进工具栏「**页面设置**」弹窗（勾选后即时生效并记住到本机）；开启多选后单击条目仍为预览、可继续多选批量操作。
- 版本号 1.7.1（exe / 启动器 / 页面 / 接口 / 配置）；已重建单 exe。

## v1.7.0 · 2026-12-20

### AI 全量扫描（逐个文件内容识别 + 自动归类 + 自动新建分类）
- 文本库工具栏新增「**AI 全量扫描**」按钮：逐个读取每个文件的标题/正文/标签，调用 API 模型判断主题、内容类型、摘要、标签与归属分类；现有分类有合适的直接沿用，没有则**自动新建一级/二级分类条目**并把文件归进去；每篇同时写入「整理数据库」（kind=scan）。
- 扫描前先弹出计划确认框（文件总数 / 未分类 / 未整理 / 现有分类，可选扫描范围「全部文件 / 仅未整理 / 仅未分类」与「同时完整穿透」）；扫描中显示进度条、实时逐条归类流与停止按钮；完成后弹出**确认报告**：扫描了什么、归类到哪里、新建了哪些分类条目、各分类多少条、逐条明细、失败项，可一键去「管理分类」或回文本库查看。
- 新 API：`GET /api/ai/scan-plan`、`POST /api/ai/scan-all`（body：scope/offset/limit/full/use_ai，前端自动分块循环）。

### 分类管理 + 文件改分类 / 改位置
- 文本库新增「**分类管理**」：新建一级/二级分类、行内改名、修改父级、删除分类（安全删除：子分类与文件迁移到父级）；分类栏头部也有快捷入口。
- 文件可**拖拽到左侧分类**完成归类，或在详情页用分类下拉框直接改分类（自动写入变更记录与当前版本）。

### 界面 2.0（更苹果化）
- **左侧边栏固定**：固定高度 100vh、禁止滚动与拖动；窄/矮窗口自动压缩间距，更矮时导航自动双列排布，所有 13 个入口一屏可见。
- 全面毛玻璃与色彩：彩色渐变背景、磨砂侧栏/顶栏、渐变主按钮、彩色统计卡、渐变图标；卡片与快捷入口 2.5D 悬浮/3D 透视质感；文本库三栏改为 2.5D 玻璃面板；弹窗改为大圆角毛玻璃。
- 版本号 1.7.0（exe / 启动器 / 页面 / 接口 / 配置）。

## v1.6.0 · 2026-12-20

### AI 穿透一切文本（默认开启）
- 新增 ikb.py（AI 知识整理引擎）：每篇文本（TXT/MD/Word/PDF/Excel/PPT/网页/图片 OCR）导入或保存后，**默认自动**调用 API 模型做完整穿透：
  摘要 → 论点 → 证据 → 边界 → 问题链（每个问题都附 **AI 生成的答案**与可执行动作）→ 标签 → 归类（写入 entries.category_id，不存在自动建分类）→ 自动挂入知识架构（主干/枝/细枝/叶/花/果）→ 导出结构图 → 整理记录 + 问答日志写入「整理数据库」。
- 未配置 API 时自动降级为离线抽取引擎（仍产出结构、论点、问答与图谱），界面标注「离线引擎」。
- 上传接口 POST /api/upload 与网页接口 POST /api/import/web 支持 uto_ai，设置页 eatures.auto_penetrate 可关默认。
- 文档解析扩展：.pdf/.png/.jpg/.jpeg/.bmp/.webp/.tif/.tiff 可识别（PDF 文本或逐页 OCR，图片走系统 OCR）；网页导入抓标题+正文。
- 条目详情工具栏新增：**AI 穿透**、**提问·解答**（答案回写整理数据库）、**导出结构图**、**延伸拆解**（在叶节点下再长枝/花/果并关联其它叶子）。

### 知识架构 + 结构图
- 知识架构树支持文本→结构图的多形态导出（思维导图 / 逻辑图 / 组织结构图 / 关系图谱 / 路径步骤图 / 时间线 / 对比图），生成 **PNG / JPG / PDF**，写入 助跑AI_数据\文件库_结构图\，并登记 outputs 与整理数据库。
- 新 API：POST /api/ai/penetrate（deep 深入拆解）、POST /api/ai/penetrate/batch、POST /api/ai/ask、POST /api/organize/update、POST /api/diagram/export、POST /api/agent/chat。
- 学科教材支持：教材类文档可整本导入，AI 自动生成学科知识架构并归类。

### 整理数据库（新视图）
- 侧栏「整理数据库」：集中查看 AI 穿透/延伸拆解/智能体会话的产出（分类、标签、摘要、结构树、提问与答案、关联文件、结构图）；可打开详情、回到原文、继续提问、重新出图、导出结构图、删除。
- 支持「批量整理」：一键为尚未整理的文本补齐 AI 穿透。

### 新会话（左上角）
- 侧栏 brand 下新增「**新会话**」按钮（左上角），智能体式对话界面：直接说出想要的知识，程序自动检索知识库 → 调出/生成知识结构 → 按需导出结构图文件；支持
  **语音输入**（MediaRecorder → POST /api/voice/transcribe）、**拖拽/粘贴导入文件与图片**、**导入网页**（抓正文入库并加入会话素材）；会话历史本地保存；回答下方可复制、导出结构图、去整理数据库。

### 苹果化 UI
- 新增 web/apple.css：玻璃质感侧栏与顶栏、系统字体与更克制的圆角阴影、药丸式导航、新按钮/卡片/弹窗/输入框重绘、拖拽导入覆盖层、深色模式适配。

### 引擎与兼容
- 版本号 1.6.0（config.json / library.py / 启动器 / 缓存目录）。运行环境仍为内置 Python + faster-whisper + ffmpeg + yt-dlp + 模型，无需外部依赖。
- 修复：上传标题优先用文件名（不再出现 image/blob/未命名）、智能体与问答的接口字段与前端一致。


## v1.5.0 · 2026-12-20

### 自带桌面窗口（不再依赖外部浏览器）
- 新增 `source/launcher_app.cs`：WinForms + 内嵌 WebView2（Microsoft Edge WebView2 Runtime 159）承载全部界面，
  独立原生窗口（标题栏 + 图标 + 最小化/最大化/关闭），无地址栏、无标签页，观感与 DeepSeek Harness 桌面端一致。
- WebView2 SDK 三个 dll（`Microsoft.Web.WebView2.Core.dll` / `WinForms.dll` / `WebView2Loader.dll`）放进 `wv2`
  并随载荷内置，首次启动解到 `%LOCALAPPDATA%\ZhuPaoAI\1.5.0\wv2`，运行时用 AssemblyResolve + LoadLibrary 加载。
- 窗口位置/大小记忆 `助跑AI_数据\window.txt`；页面存储（localStorage）落在 `助跑AI_数据\webview2`。
- 单实例：重复双击 exe 通过命名事件把已有窗口唤到前台；关闭主窗口即退出并结束内置服务；托盘常驻可唤回。
- 版本号 1.5.0（config.json / library.py / 启动器 / 缓存目录）。


## v1.2.0 · 2026-12-18

### 知识架构：领域收敛
- 新增「领域管理」对话框（工具栏）：列出每个领域的节点数、是否“过泛”，可**改名**或**合并**。
  - 改名：该领域所有节点的 `domain` 原地更新，主干标题同步为「新名 + 主线」；
  - 合并：节点整体迁到目标领域主干下，删除旧主干，写 `kn_log` 的 merge 记录，并刷新 Obsidian 库。
- `textlib.canon_domain` 同义词归一（ai→AI、电影→影视、主角→人物与角色、故事→叙事与故事…），
  `merge_domains` 把过泛领域（信息/老师/事情/内容…）折进主题最接近的领域，否则归「综合认知」。
- 自动识别改用 `topical_keywords`（过滤虚词/口水词/文件名噪声、偏好 3~4 字），领域名显著变干净。
- 自动识别后清理没有叶子的空枝/空细枝。

### 知识架构：导出大纲
- 工具栏「导出大纲」→ `POST /api/kn/outline`，写出 `文件库\02_知识架构\组织架构大纲.md`：
  领域 → 主干（摘要）→ 枝 → 细枝 → 叶（`来源 #id`）→ 花/果，附节点统计头。

### 新增「思想整理」视图
- 左侧选条目或直接粘贴；右侧出：主张（他到底在讲什么）、逻辑链（因为/所以/也就是说）、
  骨架（问题→原因→方法→证据→边界）、方法清单、支撑材料、边界与代价、原话、完整重写稿。
- 可复制、保存为派生条目（`04_思维风暴`）、一键拿去风暴。
- 离线规则引擎 `textlib.restructure` 保证不配 AI 也能用；配置 AI 后用 `llm.restructure` 覆盖。

### 其他
- 侧栏显示版本号改为后端 `/api/health` 实时值（此前写死 v1.0）。
- 设置页「转写引擎」状态表列对齐修复。
- 知识图谱：抽屉默认隐藏（此前空白面板常驻）、默认节点上限 320→180、标签只在放大或重要节点显示。
- 修正 `knDomainDialog` 里一处多余的括号导致 app.js 整体语法错误。
- 文本清洗统一剥除 BOM / 零宽字符，文件名不再带 `\ufeff`。

## v1.1.x · 2026-12-16
- 第二批 8 项：组合无限篇、风暴真产出、组织架构自动识别、设置页、去红黄绿、引擎内置、Logo/图标。
- 知识图谱（graph.py + graph.js）：力导向串联网络、导出 HTML/Canvas。

## v1.0 · 2026-12-13
- 文本入库/清洗/导图/组合/风暴/平台脚本/转写、文件库 8 目录、整库备份恢复、exe 启动器。
