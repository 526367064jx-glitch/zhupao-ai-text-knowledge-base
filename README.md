# 助跑AI 文本知识库 · ZhuPao AI Text Knowledge Base

> **v1.32.0** ｜ 本地优先、零云端依赖、数据 100% 在自己磁盘上的「文本收录 → 知识拆解 → 串联穿透 → 组合重组 → 全平台分发」一体化知识生产系统。
>
> 一个 exe，双击即用；不需要服务器、不需要注册、不需要联网（不配 AI 也能干活），不把你的文章、笔记、录音、客户资料上传到任何云。

---

## 这个软件到底解决什么问题

市面上的笔记软件，本质上是**文件柜**：你放进去什么，它原样保存什么。搜索靠关键字，回忆靠你自己翻。

市面上的 AI 笔记，本质上是**外包大脑**：你丢给它一个问题，它给你一段答案 —— 答案来自它的训练数据，你那 900 篇压箱底的文档依然躺在文件夹里没人读。

助跑AI 文本知识库走的是第三条路：**把你的每一篇文章，拆成可以再组合的知识点，让知识点之间自己长出关系。**

| | 普通笔记软件 | 云端 AI 助手 | **助跑AI 文本知识库** |
|---|---|---|---|
| 知识的形态 | 整篇文件 | 一次性对话 | **可拆、可连、可复用的知识点** |
| AI 的角色 | 无 / 对话框在旁边 | 聊天窗口，与你的库无关 | **穿透每一篇原文，产出结构化知识并永久入库** |
| 数据在哪 | 本地或云 | 云（等于交出去了） | **本地 SQLite 单文件，可整库拷走** |
| 断网 / 无 API Key | 能用但无智能 | 直接瘫痪 | **离线规则引擎兜底，全部功能可用** |
| 结论的证据 | 无 | 无法溯源（可能编） | **每条论点带原文引文，可回跳到原文那一段** |

---

## 十个真正区别于市场的地方

### 1. 原文是「母本」，永远不可污染

entries 表里保存的内容是母本。任何编辑都不覆盖，而是压一条新的 entry_versions 快照（版本号自增，旧版本永久保留，可一键回滚）。

组合稿、风暴稿、平台脚本、AI 重写稿，全部**单独成条**（is_derived=1），并用 relations 表登记它来自哪几篇母本（src_id / dst_id / type / meta）。

结果：你三个月后回看一篇改写稿，能清楚知道它是从哪三篇原文、哪次组合、哪个平台风格派生的 —— 血缘不断、母本不变、想回退随时回退。**这是「文件柜式笔记」永远做不到的。**

### 2. 一篇文章进去，拆出来的是一组知识点

不是摘要，是拆解。一篇 8000 字的访谈 / 长文 / 教材章节，会被穿透成若干条**知识点**（kt_points）：

~~~
每条知识点 = 领域 domain + 主题 topic + 标题 title + 主张 thesis
           + 正文 body + 证据 evidence + 标签 tags + 发散问题 questions
           + 重要度 importance + 被引用次数 source_count
~~~

一条知识点可以同时挂着**多篇不同文档**作为来源（kt_sources，带 quote 原文引文与 weight 权重，UNIQUE(point_id, entry_id) 天然去重）。

于是出现一个其它软件没有的现象：**同一个知识点了 5 篇文章都在讲，它自己合并成一条，并告诉你是哪 5 篇、各自的原话是什么。**

### 3. 每个论点都带原文引文，而且是「可回读定位」的

这是整套系统最硬的一块，也是绝大多数 AI 笔记产品不敢做的部分。

知识点里的 evidence 不是 AI 复述的，而是引文。系统用 locate_quote() 把它**在原文里精确定位出来**：

- 第一层：归一化（去标点 / 大小写 / 全半角 / 空白）后精确匹配，命中即返回 score=1.0、method="exact"；
- 第二层：取引文的 5 个锚点（头、1/4、1/2、3/4、尾），每个锚点在原文里找候选窗口，再用 difflib.SequenceMatcher 做局部模糊对齐，取相似度最高的窗口；
- 置信度低于 0.55 一律返回 found:false —— 宁可说「没对上」，也**绝不把别处的内容冒充证据**。

命中后返回的不是页码，是一段可直接阅读的上下文窗口：

