# 助跑AI 文本知识库 · Zhupao AI Text Knowledge Base

> **v1.13.0 · Windows 桌面端 · 本地优先的「一人公司」思想知识库**
> 从文本收录，到整理、组合、风暴、知识架构、知识图谱、人物库、内容流水线与平台分发 —— 全部在你自己的电脑里完成。
> **A local-first idea & knowledge base for the one-person company**: capture, clean, organize, combine, brainstorm, structure, graph and distribute — all on your own machine.

**一句话 / One line:**
把口语、长文、视频与网页，沉淀成一套可检索、可追溯、可再表达、可直接分发为平台稿的**个人思想数据库**。
Turn messy raw input into a searchable, traceable, re-expressible personal knowledge system — and then into platform-ready drafts.

---

## 中文

### 一、这是什么

**助跑AI 文本知识库** 是一个 Windows 桌面应用：一个本地优先、零云端依赖的「文本收录 → 整理 → 组合 → 风暴 → 平台脚本」系统。

- 界面是自绘的桌面级 App（WebView2 内嵌原生窗口，带标题栏/托盘/单实例，不弹黑框、不依赖外部浏览器窗口）；
- 后端是纯标准库 Python HTTP 服务 + SQLite；转写引擎直接复用内置的 Python + faster-whisper + ffmpeg + yt-dlp；
- 打包为**单个 exe**（完全免安装、零外部依赖），首次启动释放运行时到 `%LOCALAPPDATA%\ZhuPaoAI\<版本>\`；
- 全部数据（数据库、媒体、转写稿、日志）保存在本机，可整体备份/搬家。

**目标用户**：一人公司、自媒体创作者、知识工作者——把每天接触到的播客、视频、课程、文章、聊天记录收进来，变成能反复使用、能组合、能输出成内容的「思想资产」。

### 二、主题思想与核心

> **「输入乱、输出乱，是因为中间没有一套自己的知识结构；这个软件就是替你把结构长出来。」**

五个核心理念：

1. **原文永远不被污染**：每条内容是独立母本；编辑生成新版本（`entry_versions`），历史永久保留、可回滚；组合、风暴、平台稿都是**新条目**并记录血缘，不改原文。
2. **离线也可用，AI 是增强而非依赖**：不配置任何 AI Key，离线规则引擎照样能完成去口水、结构化、导图、组合、风暴、平台脚本；配置后效果更好，AI 失败自动降级到本地引擎。
3. **可追溯**：谁说的（人物库）、出自哪一条（来源 id / 链接 / 时间戳）、怎么改的（时间线/批注/版本）、产出在哪（文件库/输出记录）全部留痕。
4. **知识要长成体系**：知识架构（主干→枝→细枝→叶→花→果）、知识图谱、领域管理、Obsidian 兼容导出——你的知识不是一条条孤岛，而是一棵树/一张网。
5. **从思想到分发**：内容流水线的「执行官分发」把一条素材按 4 视角 × 9~16 平台改写成可直接发布的平台稿（去口水、换视角、按平台规则表达），把"想法"变成"可发布的东西"。

### 三、核心能力

| 模块 | 能做什么 |
|---|---|
| **文本库** | 四栏布局：文件夹 / 分类 / 文章 / 预览；粘贴入库、递归扫描本地文件夹导入、打「待整理」标签；每条自动带日期戳；版本历史与回滚 |
| **转换文本库** | 音频转文本（本地文件或链接）、视频转文本、图片 OCR 转文本、网页视频下载（yt-dlp；只下 MP3 或 360p）并自动转写；`#/transcribe` `#/ocr` 旧路由保留 |
| **AI 穿透** | 可选「自动穿透」：解析/OCR → AI 摘要、论点、证据、边界、问题与答案、标签、分类 → 挂入知识架构 → 导出结构图 → 写入整理数据库；支持 Word/PDF/Excel/PPT/图片/网页/TXT |
| **去口语化 / 去重** | 一键把口语填充词（呃、啊、那个、就是说…）与重复语气去掉、按句/段去重、规范空格；可批量清洗全部；一键替换原文并记录完成时间 |
| **思想整理** | 把口语化、跳跃的叙事重排成「主张 → 问题→原因→方法→证据→边界 逻辑链 → 方法 → 支撑材料 → 边界与代价 → 原话 → 整篇重写稿」；可保存为派生条目 |
| **思维风暴** | 选条目或粘贴原文 → 8 个深挖角度 + 可补厚的知识点 + 边界反例 + 你的口吻拓展稿；问题必须给出基于原文证据的答案 |
| **组合工坊** | 勾选 2 篇以上（上限 200）→ 整合润色；>4 篇自动分组各自成稿再收束成一篇 |
| **知识架构** | 主干→枝→细枝→叶→花→果六层树；「思维逻辑图」（显性结构 + 隐性根系）；批注、关联（显性/隐性/跨领域）、从文本库导入、融合所选（保留血缘）、待凝练区；领域管理（改名/合并/同义建议/过泛标记）；导出大纲 Markdown |
| **知识图谱** | 分类/来源/条目/关键词/知识节点自动连网，力导向布局持续微动；缩放、拖拽、悬停高亮、搜索定位；左侧索引列；导出交互 HTML 与 Obsidian `.canvas` |
| **结构图 / 导图** | 单篇思维导图、知识库组织架构图、七类结构图导出为 PNG/JPG/PDF；一键导出多格式分享用 |
| **人物库** | 按人名聚合：出现在多少篇文章、多少次、涉及多少分类、多少字；点开看全部关联文章与每一处上下文；自动识别过滤模型名/机构名/口语片段 |
| **内容流水线 · 执行官分发** | AI 执行官（AI 学习 / AI 使用 / AI 教育）与美发执行官（发型判断 / 脸型发质 / 门店获客）；4 视角 × 9 平台（X、YouTube、Instagram、小红书、Facebook、TikTok、B站、公众号、视频号）；按平台给角色定位、形态、标题公式、钩子、注意点、字数与标签策略；海外平台输出英文成稿；AI 失败回落离线版 |
| **自由模板** | 最多 8 个自定义技能模板，内置费曼学习法 / SQ3R / 康奈尔 / 卡片盒 / 逻辑结构大纲 5 个预设；按模板一键整理文档并产出到 `09_自由模板` |
| **产出资产包** | 一键把文本库、整理数据库、知识架构、知识图谱打成 zip：带 YAML frontmatter 的 Markdown（Obsidian 原生）、按分类合并全文、索引 CSV、层级大纲、交互图谱 HTML + Obsidian canvas + JSON、可选 Word 合集，并附导入 Obsidian / Notion / Google 文档 / 飞书 / 腾讯文档 的步骤说明；不含 API Key |
| **文件库 / 备份恢复** | 固定 `文件库\` 八个目录，所有导出自动落盘；一键备份整库 zip；恢复前自动再留一份备份 |
| **设置** | AI 模型（任意 OpenAI 兼容）、转写引擎（内置/手动指定）、下载参数、导出偏好、数据与备份；用户设置持久化到数据目录，升级不丢失 |
| **AI 新会话** | 左上角智能体对话：说想要的知识 → 检索知识库 → 生成结构/结构图；支持语音输入、拖拽与粘贴文件、导入网页 |

### 四、它给用户带来的好处

- **把「读过/看过」变成「能用的」**：视频/播客/网页/文档进来，出去的是带分类、标签、导图、逻辑链、平台稿的知识资产。
- **越用越值钱**：越积越多的条目 + 知识架构 + 知识图谱 + 人物库，会形成一个属于你自己的、能检索、能引用、能套模板输出的思想体系。
- **零云端依赖、零额外软件**：Python + whisper + ffmpeg + yt-dlp 全部内置；不装环境、不开浏览器、不订阅，断网也能整理。
- **AI 可选、失败不崩**：不配 Key 也全功能可用；配了 Key 表达更顺；AI 抽风自动回落离线结果。
- **产出可交付**：资产包直接可被 Obsidian/Notion 打开，平台稿可直接复制发布，备份可整体迁移。
- **可审计、可二次开发**：Python 源码 + 启动器 + 打包脚本都在仓库里，随时改、随时重打包。
- **中文场景深度打磨**：去口水、口语叙事重构、中文平台分发规则（小红书/公众号/B站等）、人物识别过滤中文口语误听——这些细节是通用笔记软件不会为你做的。

### 五、与同类工具的差异 / 竞争优势

> 竞品类别：笔记软件（Notion/飞书/Obsidian/语雀）、本地 Markdown 双链笔记、在线 AI 写作工具、播客转写工具（通义/讯飞等）、知识库 SaaS。

| 维度 | 通用笔记/双链笔记 | 在线 AI 写作工具 | 播客/视频转写工具 | 商业知识库 SaaS | **本项目** |
|---|---|---|---|---|---|
| 数据留在本地、可离线 | 多为云 | ❌ 云 | 部分云 | ❌ | **✅ 全本地 SQLite + 本地文件** |
| 视频/音频 → 文字（内置引擎） | 多数要另配/插件 | ❌ | ✅ | 部分 | **✅ 内置 faster-whisper + yt-dlp + ffmpeg** |
| 中文去口水 / 口语重构 | ❌ | 部分 | ❌ | ❌ | **✅ 去口水、思想整理、逻辑链、重写稿** |
| 知识长成树/网（可导出） | ✅ 但手动维护 | ❌ | ❌ | 部分 | **✅ 自动生成架构树 + 图谱 + Obsidian 导出 + 续长分支** |
| 跨条组合/风暴并保留血缘 | 需手动 | 部分 | ❌ | ❌ | **✅ 组合不限篇数、风暴 8 角度、派生条目记录血缘** |
| 从素材到平台稿（分发规则） | ❌ | 通用文案 | ❌ | ❌ | **✅ 执行官 4 视角 × 9 平台规则，可中英双语** |
| 资产包可迁移 | 导出受限 | ❌ | ❌ | 厂商锁定 | **✅ Obsidian 原生 Markdown + CSV + 大纲 + 图谱 + Word** |
| 价格 | 订阅/免费限功能 | 按量/订阅 | 按分钟/会员 | 年费 | **✅ 开源、无配额、无云端费** |
| 可审计/二次开发 | 部分开源 | ❌ | ❌ | ❌ | **✅ 完整源码 + 启动器 + 打包脚本** |

**我们的三个"杀手级差异"**：

1. **全链路本地闭环**：转写、清洗、组合、风暴、架构、图谱、导出、打包——一个 exe 全部能做完，不依赖任何云服务或第三方订阅。
2. **一套「方法」而不是一个「输入框」**：内置模板（费曼、SQ3R、康奈尔、卡片盒、逻辑大纲）、8 角度风暴、四视角分发、平台规则——它替用户把方法论固化成了按钮。
3. **中文本地场景的深度**：中文口语去噪、中文 ASR 误听过滤的人物库、中文平台的分发规则与标题公式，这些不是通用笔记软件会专门为你做的。

### 六、程序设计与架构

```
app/
  server.py       纯标准库 HTTP 服务 + 全部路由（约 9.7 万字节）
  db.py           SQLite 数据层（entries/版本/分类/关系/结构/任务，FTS 全文索引）
  textlib.py      离线文本引擎（清洗/导图/组合/风暴/平台脚本）
  aikb.py         AI 穿透、整理、问答、语言检测/翻译、人物与领域（约 6.9 万字节）
  llm.py          OpenAI 兼容接入（失败自动降级）
  media.py / transcribe.py   yt-dlp + faster-whisper 转写流水线
  kn.py           知识架构（组织树 / 逻辑图 / 批注 / 融合 / Obsidian 导出）
  graph.py        知识图谱（节点/连线建模 + 自包含 HTML + JSON Canvas 导出）
  diagram.py      结构图/导图渲染（PNG/JPG/PDF）
  exporter.py     导出（docx/pdf/md/txt/html）
  assetpack.py    产出资产包（zip：Markdown + CSV + 大纲 + 图谱 + canvas + Word）
  attrib.py       属性/来源标注
  documents.py    文档解析与图片 OCR
  scanner.py      文件夹扫描导入
  library.py      文件库
  mas.py          多 Agent 标准 / 流程编排
  web/            前端（index.html / styles.css / app.js / graph.js / ai.js / apple.css）
