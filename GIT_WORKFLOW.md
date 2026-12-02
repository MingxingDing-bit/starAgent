# Git 工作流规范（starAgent）

本文档约定本仓库的分支管理、提交规范与合并流程，覆盖从首次建仓到日常协作的完整流程，目标是让 `main` 始终可构建、可回滚、可审计。

> 仓库信息：`Public`，仓库名 `starAgent`，默认分支 `main`，远程 `origin` 使用 HTTPS 协议。

---

## 一、首次初始化（一次性操作）

### 1. 登录 gh CLI

```bash
gh auth login
```

按提示选择：`GitHub.com` → 协议选 `HTTPS` → 认证方式选浏览器或粘贴 token。

验证登录成功：

```bash
gh auth status
```

### 2. 创建 `.gitignore`

提交前先忽略本机状态、密钥、日志、数据卷与模型权重（本仓库已有，勿删）：

```gitignore
# IDE
.idea/

# 本地 Claude 配置
.claude/settings.local.json

# Python
__pycache__/
*.py[cod]
.venv/
venv/

# 环境变量（含密钥，严禁提交）
.env
*.env
!.env.example

# 日志
logs/
*.log

# 本地模型权重与 Docker 数据卷
backend/app/bge-m3/
docker/models/
docker/*_data/
```

### 3. 首次提交并建远程仓库

```bash
git init
git add .
git commit -m "chore: 初始化项目"
gh repo create starAgent --public --source=. --remote=origin --push
```

若上一步未自动推送，分步执行：

```bash
gh repo create starAgent --public --source=. --remote=origin
git push -u origin main
```

> `-u`（`--set-upstream`）把本地 `main` 与 `origin/main` 关联，之后日常推送只需 `git push`。

---

## 二、分支模型与命名

采用**主干 + 短生命周期功能分支**（GitHub Flow 变体）：`main` 是唯一长期分支，所有工作从 `main` 切出，完成后合并回 `main`。

| 分支前缀 | 用途 | 示例 |
|---|---|---|
| `feature/` | 新功能 | `feature/vpn-approval-flow` |
| `bugfix/` | 缺陷修复 | `bugfix/approval-double-click` |
| `hotfix/` | 线上紧急修复（从 `main` 切出，优先合并） | `hotfix/token-expiry` |
| `refactor/` | 重构 | `refactor/driver-unify` |
| `docs/` | 文档 | `docs/git-workflow` |
| `codex/` | 探索性/原型分支（本仓库已有 `codex/postgresql-models`） | `codex/postgresql-models` |

命名规则：**小写 + 短横线分隔**，语义清晰、不写人名或日期，长度 < 40 字符。