~~~json
{ "found": true, "score": 0.93, "method": "fuzzy",
  "start": 4121, "end": 4188,
  "before": "……前面那两三句……",
  "hit":    "被引用的那一句原文",
  "after":  "……后面那两三句……" }
~~~

所以哪怕原文是**语音转写**（有错字、有口语、有重复），引文依然能对上位置。这条链路叫「**穿透**」：从知识点穿回原文，从结论穿回证据，从三个月后的自己穿回当时那句话。

### 4. 跨文档、跨主题、跨领域的自动串联

知识点不是孤岛。_related_points() 对每条知识点算两种相似度：

- **标签重叠度**：overlap = 共同标签数
- **主张相似度**：标题 + 主张的**中文 bigram Jaccard**，sim = 交集 / 并集

然后按关系类型贴标签，而不是只给一个「相关」：

| 关系类型 | 判定条件 |
|---|---|
| 同题异文 | 同领域同主题下的其它知识点 |
| 同标签印证 | 共同标签 >= 2 |
| 结论相近 | 主张相似度 >= 0.22 |
| 同域延伸 | 同领域不同主题 |
| 跨域联想 | 不同领域 |

排序分 score = overlap × 3 + sim × 10 + importance × 0.1，并额外给出 cross_doc 标记（是否来自**不同原文**）。

这就是「穿透」的第二层：**不是你去搜，是它在后台把「这篇讲的和那篇讲的其实是同一件事」摆到你面前。**

### 5. 三套知识模型并存，各管一段，互不打架

市面上大多数产品只给一种结构（要么文件夹、要么双链、要么看板）。助跑AI 同时跑三套，各有各的职责：

**① 分类树（categories）—— 「这条内容放在哪」**
无限层级（parent_id 自引用），生成组织架构图，支持拖拽改分类、AI 全量扫描后自动归类新建。

**② 知识架构（kn_nodes + kn_links + kn_log）—— 「这个领域的骨架长什么样」**
8 种节点角色：trunk 主干 / branch 枝 / twig 细枝 / leaf 叶 / flower 花 / fruit 果 / mainroot 主根 / rootlet 细根。
4 种连线语义：显性 explicit / 隐性 implicit / 跨域交叠 cross / 融合来源 merge。
每一次增删改都写一条 kn_log（action / detail / actor / 时间），**可审计、可回溯**。
支持领域改名、过泛领域合并（rename_domain(old, new, merge=True)）、导出组织架构大纲、镜像成 Obsidian 库。

**③ 知识树 / 知识点网络（kt_docs + kt_points + kt_sources + kt_links + kt_topic_synth + kt_branches）—— 「知识本身的最小单元在哪」**
把每篇文档拆成知识点（kt_docs 记录该文档拆解状态、doc_hash 内容指纹、拆出点数、模型、错误信息），知识点再挂回原文引文（kt_sources）。

三套模型共用同一个 SQLite 文件、同一套 WAL 事务，可以互相引用，但**任何一套的结构变动都不会破坏另外两套**。

### 6. 增量记忆：改一篇只重拆一篇

kt_docs.doc_hash 存的是「标题 + 正文」的内容指纹。重新拆解时先比对指纹：

- 指纹没变 → 跳过（不花 token、不花时间、不动已有知识点）；
- 指纹变了 → 只重拆这一篇（_purge_entry_points 清掉旧点，再重建，并回填 source_count）；
- 升级软件时，knowtree.ensure() 会给历史 done 文档**回填** doc_hash，绝不把整库当成「全部改动」重拆一遍。

700 篇的库，第二次导入新文档只花几秒 —— 这是大部分「全库重建向量」的产品做不到的。

### 7. 主题综述：从「一堆知识点」压成「一段有洞见的脉络」

同一主题下攒够知识点后（默认 >= 3 条），synth_topic(domain, topic) 把它们融合成：

- 200~320 字的**知识脉络**：共同内核是什么、彼此是互补 / 递进 / 还是张力、能推出什么更高层判断；
- 4~6 个**真正能打开思路的发散问题**（可直接拿去二次创作）；
- 结果缓存进 kt_topic_synth（主键 domain + topic），缓存命中不再重复烧 token；
- 支持后台批量跑（synth_batch_start，多 worker、有进度、可停止）。

这是「从收集到认知」的那一步：别人给你 900 篇，你手上只有 900 篇；这里给你 900 篇和 **40 个主题脉络**。