source/launcher_app.cs   Windows 单文件启动器（C#）
tools/           打包脚本
wv2/             WebView2 载入器组件
docs/            要求文档总集
```

**关键设计点**

1. **单文件发行**：C# 启动器内嵌运行时，首次解压到 `%LOCALAPPDATA%\ZhuPaoAI\<版本>\`；托盘、单实例、窗口位置记忆；关闭窗口即结束内置服务。
2. **WebView2 原生窗口**：不打开外部浏览器；界面与后端通过本机回环 HTTP 通信。
3. **数据层**：SQLite 单文件 `knowledge.sqlite`（条目、版本、分类、关系、结构、任务、输出、FTS）；索引覆盖任务/分类/来源/关系；`busy_timeout=5000`、`synchronous=NORMAL`。
4. **版本与血缘**：`entry_versions` 保存每次编辑；派生条目记录来源与生成方式；组合/风暴/平台稿不改原文。
5. **引擎全部内置**：`engines\python\python.exe`（+faster-whisper 4.x + ctranslate2）、`ffmpeg/ffprobe`、`yt-dlp`、faster-whisper 模型（默认 small）；`app/config.json` 的 `engines` 段可改；健康检查会标出是否「内置」。
6. **两条生成路径**：`mode=local` 离线规则引擎 / `mode=ai` 大模型；AI 异常或空响应时自动降级。
7. **导出兼容**：Markdown 带 YAML frontmatter、`[[双向链接]]`、JSON Canvas、Obsidian 直接可开；资产包附导入步骤。
8. **可追溯输出**：所有产物落到 exe 同级 `助跑AI_数据\文件库\` 的八个目录，`outputs` 表登记，界面可查看/预览/打开。
9. **性能**：`/api/entries?brief=1` 列表不读正文；统计/分类单条聚合；典型优化（889 篇 / 162MB 数据）：列表 742ms/27.9MB → 75ms/571KB，统计 537ms → 14ms，分类 395ms → 17ms，启动 13s → 1~7s。

### 七、迭代历程

| 版本 | 日期 | 内容 |
|---|---|---|
| v1.0 | 2026-12-13 | 初版：文本收录、版本、分类、组合、风暴、平台脚本 |
| v1.1.x | 2026-12-16 | 图标、基础体验修复 |
| v1.2.0 | 2026-12-18 | 知识架构领域收敛、导出大纲、新增「思想整理」 |
| v1.3 | 2026-12-19 | 模块重组（知识架构 / 知识图谱 / 结构图 / 人物库 / 内容流水线） |
| v1.4 | 2026-12-19 | 单文件发行版，改名「助跑AI 文本知识库」；图标（v1.4.1 起） |
| v1.5.0 | 2026-12-20 | 自带桌面窗口（WebView2 内嵌，不再依赖外部浏览器） |
| v1.6.0 | 2026-12-20 | AI 默认穿透每篇文本；整理数据库；左上角新会话；苹果化 UI |
| v1.7.0 / 1.7.1 | 2026-12-20 | AI 全量扫描自动归类、分类管理 + 拖拽改分类、UI 2.0（毛玻璃/渐变/2.5D） |
| v1.8.0 | 2026-12-20 | 四栏文本库、递归文件夹扫描导入、去口水化替换原文、音频/视频转文本窗口、沉浸阅读外观自定义、设置持久化、无 CUDA 自动回退 CPU |
| v1.9.0 | 2026-12-20 | 自由模板（自定义技能，最多 8 个，5 个内置预设）、转换文本库统一分组、四栏优化 |
| v1.10.0 | 2026-12-20 | 产出资产包（Obsidian Markdown + 合并全文 + CSV + 大纲 + 图谱 + canvas + Word；889 篇全量约 17 秒） |
| v1.11.0 | 2026-12-20 | 转换文本库统一入口（4 个页签）、创作区「自由模板＋」 |
| v1.12.0 | 2026-12-21 | 知识架构领域卡片横排、知识图谱左侧索引/同色系/联动、人物库按人名重做、执行官分发（9 平台 × 4 视角） |
| v1.13.0 | 2026-12-21 | 性能与逻辑优化：列表 brief、统计单聚合、索引、启动加速；修复推理模型 max_tokens 被 reasoning 吃光导致空返回的问题；brainstorm/restructure 支持 entry_ids |

### 八、仓库内容 / 启动 / 打包

- 仓库：`app/`（后端 + 前端 + 数据层）、`source/launcher_app.cs`（Windows 启动器）、`tools/`（打包脚本）、`wv2/`（WebView2 载入器）、`docs/`（要求文档总集）、`CHANGELOG.md`、`打包说明.md`、`README.md`。
- **该仓库的 Git 树是源码与文档**；打包好的 `助跑AI 文本知识库.exe`（约 3.3 GB）以 **Release 分卷**形式提供，可直接从 GitHub 下载。
- **完整程序在 Release `v1.13.0`**：`zhupao-ai-text-knowledge-base-1.13.0.7z.001` … `.007`（7 卷共 3.14 GB，每卷 500 MB）+ `SHA256SUMS-textkb.txt`。还原：

```powershell
# 7 个分卷与 SHA256SUMS-textkb.txt 放同一目录，改名会解不开
7z x zhupao-ai-text-knowledge-base-1.13.0.7z.001   # 只解第一卷，7-Zip 自动串卷
# 得到 助跑AI 文本知识库.exe（3.3 GB），双击启动
```
- `app/config.json` 的 `llm.api_key` 已清空；运行前请在设置页填写你自己的密钥。
- 重新打包 exe 见 `打包说明.md`（启动器为 `source/launcher_app.cs`）。

### 九、边界与诚实声明

- 数据默认仅保存在本机；只有在你配置了 AI Key 并触发 AI 功能时，相关文本才发送到所选模型服务。
- 规则/离线引擎生成的内容与 AI 生成内容都可能出错，正式发布前请人工校对。
- 视频转写只保留「视频变文本」（只下载 MP3 或 360p），不做整站下载/视频库管理。
- 首次启动解压约 3 GB，耗时取决于磁盘；界面内嵌引擎依赖系统自带的 Microsoft Edge WebView2 Runtime（Windows 10/11 通常自带）。
- 人物识别基于规则 + 文本统计，不会完美；涉及隐私的人物信息请自行评估。

---

## English

### 1. What this is

**Zhupao AI Text Knowledge Base** is a Windows desktop application: a local-first, zero-cloud-dependency system for **capturing text → cleaning → combining → brainstorming → platform drafts**.

- Custom-drawn desktop UI (a WebView2 native window with title bar, tray and single instance — no black console box, no external browser window);
- Backend: a pure standard-library Python HTTP server + SQLite; transcription reuses the bundled Python + faster-whisper + ffmpeg + yt-dlp;
- Shipped as a **single exe** (no install, no external dependencies), extracting its runtime to `%LOCALAPPDATA%\ZhuPaoAI\<version>\` on first launch;
- All data (database, media, transcripts, logs) stays on your machine and can be backed up or moved as a whole.

**Audience**: one-person companies, self-media creators, knowledge workers — people who collect podcasts, videos, courses, articles and chat logs every day and want them to become re-usable “idea assets”.

### 2. Theme & philosophy

> **“Messy input and messy output usually mean there is no own knowledge structure in between; this app grows that structure for you.”**

Five principles:

1. **The original is never polluted** — every entry is an independent master copy; edits create versions (`entry_versions`) with permanent history and rollback; combinations, brainstorms and platform drafts are **new** entries with recorded lineage.
2. **Works offline; AI is an enhancement, not a dependency** — without any AI key the offline rule engine still cleans, structures, diagrams, combines, brainstorms and produces platform drafts; with AI it is better, and AI failures fall back to local results.
3. **Traceable** — who said it (people), which entry it came from (source id / link / timestamp), how it changed (timeline/annotations/versions), where output is (file library / outputs table).
4. **Knowledge should grow into a system** — knowledge architecture (trunk → branch → twig → leaf → flower → fruit), knowledge graph, domain management and Obsidian-compatible export: your knowledge is a tree and a network, not isolated notes.
5. **From idea to distribution** — the pipeline's “executive distribution” rewrites one piece of material into publish-ready platform drafts across 4 perspectives × 9 (up to 16) platforms (de-filler, change of voice, platform-specific expression).

### 3. Core features

| Module | What it does |
|---|---|
| **Text library** | Four-pane layout: folder / category / article / preview; paste to create; recursive folder scan import with “to organise” tag; automatic date stamps; version history & rollback |
| **Conversion library** | Audio → text (local file or link), video → text, image OCR → text, web video download (yt-dlp; MP3 only or 360p) and transcribe; legacy routes kept |
| **AI penetration** | Optional automatic pass over every text: parse/OCR → summary, claims, evidence, boundaries, Q&A, tags, category → knowledge architecture → diagram → organisation database; Word/PDF/Excel/PPT/image/web/TXT |
| **De-filler / dedupe** | One-click removal of filler words (呃, 啊, 那个, 就是说…) and repeated tone, sentence/paragraph dedupe, whitespace normalisation; batch-clean everything; replace original and record completion time |
| **Thinking refactor** | Re-orders colloquial, jumpy narratives into “claim → problem→cause→method→evidence→boundary logic chain → methods → supporting material → boundaries & cost → original words → rewritten article”; saves as a derived entry |
| **Brainstorm** | Pick an entry or paste text → 8 deep-dive angles + points to thicken + boundary counter-examples + expansion in your own voice; questions must be answered from source evidence |
| **Combination workshop** | Select 2+ entries (up to 200) → merge & polish; >4 entries are grouped into drafts and then converged into one |
| **Knowledge architecture** | Trunk→branch→twig→leaf→flower→fruit tree; “logical thinking diagram” (explicit structure + hidden roots); annotations, relations (explicit/implicit/cross-domain), import from library, merge selected (lineage kept), pending-refinement zone; domain management (rename/merge/synonyms/over-generic flags); Markdown outline export |
| **Knowledge graph** | Categories/sources/entries/keywords/knowledge nodes linked automatically; force layout; zoom, drag, hover highlight, search; left index column; exports interactive HTML and Obsidian `.canvas` |
| **Diagrams** | Per-entry mind maps, org chart, seven diagram types exported to PNG/JPG/PDF |
| **People library** | Aggregated by person: how many articles, mentions, categories, characters; all related articles and every context occurrence; filters model names, organisations and ASR noise |
| **Content pipeline · executive distribution** | AI executive (AI learning / AI usage / AI education) and hair-salon executive (hair judgement / face & hair type / store acquisition); 4 perspectives × 9 platforms (X, YouTube, Instagram, Xiaohongshu, Facebook, TikTok, Bilibili, WeChat Official Accounts, Video Accounts); per-platform role, format, title formula, hook, cautions, length and tag strategy; English drafts for overseas platforms; offline fallback |
| **Free templates** | Up to 8 custom skill templates with 5 built-ins (Feynman, SQ3R, Cornell, Zettelkasten, logical outline); one-click organise into `09_自由模板` |
| **Output asset pack** | One-click zip of library, organisation database, knowledge architecture and graph: Markdown with YAML frontmatter (Obsidian-native), merged full texts by category, index CSV, hierarchical outline, interactive graph HTML + Obsidian canvas + JSON, optional Word collection, and an import guide for Obsidian / Notion / Google Docs / Feishu / Tencent Docs. No API keys |
| **File library / backup** | Fixed `文件库\` with eight folders; all exports land there automatically; one-click whole-library zip backup; auto pre-restore backup |
| **Settings** | AI model (any OpenAI-compatible), transcription engine (bundled/custom), download params, export preferences, data & backup; persisted to the data directory across upgrades |
| **AI new session** | Top-left agent chat: describe the knowledge you want → search the library → generate structure/diagram; voice input, drag-drop, paste, web import |

### 4. Benefits for users

- **Turns “read / watched” into “usable”** — video, podcasts, web pages and documents go in; categorised, tagged, diagrammed, logic-chained and platform-drafted knowledge assets come out.
- **Compounds over time** — entries + architecture + graph + people library become a personal, searchable, quotable, template-driven thinking system.
- **Zero cloud dependency, zero extra software** — Python, whisper, ffmpeg and yt-dlp are bundled; no environment setup, no browser, no subscription; works offline.
- **AI optional, never fatal** — every feature works without a key; with one the prose is smoother; AI hiccups fall back to the offline engine.
- **Deliverable outputs** — asset packs open directly in Obsidian/Notion; platform drafts can be copied and published; backups move as a whole.
- **Auditable, forkable** — Python source, launcher and packaging scripts are all in the repo; change it and rebuild.
- **Deeply tuned for Chinese** — de-filler, colloquial narrative restructuring, Chinese platform distribution rules (Xiaohongshu / WeChat / Bilibili…), Chinese ASR-noise filtering in people detection. Details general note apps will not build for you.

### 5. Why it is different / competitive advantages

> Competitor categories: general note apps (Notion / Feishu / Obsidian / Yuque), local Markdown bi-link notes, online AI writing tools, podcast/video transcription services, SaaS knowledge bases.

| Dimension | General notes / bi-link | Online AI writing | Transcription tools | SaaS knowledge base | **This project** |
|---|---|---|---|---|---|
| Data local & offline | mostly cloud | ❌ cloud | partly cloud | ❌ | **✅ local SQLite + local files** |
| Video/audio → text with bundled engine | needs add-ons | ❌ | ✅ | partly | **✅ built-in faster-whisper + yt-dlp + ffmpeg** |
| Chinese de-filler / colloquial restructuring | ❌ | partly | ❌ | ❌ | **✅ de-filler, thinking refactor, logic chain, rewrite** |
| Knowledge grows into tree/network, exportable | ✅ manual | ❌ | ❌ | partly | **✅ auto architecture tree + graph + Obsidian export + continue branches** |
| Cross-entry combination/brainstorm with lineage | manual | partly | ❌ | ❌ | **✅ unlimited combine, 8-angle brainstorm, derived entries with lineage** |
| From material to platform drafts (distribution rules) | ❌ | generic copy | ❌ | ❌ | **✅ executive 4 perspectives × 9 platform rules, bilingual** |
| Migratable asset pack | limited export | ❌ | ❌ | vendor lock-in | **✅ Obsidian-native Markdown + CSV + outline + graph + Word** |
| Price | subscription / limited free | per-use / subscription | per-minute / membership | annual | **✅ open source, no quota, no cloud fees** |
| Auditable / forkable | partly open | ❌ | ❌ | ❌ | **✅ full source + launcher + packaging scripts** |

**Three killer differences**

1. **An end-to-end local loop** — transcription, cleaning, combination, brainstorm, architecture, graph, export and packaging: one exe does it all, with no cloud service or third-party subscription.
2. **A methodology, not just an input box** — built-in templates (Feynman, SQ3R, Cornell, Zettelkasten, logical outline), 8-angle brainstorm, four-perspective distribution and platform rules: methodology turned into buttons.
3. **Depth in Chinese local scenarios** — Chinese filler-word removal, people detection filtering Chinese ASR noise, Chinese platform distribution rules and title formulas — not what general note apps build for you.

### 6. Architecture & design

```
app/
  server.py       stdlib-only HTTP server + all routes (~97 KB)
  db.py           SQLite data layer (entries/versions/categories/relations/structures/tasks, FTS)
  textlib.py      offline text engine (clean / diagram / combine / brainstorm / platform drafts)
  aikb.py         AI penetration, organisation, Q&A, language detect/translate, people & domains (~69 KB)
  llm.py          OpenAI-compatible client (automatic fallback)
  media.py / transcribe.py   yt-dlp + faster-whisper pipeline
  kn.py           knowledge architecture (tree / logic diagram / notes / merge / Obsidian export)
  graph.py        knowledge graph (nodes/edges model + self-contained HTML + JSON Canvas export)
  diagram.py      diagram rendering (PNG/JPG/PDF)
  exporter.py     export (docx/pdf/md/txt/html)
  assetpack.py    output asset pack (zip: Markdown + CSV + outline + graph + canvas + Word)
  attrib.py       attribution/source labels
  documents.py    document parsing and image OCR
  scanner.py      folder scan import
  library.py      file library
  mas.py          multi-agent standard / orchestration
  web/            front-end (index.html / styles.css / app.js / graph.js / ai.js / apple.css)
