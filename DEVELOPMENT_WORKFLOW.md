# 彼岸机器人 Git 分支开发与合入规范

> 本文档与 [AGENTS.md](./AGENTS.md) 配套生效，适用于本仓库（`bian-avatar-hardware`）及相邻正式固件仓库（`xiaozhi-esp32`）。

## 1. 核心原则

- **禁止直接在 `main` 分支开发或提交**，禁止 `git push --force` 覆盖主线历史。
- **每次任务必须从最新的 `origin/main` 拉出独立分支**，在分支上完成修改与验证后，再通过 Pull Request 或合并提交（`--no-ff`）合入 `main`。
- **代码合入、服务部署、机器人 OTA 三者状态分开记录与汇报**，避免混淆。

## 2. 标准开发流程

```bash
# 1. 检查工作区并同步最新主线（保留用户未提交的改动）
git status
git fetch origin main

# 2. 基于 origin/main 创建独立任务分支
git checkout -b codex/<任务名> origin/main

# 3. 在任务分支完成修改、检查差异并运行相关验证
git diff

# 4. 仅暂存并提交本次任务文件（严禁提交凭据、私有配置、录音、临时产物）
git add <本次任务文件>
git commit -m "<type>(<scope>): <简洁描述>"

# 5. 推送任务分支到 GitHub
git push -u origin codex/<任务名>

# 6. 合入前再次同步主线，通过 PR 或 --no-ff 合并提交合入 main
git fetch origin main
git checkout main
git pull --ff-only origin main
git merge --no-ff codex/<任务名> -m "Merge branch 'codex/<任务名>' into main"
git push origin main

# 7. 核对远端主线已包含本次合入提交
git log -n 3 --oneline --graph origin/main
```

## 3. 多工程协作要求

| 工程目录 | 职责 | 分支与同步要求 |
| :--- | :--- | :--- |
| `bian-avatar-hardware` | 硬件原型、测试、文档、服务端与 App 源码副本 | 严格执行 `origin/main` ➔ `codex/<任务名>` ➔ 合入 `main` |
| `xiaozhi-esp32` | ESP32-S3 正式固件（ESP-IDF v6.1） | 同样执行 `origin/main` ➔ `codex/<任务名>` ➔ 合入 `main` |
| `xiaozhi-server` / `bian-app` | 本地与云端实际运行的服务端与前端代码 | 修改前核实源码归属，改动后同步更新 `bian-avatar-hardware` 中对应副本并通过任务分支合入 `main` |

## 4. 每次合入后的汇报清单

每次任务结束时必须明确汇报：
1. **任务分支名**（如 `codex/<任务名>`）与 **合入提交记录**（`main` 上的 Merge Commit SHA）。
2. **验证结果**（本地/云端接口、设备连接、测试命令结果，明确标注未验证项或阻塞项）。
3. **三项状态分别说明**：代码合入 GitHub `main` 状态 / 服务端部署状态 / 机器人 OTA 状态。