### 8. 重复内容自动揪出来，且能合并而不是简单删除

find_duplicates(threshold=0.85) 按「领域 + 主题 + 标题 + 主张」的归一分桶（_bucket_dup）扫描全库，返回疑似重复组；处理方式有两种：

- merge_points(keep_id, remove_ids)：把来源、引文、权重、标签**合并到保留的那一条**（不是删掉，信息不丢）；
- delete_points(ids)：确认是垃圾才删。

配合 file_sources 的 path UNIQUE + hash + mtime，同一个文件重复导入会被识别，不会在你库里造出第二份。

### 9. 离线也完整：不配 API Key 一样能跑通全链路

这是刻意的设计：textlib.py（1540 行）是一整套**纯规则引擎**，覆盖：

- clean_text 去口水话 / 去噪声（_junk_ratio 判垃圾）
- build_mindmap 结构导图、restructure 思想整理（主张 / 逻辑链 / 骨架 / 方法 / 证据 / 边界 / 原话 / 重写稿）
- combine_offline 多篇合并、storm 思维风暴、platform_script_offline 平台脚本
- taxonomy_offline 领域自动识别 + canon_domain 同义词归一 + merge_domains 过泛领域合并
- dispatch_offline / dispatch_all 执行官分发（AI执行官 / 美发执行官 × 4 视角 × 9 平台）
- pipeline_doc 完整内容流水线

配了 AI 之后，同一批函数会自动走 llm.py 覆盖升级版；**没配，功能不消失，只是文笔朴素。**

### 10. 你的库可以被任何 AI 直接调用（MCP + 45 项能力 + 混合检索）

- **MCP 服务**（mcp_server.py）暴露 17 个工具：kb_search / kb_tree / kb_point / kb_add / kb_duplicates / kb_delete / kb_split / kb_ingest_url / kb_hybrid_search / kb_media / kb_cap_list / kb_cap_run / kb_topic / kb_synth / kb_ask / kb_chat / kb_synthesize。Claude Desktop、Cursor、Cherry Studio 等任何支持 MCP 的客户端，接上就能直接检索、拆解、写入你这个本地库。
- **能力层**（abilities.py，1243 行）注册 **45 项可调用能力**，分 8 组：md（文档 / 网页 → Markdown）、qmd（混合检索 / BM25 / 向量 / 索引管理）、defuddle（网页正文提取）、knap（模板渲染）、canvas（Obsidian 画布增删连排）、base（.base 数据视图）、note（双链 / 嵌入 / Callout）、vault（镜像读写同步）。
- **本地混合检索**：关键词 BM25 + 向量语义（qmd_embed 本地生成向量，落在 运行环境\qmd-*，不外传），qmd_query 一枪打两种。

---

## 功能全景

### 内容进库（7 个入口）

| 入口 | 说明 |
|---|---|
| 粘贴 / 新建 | 纯文本直接入库，自动清洗、字数统计、生成摘要 |
| 拖拽 / 上传文件 | Word、PDF、Excel、PPT、图片、TXT、Markdown 全格式，走 documents.py 解析，图片走系统 OCR |
| 导入网页 | ingest_url.py 抓正文（defuddle 提干净正文），保留 source_url，可批量 |
| 音频转文本 | 本地音频 → faster-whisper 转写（无 CUDA 自动回退 CPU） |
| 视频转文本 | 视频链接 / 本地视频 → yt-dlp 下载 → ffmpeg 抽音 → 转写 |
| 文件夹递归扫描 | 加任意文件夹，递归列出子文件夹，勾选后批量导入「未分类 + 待整理」标签 |
| 说话人识别 | entry_speakers 按人名聚合全部关联文章与出现上下文（api_speakers_rebuild） |

### 加工与产出

