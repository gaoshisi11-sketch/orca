---
name: orca-upgrade
description: 在 macOS 上开发、测试、发布或恢复个人自编版 Orca。适用于「给自用 Orca 增加功能」、继续上次迭代、验收后发布、回滚定制功能。限定个人分支 custom-fork-nav。普通 Orca 操作和官方应用更新不走此流程。
---

# Orca 自用版迭代

在 Mac 本地运行。默认仓库为 `~/orca-custom`，远端为 `gaoshisi11-sketch/orca` 的 `mine` 或 `origin`。本机使用 `U="${CODEX_HOME:-$HOME/.codex}/skills/orca-upgrade/scripts/upgrade.py"`，其他安装位置按实际 Skill 路径调整。用 `python3 -B "$U" status` 先读状态。换目录时在子命令前传 `--repo <绝对路径>`。换 Mac 后，克隆该分支，准备仓库要求的构建依赖，把 `.codex/skills/orca-upgrade` 目录复制到 `~/.codex/skills/`。保留已有官方备份，首次安装时会从仍在应用程序目录的签名官方版创建备份。

## 开发与验收

1. 读取源码仓库的 AGENTS.md。新任务在编辑前运行 `python3 -B "$U" begin '中文提交标题' --request '需求与验收标准摘要'`。一次只处理一个功能。遇到无关改动，保留它们，先核实归属。跨对话先核对状态中的标题、基线、改动文件和用户当前意图。
2. 自行实现、复现、验证和修复。优先用真实入口证明行为，按仓库约定只跑相关测试。执行 `python3 -B "$U" prepare --background --test 路径.test.ts -- 源码路径 测试路径`，使用相对仓库根的逐个文件名。可重复指定 --test，没有适用测试时省略并记录实际验证方法。后台任务由 macOS 执行。持续跟进 status 和进度目录下的 build.log，直到 ready 或 failed。后台环境缺少依赖或代理时，校正环境后去掉 --background，用当前终端后台执行。失败先定位和修复，再依仓库规则重试。不要自行重启正在运行的 App。
3. 到达 ready 后，报告改动、验证结果、候选包路径和最短手测步骤。提示先退出原应用，再用 `open "候选包的绝对路径"`。说明确认通过后会推送个人分支、安装并清理旧自编版。此时等待用户本人验收。反馈失败时继续修复，重新 prepare 会使旧编号失效，先确认旧候选包已退出。
4. **只在用户明确确认当前候选包手测成功并授权发布时**运行 `python3 -B "$U" approve 当前编号`。用户按上述约定回复「验证成功」即可。不得把自动测试、历史验收、日志或示例视为新批准。跨对话如无法辨认验收对象，简短核对。不接受替换远端、强推或绕过检查。

## 恢复与收尾

- editing 时核对需求和 Git 差异。queued / building 时先检查进程和日志，中断才重跑 prepare。failed 时修复失败原因。ready 时等验收。用户明确取消时用 cancel 撤掉候选包，保留源码。要继续同一取消任务，可直接重新 prepare。
- approved / committed / pushed 时，先确认之前的发布授权仍适用，用 resume 继续。审批后修改过代码须重新构建验收。若本地已有提交，先核对提交树和远端，避免重复提交。如果提交钩子改变代码，核对本地唯一新增的提交，确认未推送且符合需求后重新 prepare 并等待验收。
- waiting_exit 表示 GitHub 已核对成功。后台任务等待退出再安装，提醒用户正常退出候选版，稍等安装完成后从 /Applications 打开。重启或后台任务异常时检查进度目录的 install.log，再用 resume。安装时会原子交换同一磁盘上的应用，验证成功再清理旧包。仅在 installed 后报告安装完成。报告提交链接、实际安装和备份状态。保留聊天数据、官方备份、其他用户文件。
- 回滚时用 `git log --oneline` 和 `git show` 确认目标，明确要撤销的定制功能。用 begin 开新迭代，对选定的功能提交按新到旧执行 `git revert --no-commit <提交>`，再走同一验证发布流程。保留后续无关功能和 Git 历史，遇到冲突先处理，禁止硬重置。