source/launcher_app.cs   Windows single-file launcher (C#)
tools/           packaging scripts
wv2/             WebView2 loader components
docs/            consolidated requirement docs
```

**Key design points**

1. **Single-file distribution** — the C# launcher carries the runtime and extracts it to `%LOCALAPPDATA%\ZhuPaoAI\<version>\` on first run; tray, single instance, window position memory; closing the window ends the backend service.
2. **WebView2 native window** — no external browser; UI and backend talk over local loopback HTTP.
3. **Data layer** — single SQLite file `knowledge.sqlite` (entries, versions, categories, relations, structures, tasks, outputs, FTS); covering indexes for task/category/source/relations; `busy_timeout=5000`, `synchronous=NORMAL`.
4. **Versions and lineage** — `entry_versions` stores every edit; derived entries record source and generation method; combinations/brainstorms/platform drafts never modify originals.
5. **All engines bundled** — `engines\python\python.exe` (+faster-whisper 4.x + ctranslate2), `ffmpeg/ffprobe`, `yt-dlp`, faster-whisper model (default small); editable under `engines` in `app/config.json`; health check reports whether each is “bundled”.
6. **Two generation paths** — `mode=local` (offline rules) and `mode=ai` (LLM); automatic downgrade on AI error or empty response.
7. **Export compatibility** — Markdown with YAML frontmatter, `[[wiki links]]`, JSON Canvas; opens directly in Obsidian; asset pack includes import instructions.
8. **Traceable output** — every product lands in the eight folders under `助跑AI_数据\文件库\` next to the exe and is registered in the `outputs` table; the UI can view/preview/open it.
9. **Performance** — `/api/entries?brief=1` avoids reading bodies in lists; single-aggregate stats/category queries; with 889 entries / 162 MB: list 742 ms / 27.9 MB → 75 ms / 571 KB, stats 537 ms → 14 ms, categories 395 ms → 17 ms, start-up 13 s → 1–7 s.

### 7. Iteration history

| Version | Date | What changed |
|---|---|---|
| v1.0 | 2026-12-13 | First version: capture, versions, categories, combination, brainstorm, platform drafts |
| v1.1.x | 2026-12-16 | Icon, basic UX fixes |
| v1.2.0 | 2026-12-18 | Knowledge architecture domain merging, outline export, “thinking refactor” |
| v1.3 | 2026-12-19 | Module reorganisation (architecture / graph / diagrams / people / pipeline) |
| v1.4 | 2026-12-19 | Single-file distribution, renamed “助跑AI 文本知识库”; icon from v1.4.1 |
| v1.5.0 | 2026-12-20 | Own desktop window (embedded WebView2, no external browser) |
| v1.6.0 | 2026-12-20 | AI penetration default for every text; organisation database; new session; Apple-style UI |
| v1.7.0 / 1.7.1 | 2026-12-20 | AI full scan auto-categorisation, category management + drag-move, UI 2.0 (glass, gradients, 2.5D) |
| v1.8.0 | 2026-12-20 | Four-pane library, recursive folder scan import, de-filler replace original, audio/video→text windows, reading appearance customisation, persisted settings, CPU fallback without CUDA |
| v1.9.0 | 2026-12-20 | Free templates (custom skills, max 8, 5 built-in presets), unified conversion group, four-pane polish |
| v1.10.0 | 2026-12-20 | Output asset pack (Obsidian Markdown + merged texts + CSV + outline + graph + canvas + Word; 889 entries in ~17 s) |
| v1.11.0 | 2026-12-20 | Unified conversion entry (4 tabs), “free template +” shortcut |
| v1.12.0 | 2026-12-21 | Horizontal domain cards, graph left index/colour consistency/linkage, people library rebuilt by person, executive distribution (9 platforms × 4 perspectives) |
| v1.13.0 | 2026-12-21 | Performance and logic: brief lists, single-aggregate stats, indexes, faster start-up; fix reasoning models consuming max_tokens (empty response); brainstorm/restructure support `entry_ids` |

### 8. Repository contents / running / packaging

- Repository: `app/` (backend + front-end + data layer), `source/launcher_app.cs` (Windows launcher), `tools/` (packaging scripts), `wv2/` (WebView2 loader), `docs/` (consolidated requirement docs), `CHANGELOG.md`, `打包说明.md`, `README.md`.
- **The Git tree of this repository is source & docs.** The packaged `助跑AI 文本知识库.exe` (~3.3 GB) ships as **split Release assets** and downloads straight from GitHub.
- **The full program lives in Release `v1.13.0`**: `zhupao-ai-text-knowledge-base-1.13.0.7z.001` … `.007` (7 volumes, 3.14 GB total, 500 MB each) plus `SHA256SUMS-textkb.txt`. Restore:

```powershell
# Keep the 7 volumes and SHA256SUMS-textkb.txt in one folder; renaming breaks extraction
7z x zhupao-ai-text-knowledge-base-1.13.0.7z.001   # extract the first volume only; 7-Zip chains the rest
# yields 助跑AI 文本知识库.exe (3.3 GB); double-click to start
```
- `llm.api_key` in `app/config.json` has been cleared; enter your own key in Settings before enabling AI features.
- Rebuild instructions are in `打包说明.md` (launcher: `source/launcher_app.cs`).

### 9. Boundaries & honest notes

- Data stays local by default; only when you configure an AI key and trigger an AI feature is the relevant text sent to the chosen model service.
- Rule/offline and AI outputs can be wrong — review before publishing.
- Video handling only covers “video → text” (download MP3 or 360p), not whole-site downloading or video library management.
- First launch extracts about 3 GB (time depends on disk); the embedded window relies on the system Microsoft Edge WebView2 Runtime (normally present on Windows 10/11).
- People detection uses rules + text statistics and is not perfect; assess privacy implications yourself.