- **AI 穿透**：单篇 / 批量 / 全量扫描，逐篇读内容 → 识别主题 → 分类 + 打标 + 归档 + 挂知识架构 + 提问并给答案 + 出结构图
- **一键拆解**（decompose_text）：长文按 6000 字切块 → 拆成结构化知识点块
- **组合工坊**：无限篇累积合并（combine_max 24），超过 4 篇自动分组收束
- **思维风暴**：角度卡 + 拓展稿
- **思想整理**：主张 / 逻辑链 / 骨架 / 方法清单 / 支撑材料 / 边界与代价 / 原话 / 完整重写稿
- **平台脚本**：按平台风格一键出稿
- **执行官分发**：AI执行官 / 美发执行官 × 4 视角 × 9 平台矩阵，自动去口水化、换视角、分平台表达
- **内容流水线（MAS）**：六角色 塑形 run_shaper → 写作 run_writer → 拆分 run_splitter → 批判 run_critic → 发布 run_release，带**闸门**（_gates）、打回重试（_retry）、进度与产物登记
- **自由模板**：自定义技能最多 8 个，内置费曼学习法 / SQ3R / 康奈尔 / 卡片盒 / 逻辑结构大纲

### 看与用

- **知识轮盘（Orbit）**：全库 领域 → 主题 → 知识点 三层旋转视图。v1.32 重做为「纸墨编辑风」：纸底 #f8f6f0、墨字 #181818、单一绛红强调 #a51c30、1px 细线、四角十字记号；本地字体 Newsreader / Inter / JetBrains Mono 全部内置，断网可显示。
- **知识图谱**：力导向网络，节点上限可调，与架构图联动
- **知识架构树**：主干-枝-细枝-叶-花-果 层级编辑、AI 深入拆解、导出大纲、镜像 Obsidian
- **整理数据库**：AI 穿透 / 深入拆解 / 智能体会话的结果统一归档，可继续提问
- **结构图导出**：思维导图、逻辑图、组织结构图、关系图谱、路径步骤图、时间线、对比图 → PNG / JPG / PDF
- **资产包**：整库 → zip（带 YAML 属性的 Markdown + 分类全文 + 索引 CSV + 层级大纲 + 交互图谱 HTML + Obsidian canvas + JSON + 可选 Word 合集 + 《00_开始使用.md》导入指南），不含 API Key
- **Obsidian 双向**：vault_sync 把知识点 / 知识架构镜像成 .md、.canvas、.base，双链、嵌入、Callout 语法全支持

---

## 数据在哪，怎么保证不丢

~~~
助跑AI_数据\
├─ data\knowledge.sqlite      ← 全部结构化数据（单文件，可直接拷贝 / 备份）
├─ data\config.json           ← 用户设置（升级不覆盖）
├─ 文件库\                     ← 8 个产出目录（导出 / 架构 / 结构图 / 整理记录…）
├─ webview2\                   ← 界面本地存储
└─ window.txt                  ← 窗口位置记忆
~~~

- SQLite 事务参数：journal_mode=WAL、synchronous=NORMAL、busy_timeout=5000、foreign_keys=ON
- 整库备份 / 恢复：api_backup_export / api_backup_import
- 用户设置存数据目录（环境变量 ZP_DATA_DIR 可改），程序目录只放默认值 —— **升级 exe 不会吃掉你的设置**
- 配置读取用 utf-8-sig，用记事本改过带 BOM 也不会启动失败

---

## 技术结构

~~~
C#/WebView2 启动器 (source/launcher_app.cs)
  └─ 内置 Python 服务 (app/server.py, 2670 行, 127.0.0.1:8765)
       ├─ 数据层      db.py (821)          SQLite + 版本链 + 血缘
       ├─ 规则引擎    textlib.py (1540)    清洗 / 导图 / 重构 / 去口水 / 分发
       ├─ 知识树      knowtree.py (1850)   拆点 / 归位 / 串联 / 回读 / 综述 / 轮盘
       ├─ 知识架构    kn.py (810)          树 / 连线 / 日志 / 画布 / 大纲
       ├─ AI 知识库   aikb.py (1314)       问答与复用
       ├─ 能力层      abilities.py (1243)  45 项能力
       ├─ 集成层      integrations.py (683) qmd 检索 / vault / 发布
       ├─ MCP        mcp_server.py (644)   17 个工具
       ├─ 流水线      mas.py (605)         六角色 + 闸门
       ├─ 结构图      diagram.py (560)     7 种图 → PNG / JPG / PDF
       ├─ 资产包      assetpack.py (482)   整库打包
       └─ 前端        app/web/ (app.js 300KB + apple.css + orbit / orbit2)
~~~

