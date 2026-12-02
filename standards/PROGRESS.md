# PROGRESS · starAgent 〔本项目活记忆 · 状态机〕

> **作用**:这是项目的“存档点”。任意 AI、任意重启会话,读它即可知道当前做到哪、下一步做什么、踩过什么坑。
> **更新时机**:每完成一个有意义步骤、每次会话结束前。
> **格式要求**:时间倒序,最新在上;短、准、可接力。

---

## 当前状态 (最后更新: 2026-12-01 · by Codex)

- **阶段**:`本地模块化开发，PostgreSQL ORM 实体完成`
- **上一步完成**:`实现本地 BGE-M3 双向量入库、带范围过滤的混合检索和按主键删除`
- **下一步 (TODO 第一条)**:`配置数据库驱动和两套迁移，再生成 Alembic 初始版本`
- **当前分支**:`codex/postgresql-models`

---

## 待办清单 (TODO,按优先级)

- [ ] 提交前梳理既有暂存及未提交文件，尤其是真实环境配置
- [ ] 阶段 0：统一配置/依赖、修复 Redis、处理密钥与忽略规则
- [ ] 阶段 1：13 张业务表 + 4 张 Checkpointer 表 + 1 张 Alembic 元数据表
- [ ] 阶段 2：独立模拟权限服务（2 张业务表 + 1 张迁移元数据表）
- [ ] 阶段 3：最小知识摄入、ACL 检索与引用
- [ ] 阶段 4～6：打通 7 天 VPN 申请、审批、授权与回收
- [ ] 阶段 7：扩展 VPN 排障、软件安装、测试环境申请和知识草稿
- [ ] 每个模块按 06 协议汇报、测试、PR，并由人工审核合并

---

## 关键决策记录 (ADR)

| 日期 | 决策 | 理由 |
|---|---|---|
| 2026-12-01 | V1 使用 13 张业务表 + 4 张 Checkpointer 表 + 1 张 Alembic 元数据表 | 覆盖可靠审批/执行/检索，同时明确实际物理表数量 |
| 2026-12-01 | 模拟权限服务使用独立数据库（2 张业务表 + 1 张 Alembic 元数据表） | 保持真实 HTTP/数据边界并验证幂等与未知结果恢复 |
| 2026-12-01 | PostgreSQL 是唯一业务真相源；Milvus/Redis 可重建 | 服务重启、缓存丢失和跨库失败时仍能恢复 |
| 2026-12-01 | V1 一个 Milvus Collection，BGE-M3 1024 维，ACL 前置过滤 + PG 二次校验 | 当前规模无需多 Collection，且防止旧向量造成越权 |
| 2026-12-01 | V1 Worker 轮询 PostgreSQL 任务表，Redis Stream 后置 | 用最小组件先保证持久、幂等和可恢复 |
| 2026-12-01 | 7 天按生效时刻起连续 168 小时；VPN 只做一级主管审批 | 明确可测试的第一版业务语义 |
| 2026-11-25 | 部署模式为「本地 + GitHub」两端，无服务器、无 CD | 项目现阶段仅本地开发 + GitHub 托管 |
| 2026-11-25 | git 协议用 HTTPS（gh token 免密） | gh 已登录且协议为 https，无需额外配置 |
| 2026-11-25 | 仓库 public、名 starAgent | 用户确认 |

---

## 已知坑 (GOTCHAS)

- Compose 声明 PostgreSQL 库名 `subjects_kg`，实际环境和持久卷使用 `star_com`。
- 当前配置使用 PostgreSQL 超级用户；实现时必须给 star_com 与 star_mock_iam 建独立非超级账号和连接 URL。
- `requirements.txt` 尚未声明数据库驱动和 Alembic。
- Milvus 3.0.4 已完成真实双向量联调。requirements.txt 固定官方推荐的 PyMilvus 3.0.2，当前 conda 环境仍为 2.4.15。
- `redisManager.get` 使用 `json.load` 读取字符串；内存 fallback 不能用于关键协调。
- `backend/.env` 已进入 Git 索引；日志、数据库卷和模型目录的忽略规则不完整。
- `CLAUDE.md` 仍称仓库为空，与当前状态不符。

---

## 里程碑 (DONE)

- [x] 适配 standards 为本地+GitHub 模式（标注服务器/CD/Secrets 暂不适用）
- [x] 创建 `.gitignore`（忽略 .idea/、.claude/settings.local.json、Python 缓存）
- [x] 生成 `GIT_WORKFLOW.md`（上传与日常提交命令指南）
- [x] 创建 GitHub 远端并存在 `origin/main`
- [x] 完成 IT 服务台 Agent 数据架构与分阶段开发顺序设计
- [x] 实现两个数据库的 ORM 实体，4 项模型测试通过，PostgreSQL 隔离 schema 冒烟验证通过并已回滚
- [x] Milvus 双向量存储与混合检索，7 项本地测试通过，真实 BGE-M3 临时 Collection 联调通过并已清理

> 反臃肿:里程碑超过 15 条时,把更早内容合并成一行摘要,保持本文件可快速阅读。
