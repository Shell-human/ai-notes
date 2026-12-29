# AI Notes

工程级个人笔记系统：以 Obsidian 兼容的 Markdown 文件库为唯一事实来源（canonical），由 AI Agent 维护，内置遵循 Apple HIG / Liquid Glass 美学的 Web 视图。

**原则：简洁 + 高效 + 能长期运行。** 文件为准，界面只是视图。任何同步都不许静默丢数据或静默分叉。

[English](README.md) | 简体中文

## 目录结构

```
00-inbox/       收件箱——快速记录，定期归档
10-notes/       常青笔记
20-projects/    项目
30-people/      人物
90-templates/   笔记 / 项目 / 人物模板
.vault-tools/
  vault.py      CLI 入口（零第三方 Python 依赖）
  ai_notes/     模块化核心引擎：解析、增量索引、校验、三路合并、检索、图谱、HTTP 服务
  web/          Apple HIG & Liquid Glass Web 视图（零外部 CDN 依赖）
  commit.sh     工程级提交流水线：校验 -> 冲突检查 -> manifest -> commit
  export.sh     全量打包备份（含 Git 历史、归档校验与 SHA-256 校验和）
  tests/        单元测试、三路合并状态机测试、API 集成测试与 WCAG 对比度审计
ARCHITECTURE.md 同步语义、数据规范、性能架构与界面设计规范
INDEX.md        总索引，[[双向链接]]
```

## 核心特性

- **Obsidian 兼容的规范 Markdown**：支持 YAML frontmatter（`title` / `tags` / `aliases` / `created` / `updated`）、忽略代码块与注释的 `[[双向链接]]` 解析、完整中英混排支持、原子写盘（`临时文件 + fsync + os.replace`）。
- **增量索引与严格校验**：`stat (mtime_ns, size)` + SHA-256 双级缓存，轻松扩展至万篇以上规模；校验 frontmatter、ISO 日期、标题/别名唯一性、断链、自链与分片阈值。
- **完整四态三路合并与 30 天回收站（`.trash/`）**：在 `active / trashed / purged / absent` 四态上对比 `base / vault / view`。删除默认软删除至 Obsidian 兼容的 `.trash/` 保留 30 天（支持撤销、手动恢复、到期自动清理与彻底删除）；软删除 vs 编辑、彻底删除 vs 离线编辑均显式触发 `409 Conflict` 保留双方，绝不静默丢数据。
- **内置 Apple HIG / Liquid Glass Web 视图**：
  - 严格双层材质分层：仅悬浮控制层（侧边栏、顶部工具栏、窄屏标签栏）使用 Liquid Glass，正文、列表、卡片与弹窗均使用语义不透明表面。
  - 自适应响应式布局：窄屏（`< 900px`）底部悬浮标签栏 + 分组列表，宽屏（`>= 900px`）三栏分屏工作区。
  - 浅色与深色模式全部文本对比度通过 WCAG ≥ 4.5:1 自动化校验；跟随系统外观与无障碍偏好（减弱动态效果、降低透明度、增强对比度）。
  - 支持全文检索、`⌘K` 模糊命令面板、编辑态 `[[` 标题与 `#` 标签自动补全、未保存离开保护与 `localStorage` 草稿恢复、改标题全库自动更新双向链接、图片粘贴/拖拽至 `attachments/`、有界 k-hop 邻居图谱、反向链接检查器、收件箱归档、30 天回收站及可视化冲突解决面板。

## 快速开始

```bash
# 启动本地 Apple HIG Web 视图（http://127.0.0.1:8765）
python3 .vault-tools/vault.py serve --open

# 导出单文件静态 HTML 快照（可离线打开或静态托管）
python3 .vault-tools/vault.py build-web --out dist/index.html

# 文件库维护与 Agent 工作流（支持 --json 结构化输出）
python3 .vault-tools/vault.py validate --strict
python3 .vault-tools/vault.py new "系统设计笔记" --folder 00-inbox --tags architecture
python3 .vault-tools/vault.py archive 00-inbox/系统设计笔记.md --to 10-notes
python3 .vault-tools/vault.py rename 10-notes/系统设计笔记.md "分布式系统设计"
python3 .vault-tools/vault.py attach /path/to/diagram.png
python3 .vault-tools/vault.py search "three-way merge"
python3 .vault-tools/vault.py graph --center Architecture --depth 2 --limit 40
python3 .vault-tools/vault.py stats
python3 .vault-tools/vault.py conflicts
python3 .vault-tools/vault.py trash list
python3 .vault-tools/vault.py trash delete 10-notes/系统设计笔记.md
python3 .vault-tools/vault.py trash restore 10-notes/系统设计笔记.md
python3 .vault-tools/vault.py trash purge --expired

# 运行测试套件、规模基准、提交流水线与全量备份
python3 .vault-tools/tests/test_vault.py
python3 .vault-tools/vault.py bench --count 1000
.vault-tools/commit.sh "my change"
.vault-tools/export.sh
```

目录可直接用 Obsidian 打开，保持 100% 标准 vault 兼容。

## License

MIT
