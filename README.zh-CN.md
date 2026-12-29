<div align="center">

# AI Notes

**面向「人 + AI Agent」协同维护的工程级本地优先 Markdown 知识库 —— 100% 兼容 Obsidian，内置零外部依赖的 Apple HIG & Liquid Glass Web 视图。**

*简洁 · 高效 · 经得起多年运行。*

[![Validate](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml/badge.svg)](https://github.com/Shell-human/ai-notes/actions/workflows/validate.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-0071ec)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-34c759)
![WCAG AA 4.5:1](https://img.shields.io/badge/Contrast-WCAG_AA_%E2%89%A5_4.5:1-166d2d)
![License MIT](https://img.shields.io/badge/License-MIT-8e8e93)

[English](README.md) · 简体中文

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/assets/preview-dark.png">
  <source media="(prefers-color-scheme: light)" srcset=".github/assets/preview-light.png">
  <img alt="AI Notes — Apple HIG & Liquid Glass 三栏 Web 视图预览" src=".github/assets/preview-light.png" width="100%">
</picture>

</div>

---

## 核心原则

1. **文件即唯一事实来源（Canonical）。** 纯文本 Markdown、YAML frontmatter、`[[双向链接]]` 与 Git 历史就是你的全部资产；无论是 Obsidian、内置 Web 视图还是云端 Space，都只是可替换的视图层。
2. **绝不静默丢数据或静默分叉。** 每次编辑、软删除、彻底清理与标题重命名都经过确定性的四态 **三路合并（Three-Way Merge）**（`base / vault / view`）；并发冲突一律返回 `409 Conflict` 并完整保留双方版本。
3. **零依赖、零锁定。** 后端仅依赖 Python 3.11+ 标准库，前端为原生 HTML/CSS/ES 模块、零外部 CDN 字体与脚本；多年后解压任意备份，依然能直接用 Obsidian 打开。

---

## 核心特性

| 模块 | 能力说明 |
| --- | --- |
| **Obsidian 规范文件库** | 支持 YAML frontmatter（`title` / `tags` / `aliases` / `created` / `updated`）、自动跳过代码块与注释的 `[[双向链接]]`、中英混排全文解析，以及原子写盘（临时文件 + `fsync` + `os.replace`）。 |
| **四态三路合并** | 通过 `.vault-manifest.json` 追踪 `active / trashed / purged / absent` 四种生命周期状态；双边编辑、软删 vs 编辑、彻底删除 vs 离线编辑均显式进入冲突队列保留双方。 |
| **30 天「最近删除」** | 采用 Obsidian 原生 `.trash/` 软删除目录，保留 30 天、支持删除后一键 `Undo`、只读预览、防重名/防覆盖安全恢复、到期自动清理与彻底删除墓碑。 |
| **安全改标题与全库联动** | 改标题时原子更新全库正文中的 `[[旧标题]]`、`[[旧标题#锚点]]`、`[[旧标题|别名]]`，严格避开代码块，并在引用笔记发生并发编辑时转入冲突队列，绝不静默覆盖。 |
| **Apple HIG Web 视图** | 宽屏（`>= 900px`）三栏分屏、窄屏（`< 900px`）`34pt` 大标题与底部悬浮 4 标签栏；全视图常驻紧凑 `Sync` 按钮与侧栏底部单行同步状态、多选批量移动/删除（支持一键 Undo）、`⌘K` 模糊命令面板、`[[`/`#` 补全、逐字节原样源码编辑器（防 YAML `---` 被智能标点改写）、未保存保护与草稿恢复，以及 `760×420` 等比有界邻居图谱。 |
| **图片附件管理** | 支持粘贴、拖拽或按钮选择上传 PNG / JPEG / GIF / WebP 至 `attachments/`；同时校验扩展名与文件魔数（拒绝 SVG 防 XSS）、限制 10 MiB、重名自动追加 `-2`/`-3` 后缀，阅读态原生渲染 `![[image.png]]`。 |
| **大规模性能与校验** | 单趟 `stat (mtime_ns, size)` + SHA-256 双级增量索引、严格元数据/日期/重名/断链校验，以及 `build-web` 单文件离线 HTML 导出。 |

---

## 快速开始

### 1. 启动内置 Apple HIG Web 视图

```bash
git clone https://github.com/Shell-human/ai-notes.git
cd ai-notes
python3 .vault-tools/vault.py serve --open
```

默认监听本地回环 `http://127.0.0.1:8765/`（启动日志输出完整可点击 `http://<IP>:<端口>/` 地址，内置 Origin CSRF 校验与严格 CSP 响应头）。

### 2. 直接用 Obsidian 打开

在 Obsidian 中选择「打开本地仓库」直接指向本目录即可；`.obsidian/app.json` 已预配置好 `00-inbox/`、`attachments/`、`.trash/` 与 `alwaysUpdateLinks`。

### 3. 导出单文件离线快照

```bash
python3 .vault-tools/vault.py build-web --out dist/index.html
```

生成包含完整样式、交互逻辑、笔记索引与内联图片附件的单文件 HTML，无需任何后端即可离线浏览或托管。

---

## 同步与生命周期语义

```mermaid
flowchart LR
  Base[".vault-manifest.json<br/>（同步基线）"] --> Merge{"四态三路合并<br/>(active/trashed/purged/absent)"}
  Vault["规范 Markdown 文件<br/>+ .trash/"] --> Merge
  View["Web 视图 / Space<br/>(base_hash + 变更)"] --> Merge
  Merge -->|仅单边修改| Write["原子写盘<br/>+ 推进基线"]
  Merge -->|双边修改且不一致| Conflict["HTTP 409 Conflict<br/>保留双方 + Unified Diff"]
  Conflict --> Resolve["显式裁决<br/>保留文件 · 保留视图 · 合并保存"]
```

- **单边变更**（编辑、移入 `.trash/`、恢复、彻底清理）→ 自动原子收敛并更新 `.vault-manifest.json`。
- **双边编辑**、**软删除 vs 编辑**、**彻底删除 vs 旧基线离线编辑** → 统一触发 `409 Conflict`，保留双方版本与行级 diff 至 `.vault-state/conflicts.json`。
- **改标题并发保护** → 目标文件 `base_hash` 过时直接拒写（零文件改动）；引用笔记若并发变更则转入显式冲突，不静默覆写。

完整协议与数据规范见 [ARCHITECTURE.md](ARCHITECTURE.md)。

---

## CLI 与 AI Agent 工作流

全部子命令均支持 `--json` 结构化输出，方便 AI Agent 直接编排。

| 命令 | 说明 |
| --- | --- |
| `vault.py serve [--port 8765] [--open]` | 启动本地 Apple HIG Web 视图与 REST API |
| `vault.py validate [--strict]` | 校验 frontmatter、ISO 日期、标题/别名唯一性与 `[[双向链接]]` |
| `vault.py build [--verify-hashes]` | 增量重建 `.vault-index.json` |
| `vault.py manifest` | 刷新 `.vault-manifest.json` 三路合并基线 |
| `vault.py sync` | 立即对账本地磁盘变更与 `.trash/` 并推进基线（与 Web `Sync` 按钮同语义） |
| `vault.py new "标题" --folder 00-inbox --tags a,b` | 按规范 frontmatter 新建笔记并校验标题唯一 |
| `vault.py archive <path> --to 10-notes` | 将收件箱笔记归档至目标目录 |
| `vault.py rename <path> "新标题" [--rename-file]` | 改标题并全库原子更新 `[[双向链接]]` |
| `vault.py attach /path/to/image.png` | 校验并存入图片至 `attachments/` |
| `vault.py search "关键词" [--folder ...] [--tag ...]` | 中英文加权全文与元数据检索 |
| `vault.py graph --center "笔记标题" --depth 2 --limit 40` | 构建有界 k-hop 邻居图谱 |
| `vault.py trash list \| delete \| restore \| purge` | 管理 30 天回收站（`.trash/`） |
| `vault.py conflicts` / `vault.py resolve <path> --strategy ...` | 查看或裁决未解决的三路合并冲突 |
| `vault.py stats` / `vault.py bench --count 1000` | 输出库健康概览或运行规模基准测试 |

### Web 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `⌘K` / `Ctrl+K` | 打开 Spotlight 风格命令面板（模糊搜索笔记 + 快速跳转/操作） |
| `N` / `E` / `⌘S` | 新建笔记 / 编辑当前笔记 / 保存修改 |
| `[[` / `#` | 编辑器内触发笔记标题与已有标签自动补全（`↑↓`、`Enter`/`Tab`、`Esc`） |
| `/` / `I` / `⌘\` / `⇧⌘\` | 聚焦列表搜索 / 切换右侧检查器 / 折叠最外层侧栏 / 折叠中间列表栏 |

---

## 目录结构与实测性能

```text
ai-notes/
├── 00-inbox/          收件箱：快速记录，定期归档
├── 10-notes/          常青笔记
├── 20-projects/       进行中与已归档项目
├── 30-people/         人物与协作记录
├── 90-templates/      笔记 / 项目 / 人物模板
├── attachments/       校验后的图片附件目录（首次上传自动创建）
├── .trash/            30 天「最近删除」目录（Obsidian 原生兼容）
├── .vault-tools/
│   ├── vault.py       CLI 入口（零第三方依赖）
│   ├── ai_notes/      模块化 Python 核心（解析、索引、三路合并、回收站、附件、HTTP 服务）
│   ├── web/           Apple HIG & Liquid Glass Web 视图
│   ├── commit.sh      工程级提交流水线：校验 -> 冲突门禁 -> manifest -> git commit
│   ├── export.sh      全量打包备份（含 Git 历史）+ 归档自检 + SHA-256 校验和
│   └── tests/         35 项单元、三路合并、批量操作、Markdown 渲染、API、安全与 WCAG 对比度自动化测试
├── ARCHITECTURE.md    系统架构文档：同步语义、冲突矩阵与规范（不计入用户笔记）
└── INDEX.md           系统地图文档（不计入用户笔记）
```

**规模实测**（`python3 .vault-tools/vault.py bench --count 1000`，Apple Silicon）：
- **1,000 篇**：首次索引 `45.9 ms` · 增量索引 `18.7 ms` · 全文搜索 `22.7 ms` · 2 跳邻居图谱 `0.3 ms`
- **万篇以上**：单趟 `stat + hash` 缓存保持亚秒级增量更新；图谱始终按有界 k-hop 上限渲染，避免全图卡顿。

---

## Apple HIG 审美与无障碍规范

Web 视图严格遵循 [`dickwu/apple-design-skill`](https://github.com/dickwu/apple-design-skill)（Apple Human Interface Guidelines）：

- **严格双层材质边界**：Liquid Glass（`backdrop-filter`）仅用于悬浮控制层（侧边栏、顶部工具栏、窄屏底部标签栏）；正文阅读区、分组列表、图谱卡片与所有弹窗均使用不透明语义表面。
- **全量对比度自动化校验**：27 项语义色 token 与全部浅/深文字组合在 CI 中自动校验，确保 **WCAG ≥ 4.5:1**。
- **尊重系统无障碍偏好**：自动跟随系统深浅外观（不额外提供应用内深浅切换开关），完整响应 `prefers-reduced-motion`、`prefers-reduced-transparency`、`prefers-contrast: more`，所有交互控件命中区 ≥ `44×44 px`。

---

## 测试与备份

```bash
# 运行全部 35 项测试（解析、索引、三路合并、回收站、改名、批量操作、Markdown 渲染、附件、API、安全与 WCAG 审计）
python3 .vault-tools/tests/test_vault.py

# 工程级提交流水线（严格校验 -> 冲突门禁 -> 刷新 manifest -> git commit）
.vault-tools/commit.sh --strict "描述你的本次更新"

# 一键全量备份（含完整 Git 历史与 SHA-256 校验和）
.vault-tools/export.sh
```

## License

[MIT](LICENSE)