打包：source/launcher_app.cs 编译成 stub，tools/repack_exe.py 把 payload.zip 塞进 exe 尾部，首次运行自解到 %LOCALAPPDATA%\ZhuPaoAI\<版本>；单实例、托盘常驻、关窗即退（详见 打包说明.md）。

---

## 下载与安装

完整程序在 [Releases · v1.32.0](https://github.com/526367064jx-glitch/zhupao-ai-text-knowledge-base/releases/tag/v1.32.0) 提供。

程序单文件 3.14 GiB，超过 GitHub 单资产 2 GiB 上限，因此按 **1.5 GiB** 切成 3 卷发布：

| 资产 | 大小 |
|---|---|
| zhupao-ai-text-kb-v1.32.0.exe.part01 | 1,610,612,736 B (1.5 GiB) |
| zhupao-ai-text-kb-v1.32.0.exe.part02 | 1,610,612,736 B (1.5 GiB) |
| zhupao-ai-text-kb-v1.32.0.exe.part03 | 149,322,567 B (142 MiB) |

三卷下载到同一目录后拼合（Windows PowerShell，无需第三方工具）：

```powershell
$out = "助跑AI 文本知识库.exe"
$fs  = [System.IO.File]::Create((Join-Path $PWD $out))
foreach ($p in Get-ChildItem -Filter "*.exe.part*" | Sort-Object Name) {
  $in = [System.IO.File]::OpenRead($p.FullName)
  $in.CopyTo($fs)
  $in.Close()
}
$fs.Close()
(Get-FileHash $out -Algorithm SHA256).Hash   # 应为 226E207A…00BC5
```

拼合结果应为 **3,370,548,039 字节**，SHA256 `226E207AFB15A48996415A759A4EE5BE816B6530D8C4632ACA41B10CBBA00BC5`。
分卷与拼合的完整说明见 Release 内的 `MERGE-GUIDE_v1.32.0.md`。

> 本仓库只含源码与文档，不含运行时（包含 Python、ffmpeg、yt-dlp、faster-whisper 模型、node 等约 3 GB），运行时已打包在上面那个 exe 里。

---

## 快速开始

1. 下载并拼合 Release 分卷，得到 助跑AI 文本知识库.exe，双击运行（Windows 10/11，自解压后自带 WebView2 与内置运行时，无需安装 Python）
2. 左侧「文本库」→ 拖文件 / 导入网页 / 加文件夹扫描
3. 看中一篇 → 「AI 穿透」（或全选「批量穿透」）→ 内容变成结构化知识点
4. 左侧「知识树 / 知识轮盘」→ 看领域、主题、知识点三层网络
5. 点任意知识点 → 看主张、证据、**原文回读**、相关串联、发散问题
6. 侧栏「产出资产包」→ 一键导出整库（可直接拖进 Obsidian / Notion / 飞书 / 腾讯文档）

想接第三方 AI 客户端：运行 启动MCP服务.bat 或在设置里开启 MCP，按 docs/MCP多平台接入指南.md 配置。

---

## 文档

| 文档 | 内容 |
|---|---|
| docs/技术白皮书_本地数据库与知识串联.md | 全部表结构、字段语义、7 段穿透链路、串联算法、增量与去重机制 |
| docs/功能完全手册.md | 每个界面与按钮怎么用、参数含义、产出落在哪 |
| docs/竞品对比_为什么不是又一个Obsidian.md | 与 Obsidian / Notion / Logseq / Roam / Heptabase / flomo / NotebookLM / Readwise / AnythingLLM 逐项对比 |
| CHANGELOG.md | v1.0 → v1.32.0 全量变更记录（546 行，含每次实测数据） |
| docs/ | 各版本迭代说明：MCP 接入、去重、一键拆解、强制分类与串联、增量记忆、知识轮盘 1:1 复刻等 |

---

## 已知边界

- 仅 Windows（WebView2 壳 + .NET 启动器）；核心 Python 服务本身可跨平台，界面壳不可。
- 转写依赖 faster-whisper + ffmpeg + yt-dlp 三件套，首次使用需模型下载（engines/models）。
- AI 穿透质量取决于所配模型；不配模型时走离线规则引擎，结构化程度下降但流程不断。
- 向量检索需本地 node 运行时（运行环境\node-v22.14.0-win-x64 已内置），首次建索引较慢。

---

**版本**：1.32.0 ｜ **更新**：2026-12-30 ｜ **许可**：私有项目
