---
title: 架构
tags: [系统]
created: 2026-01-01
updated: 2026-01-01
---

# AI Notes — 工程架构

## 设计原则
简洁+高效+能长期运行。文件库 canonical，Space 是视图+入口。任何同步都不许静默丢数据或静默分叉。

## 组件
- **Vault**（本目录）：Markdown + frontmatter + `[[wikilink]]`，Git 版本历史，Obsidian 兼容
- **Index**（.vault-tools/vault.py）：增量索引（hash 缓存）、校验（断链/重名/缺 frontmatter）
- **Manifest**（.vault-manifest.json）：每篇笔记上次同步的 hash，three-way merge 的 base
- **Space**（ai-notes）：视图层，存 base_hash 做 three-way merge，冲突显式标记
- **Sync**：每日 cron + 手动触发；同步前先对账，差异先合并进文件并提交，再收敛

## 同步语义（three-way merge）
每篇笔记比较三份：base（上次同步）、vault（文件）、space（视图）。
- 只有一边变 → 接受变的那边，更新 base
- 两边都变且不同 → **冲突**：两版都保留、显式标记、等合并，绝不静默覆盖或静默分叉
- 一边删、一边改 → 冲突；两边都删 → 删除
设计教训：只防覆盖不够——不写回、不合并的同步会让分叉静默存在，且视图改过的笔记之后文件更新再也进不来。three-way merge 即为修复。

## 数据规范
- frontmatter 必填：title / tags / created / updated；title 全库唯一（链接目标）
- 文件夹：00-收件箱 10-笔记 20-项目 30-人物 90-模板；单文件夹过千按年份分片
- 提交流程：validate → build index → git commit（环境不运行 git hooks，靠 commit.sh 串联）

## 规模与性能（实测）
- 10,008 篇：首次索引 2.8s，增量 1.6s，全文扫描 0.3s，图谱边构建 0.26s
- 图谱视图：默认邻居视图+标签过滤，不全图硬画

## 备份与恢复
- .vault-tools/export.sh 打包全库+Git 历史；恢复 = 解包即用，Obsidian 可直接打开
- 重要导出定期拿走，不要把任何单一云端当唯一备份