`main` 应设置为**受保护分支**（见 [第六节](#六企业级规范)），禁止直接 push。

---

## 三、创建功能分支

每次开始一项新工作，先切出独立分支，不要直接在 `main` 上提交。

```bash
# 1. 切到 main 并同步最新
git checkout main
git pull --ff-only origin main

# 2. 创建并切换到新分支（一次完成）
git checkout -b feature/vpn-approval-flow

# 3. 推送到远程并建立上游跟踪（首次 push 时）
git push -u origin feature/vpn-approval-flow
```

要点：
- 一个分支只做**一件事**（一个功能 / 一个修复），避免大杂烩提交，方便 review 和回滚。
- 分支应尽早推送到远程，既是备份，也方便他人协作或提前 review。

---

## 四、日常开发与提交

### 4.1 提交前的检查

```bash
git status                 # 查看工作区状态
git diff                   # 查看未暂存的改动
git diff --staged          # 查看已暂存的改动
```

### 4.2 暂存与提交

**只暂存与本次改动相关的文件**，不要无脑 `git add .`（会把 `.env`、日志、构建产物等一并带入）。

```bash
git add <具体文件或目录>    # 如 git add backend/app/core/config.py
git commit -m "feat: 支持 VPN 权限审批流"
```

### 4.3 提交信息规范（Conventional Commits）

提交信息采用 `type(scope): subject` 结构，首行不超过 50 字符，主体可选。

```text
feat(auth): 校验签名 JWT 的 issuer 与 audience

- 拒绝请求体中的伪造 employee_id
- 新增 get_current_employee 依赖
```

| type | 含义 |
|---|---|
| `feat` | 新功能 |
| `fix` | 缺陷修复 |
| `docs` | 文档变更 |
| `refactor` | 重构（不改变外部行为） |
| `test` | 测试相关 |
| `chore` | 构建、依赖、配置等杂项 |

> 规则：`type` 必须小写；`subject` 用祈使句（"支持…"而不是"已支持…"）；不要以句号结尾。

### 4.4 推送到远程

```bash
git push        # 已建立上游跟踪时直接 push
```

---

## 五、合并分支

合并有两种主流方式，按场景选择：

### 5.1 Pull Request（推荐，多人协作 / 需要 review）

1. 推送功能分支后，在 GitHub 上创建 PR：
   ```bash
   # 推送后 GitHub 会提示 PR 链接，或手动访问
   # https://github.com/<org>/<repo>/compare/main...feature/vpn-approval-flow
   ```
2. 设置 reviewer、通过 CI 后合并。合并策略通常选 **Squash and merge**（把分支多个提交压成一个干净的提交进入 `main`）。

### 5.2 本地合并（个人仓库 / 快速合并）

**Fast-forward（线性历史，推荐）**——`main` 没有分叉时：

```bash
git checkout main
git pull --ff-only origin main                          # 确保 main 最新
git merge --ff-only feature/vpn-approval-flow           # 线性前进，不产生合并提交
git push origin main
```

**Merge commit（保留分支痕迹）**——需要明确记录"这是一次合并"时：

```bash
git checkout main
git pull --ff-only origin main
git merge --no-ff feature/vpn-approval-flow             # 强制生成合并提交
git push origin main
```

### 5.3 合并后清理

功能分支合入 `main` 后，删除远程和本地分支，避免仓库堆积僵尸分支：

```bash
git push origin --delete feature/vpn-approval-flow   # 删远程
git branch -d feature/vpn-approval-flow              # 删本地（-d 要求已合并；-D 强制删）
```

---

## 六、企业级规范

1. **保护分支**：在 GitHub 仓库 `Settings → Branches → Branch protection rules` 为 `main` 开启：
   - 禁止直接 push（`Require a pull request before merging`）
   - 要求至少 1 人审批（`Require approvals`）
   - 要求 CI 通过（`Require status checks to pass`）
   - 要求线性历史（`Require linear history`，配合 `--ff-only`）
2. **Code Review**：任何进入 `main` 的改动都应经过他人 review，重点看安全、事务边界、回滚能力。
3. **CI / 测试**：push 或 PR 触发自动化测试；测试失败不得合并。
4. **敏感信息**：`.env`、密钥、模型权重、数据卷一律不得提交（已写入 `.gitignore`）。密钥一旦误提交，视为泄露，立即轮换并清理历史。
5. **提交原子性**：一个提交对应一个可独立回滚的逻辑单元，不要混合无关改动。

---

## 七、冲突处理与回滚

### 7.1 解决冲突

```bash
git merge feature/vpn-approval-flow   # 冲突时 Git 会标记冲突文件
git status                            # 查看冲突文件列表
# 手动编辑冲突文件，删除 <<<<<<< / ======= / >>>>>>> 标记
git add <冲突文件>
git commit                            # 完成合并提交
```

### 7.2 放弃本地改动 / 撤销

```bash
git restore <file>                    # 丢弃某文件未暂存的改动
git restore --staged <file>           # 取消暂存（不丢工作区内容）
git revert <commit>                   # 用新提交撤销某提交（安全，不改写历史）
git reset --soft HEAD~1               # 撤销最近一次提交，保留改动在暂存区
```

> **危险操作**（`reset --hard`、`push --force`、`checkout .`）会丢弃工作，除非明确需要，否则不要使用，且绝不对 `main` 使用 `push --force`。

### 7.3 回滚已合并的问题提交

```bash
git revert <问题提交>      # 保留历史、可审计
git push origin main
```

---

## 八、常用命令速查

| 目的 | 命令 |
| --- | --- |
| 查看改动状态 | `git status` |
| 查看提交历史 | `git log --oneline` |
| 查看远程地址 | `git remote -v` |
| 拉取远程更新（仅快进） | `git pull --ff-only` |
| 创建并切换分支 | `git checkout -b <分支名>` |
| 查看未暂存 / 已暂存差异 | `git diff` / `git diff --staged` |
| 撤销未提交的改动 | `git restore <文件>` |
| 删除远程分支 | `git push origin --delete <分支名>` |

---

## 九、本机环境提示

- **GitHub 连接**：本机网络直连 GitHub 可能超时/连接重置，推送大对象时需走本地代理（临时参数，不写入全局配置）：
  ```bash
  git -c http.proxy=http://127.0.0.1:<代理端口> -c https.proxy=http://127.0.0.1:<代理端口> push origin main
  ```
- **换行符**：Windows 下 Git 默认 `core.autocrlf` 会把 LF 转 CRLF，提交时注意保持仓库统一；如出现大面积换行差异，先对齐 `.gitattributes`。
- **敏感文件**：提交前用 `git status` 确认没有 `.env`、`logs/`、`docker/*_data/`、模型权重等被误加入。

---

## 附：一次完整的功能开发速查

```bash
# 建分支
git checkout main && git pull --ff-only origin main
git checkout -b feature/xxx
git push -u origin feature/xxx

# 开发提交
git add <文件>
git commit -m "feat(scope): 描述"
git push

# 合并回 main（本地 fast-forward）
git checkout main && git pull --ff-only origin main
git merge --ff-only feature/xxx
git push origin main

# 清理
git push origin --delete feature/xxx
git branch -d feature/xxx
```
