# AI Notes

工程级个人笔记系统：Obsidian 兼容的 Markdown 文件库为 canonical，由 AI agent 维护，上面盖一层 Web 视图。

**原则：简洁 + 高效 + 能长期运行。** 文件为准，界面只是视图。任何同步都不许静默丢数据或静默分叉。

[English](README.md) | 简体中文

## 结构

```
00-inbox/     收件箱——往里扔，agent 归档
10-notes/     笔记
20-projects/  项目
30-people/    人物
90-templates/ 模板
.vault-tools/ 索引 / 校验 / manifest / 提交流水线 / 测试 / 导出
ARCHITECTURE.md  同步语义、数据规范、规模实测
INDEX.md      总索引，[[双向链接]]
```

## 怎么工作

- 笔记是 Markdown + frontmatter（`title` / `tags` / `created` / `updated`）+ `[[双向链接]]`，标题全库唯一、是链接目标。**标题、正文、标签中英混排都支持**，链接解析对 CJK 无特殊限制。
- Agent 维护文件库：归档收件箱、打标签、补链接、校验、提交。收件箱不许堆积。
- Git 是版本历史。`.vault-tools/commit.sh` 一条流水线：validate → 索引 → manifest → commit。
- Web 视图渲染文件夹、搜索、标签、反向链接、邻居图谱。视图与文件库之间是 **three-way merge**（base / 文件 / 视图）：单边改自动收敛，双边改显式报冲突、两版都保留。见 ARCHITECTURE.md。
- 万篇规模实测：首次索引约 2.8 秒，增量约 1.6 秒，全文扫描约 0.3 秒。

## 快速开始

```bash
python3 .vault-tools/vault.py validate    # 断链 / 重名 / frontmatter 校验
python3 .vault-tools/tests/test_vault.py  # 冒烟测试
.vault-tools/commit.sh "my change"        # 校验 + 索引 + manifest + git 提交
.vault-tools/export.sh                    # 打包备份（含 Git 历史）
```

目录可直接用 Obsidian 打开，就是标准 vault。

## License

MIT
