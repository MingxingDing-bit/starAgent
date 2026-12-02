# 企业 IT 服务台 Agent：数据架构与 V1 开发顺序

- 状态：Proposed，等待确认后进入实现
- 日期：2026-12-01
- 第一条纵向流程：申请 7 天 VPN 权限
- 重要边界：权限服务是个人开发阶段自建的模拟企业权限系统，所有 UI、API 文档和演示材料必须明确标注“模拟”

## 1. 本次现场盘点

### 1.1 实际工作区

- 根目录没有适用于项目源码的 AGENTS.md。唯一的 AGENTS.md 位于 Nacos 运行数据子树，不适用于本项目源码。
- 当前只有配置、日志、PostgreSQL/Redis 连接封装、空的向量存储文件和 ORM 基类；尚无 FastAPI 入口、业务模型、Alembic、LangGraph 流程或 Streamlit 页面。
- PostgreSQL 实际运行版本为 18.7，数据库 star_com 已存在，但业务表数量为 0。
- Redis 实际运行版本为 8.10.3，当前键数量为 0。
- Compose 声明 Milvus 3.0.4；Milvus、etcd、MinIO、BGE-M3 当前未运行。BGE-M3 服务代码约定输出 1024 维 dense float32 向量。
- Compose 中 PostgreSQL 初始库名仍为 subjects_kg，而应用环境和实际持久卷使用 star_com，存在配置漂移。
- requirements.txt 声明 pymilvus 3.0.3，但当前 conda 环境安装的是 2.4.15；Milvus 3.0.4 官方推荐的 Python SDK 是 3.0.2。SQLAlchemy 已安装但没有写入依赖文件，psycopg/asyncpg/Alembic/greenlet 缺失。
- 当前 PostgreSQL 模块不能完整导入；Redis get 使用 json.load 读取字符串，应改为 json.loads。
- backend/.env 已进入 Git 索引，日志和 docker 数据/模型目录也未被完整忽略。实施前必须先处理，禁止把真实密钥提交到仓库。

### 1.2 本次不做的事

- 不创建业务表或迁移。
- 不实现 Agent、审批页、Worker 或模拟权限 API。
- 不启动当前已停止的 Milvus/BGE-M3 服务。
- 不引入 MCP 或 A2A。

## 2. V1 范围和架构原则

### 2.1 V1 业务边界

V1 完整打通：

    理解请求
      -> 追问缺失字段
      -> 检索权限制度并引用来源
      -> 查询员工和已有权限
      -> 员工确认
      -> 创建申请
      -> 直属主管审批
      -> 调用模拟权限系统授权
      -> 反馈结果
      -> 到期创建回收任务并回收

V1 明确限制：

- 一张申请只申请一个资源。
- VPN 访问申请只做一级直属主管审批，但表结构允许后续增加审批步骤。
- 一张访问申请最多产生一条授权记录。
- 一条授权最多各有一个授权任务和一个回收任务；失败重试复用同一逻辑任务。
- 一张申请最多自动升级为一个工单。
- 知识访问范围先实现“全员”和“单部门”；多部门、角色 ACL 后续扩展。
- 后台任务第一版由 PostgreSQL 可靠任务表驱动，不先引入 Kafka/Celery。
- V1 不自建密码系统；使用明确标注的模拟 SSO/签名 JWT，把 token 的 sub 映射到 employees。签名密钥只放环境变量，任何请求体中的 employee_id/department_id 都不能覆盖认证身份。

### 2.2 三个数据库的职责

| 存储 | V1 职责 | 明确不承担 |
|---|---|---|
| PostgreSQL | star_com 保存 Service Desk 业务真相；star_mock_iam 独立保存模拟外部权限状态 | 不把核心业务状态交给模型或缓存决定，不允许 Service Desk 跨库绕过 HTTP |
| Milvus | 已发布知识分块的 1024 维向量和检索所需的冗余元数据 | 不作为知识正文、发布状态或 ACL 的最终真相源 |
| Redis | 短 TTL 缓存、限流、可丢 UI 状态、可选的任务唤醒与短租约协调 | 不保存唯一的审批结果、授权状态、工单状态、checkpoint 或到期计划 |

总原则：

> star_com 是 Service Desk 的唯一业务真相源；star_mock_iam 被当作独立外部系统；Milvus 与 Redis 都是可重建、可失效的投影或加速层。

不做 PostgreSQL、Milvus、Redis 之间的分布式事务。跨存储同步使用 PostgreSQL Transactional Outbox、幂等 upsert、重试和对账。

## 3. 整体数据关系

    departments
      └── employees
            ├── manager_id ───────────────> employees
            ├── service_requests
            │     ├── approval_steps
            │     ├── access_grants
            │     │     └── execution_tasks
            │     │             └── execution_attempts
            │     └── tickets
            └── knowledge_documents（作者/审核人）

    access_resources
      ├── service_requests
      ├── access_grants
      └── policy_document_id ─────────────> knowledge_documents

    tickets
      └── source_ticket_id <────────────── knowledge_documents（知识草稿）

    knowledge_documents
      └── knowledge_chunks
              └── 同一个 chunk UUID ─────> Milvus.it_knowledge_chunks_v1

    service_requests.id
      └── 作为 LangGraph thread_id ───────> 4 张 Checkpointer 技术表

    任意关键变更 ─────────────────────────> audit_events
    需要异步同步的同事务事件 ─────────────> outbox_events

    Service Desk Worker
      └── 仅通过 HTTP + idempotency_key ──> 独立模拟权限服务
                                                ├── mock_iam_operations
                                                └── mock_iam_grants

模型只负责理解、提取、解释和编排建议。以下决定必须由后端代码、数据库状态和已认证身份作出：

- 当前用户是谁、属于哪个部门、主管是谁。
- 是否符合申请规则、是否已有冲突权限。
- 当前用户是否是该审批步骤的审批人。
- 审批是否已经终态。
- 是否允许创建授权/回收任务。
- 外部授权是否实际成功。

## 4. PostgreSQL 设计

### 4.1 表数量

V1 采用：

- 核心数据库 star_com：13 张应用业务表 + 4 张 LangGraph 技术表 + 1 张 Alembic 元数据表，共 18 张物理表。
- 独立模拟权限数据库 star_mock_iam：2 张模拟业务表 + 1 张 Alembic 元数据表，共 3 张物理表。
- V1 创建的用户表合计 21 张，分属两个数据库；不包含 PostgreSQL 系统目录。Service Desk 禁止跨库直连模拟 IAM，只能走 HTTP API。

不额外创建 workflow_runs：DRAFT 申请在识别出业务意图后立即创建，service_requests.id 直接作为稳定 thread_id，避免维护两套流程状态。

不创建 ticket_events：V1 将已尝试操作保存在 tickets.attempted_actions，状态变更进入 audit_events。需要独立评论流时再增加表。

### 4.2 通用约定

- 业务主键统一为 uuid，默认 gen_random_uuid()。
- 高频追加日志表 execution_attempts、audit_events 使用 bigint identity。
- 时间统一为 timestamptz，写入 UTC，展示层再转换时区。
- 状态使用 varchar + CHECK，不使用 PostgreSQL ENUM，降低状态扩展迁移成本。
- created_at、updated_at 均 NOT NULL DEFAULT now()；updated_at 由 Repository 或统一触发器维护。
- 核心外键、状态、有效期不能藏在 JSONB 中。JSONB 只保存可变详情、规则快照和脱敏后的外部报文。
- 员工、申请、审批、授权、工单、审计记录不物理删除；业务 FK 默认 ON DELETE RESTRICT。
- API 更新使用 version 做乐观锁；审批、授权和任务领取还要使用行锁/唯一约束。
- 所有外部请求/响应入库前必须脱敏，禁止记录 Token、密码、Cookie 或完整敏感正文。
- SQLAlchemy MetaData 必须配置统一命名规范；所有 FK、CHECK、UNIQUE 和索引显式命名，保证循环 FK 可升级、可降级。

### 4.3 13 张应用业务表

#### 1. departments

用途：组织层级和部门级知识访问范围。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| code | varchar(64) | NOT NULL | UNIQUE，稳定业务编码 |
| name | varchar(128) | NOT NULL |  |
| parent_id | uuid | NULL | FK departments.id，ON DELETE RESTRICT |
| is_active | boolean | NOT NULL / true |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查约束：

- parent_id IS NULL OR parent_id <> id。
- 更长的部门环路由应用服务在事务中检查。

必要索引：

- PK(id)。
- UNIQUE(code)。
- INDEX(parent_id)。

#### 2. employees

用途：后端鉴权后的员工业务身份、所属部门和直属主管。模型不得从自然语言中自行指定当前用户。

本表不保存密码。V1 的模拟身份服务签发短期 JWT，后端验证签名、issuer、audience、expiry 后用 sub/employee_no 解析员工；真实企业接入时替换 IdP 适配器，不改变业务表。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| employee_no | varchar(32) | NOT NULL | UNIQUE |
| display_name | varchar(100) | NOT NULL |  |
| email | varchar(254) | NOT NULL | 使用 lower(email) 唯一索引 |
| department_id | uuid | NOT NULL | FK departments.id |
| manager_id | uuid | NULL | FK employees.id |
| title | varchar(100) | NULL |  |
| status | varchar(20) | NOT NULL / ACTIVE | ACTIVE、INACTIVE、ON_LEAVE |
| authz_version | bigint | NOT NULL / 0 | 权限变化时同事务递增，仅用于缓存版本化 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查约束：

- status IN (ACTIVE, INACTIVE, ON_LEAVE)。
- manager_id IS NULL OR manager_id <> id。
- authz_version >= 0。

必要索引：

- UNIQUE(employee_no)。
- UNIQUE INDEX(lower(email))。
- INDEX(department_id, status)。
- INDEX(manager_id, status)。

#### 3. access_resources

用途：可申请资源目录和后端强制执行的机器规则。知识文档负责解释和引用，本表负责真正的时长/审批规则。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| code | varchar(64) | NOT NULL | UNIQUE，例如 CORP_VPN |
| name | varchar(128) | NOT NULL |  |
| resource_type | varchar(24) | NOT NULL | VPN、SOFTWARE、ENVIRONMENT |
| description | text | NULL |  |
| provider | varchar(32) | NOT NULL / MOCK | V1 必须是 MOCK |
| provider_resource_key | varchar(128) | NOT NULL | 模拟系统中的资源键 |
| default_duration_days | integer | NULL | 正整数 |
| max_duration_days | integer | NULL | 正整数且不小于默认值 |
| requires_manager_approval | boolean | NOT NULL / true |  |
| rule_version | integer | NOT NULL / 1 | 结构化规则版本 |
| policy_document_id | uuid | NULL | FK knowledge_documents.id |
| attributes | jsonb | NOT NULL / {} | 非核心扩展属性 |
| is_active | boolean | NOT NULL / true |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- resource_type IN (VPN, SOFTWARE, ENVIRONMENT)。
- duration 字段为空或大于 0。
- default_duration_days <= max_duration_days。
- rule_version > 0。
- UNIQUE(provider, provider_resource_key)。

必要索引：

- UNIQUE(code)。
- UNIQUE(provider, provider_resource_key)。
- INDEX(resource_type, is_active)。

policy_document_id 的 FK 可在 knowledge_documents 创建后用第二个迁移补上，避免建表顺序循环。

#### 4. service_requests

用途：申请/故障请求的聚合根，也是持久化 Agent 流程对应的业务真相源。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK，同时作为 LangGraph thread_id |
| request_no | varchar(32) | NOT NULL | UNIQUE，可展示编号 |
| client_request_key | varchar(128) | NOT NULL | 一次“创建申请”操作的稳定 UUID；不能复用整个 Streamlit session ID |
| requester_id | uuid | NOT NULL | FK employees.id |
| request_type | varchar(32) | NOT NULL | ACCESS、SOFTWARE_INSTALL、INCIDENT |
| resource_id | uuid | NULL | FK access_resources.id |
| status | varchar(32) | NOT NULL / DRAFT | 见状态机 |
| summary | varchar(255) | NOT NULL |  |
| justification | text | NULL | 申请用途 |
| details | jsonb | NOT NULL / {} | 已校验的类型特有字段 |
| requested_duration_seconds | integer | NULL | 访问类在确认前必须有；7 天为 604800 |
| requested_start_at | timestamptz | NULL | DRAFT 可空，确认前访问类必填 |
| requested_end_at | timestamptz | NULL | DRAFT 可空，确认前访问类必填 |
| policy_document_id | uuid | NULL | FK knowledge_documents.id，主要制度版本 |
| policy_snapshot | jsonb | NULL | 提交时的规则及引用 chunk 列表快照 |
| confirmed_at | timestamptz | NULL | 员工确认时间 |
| submitted_at | timestamptz | NULL | 提交审批时间 |
| completed_at | timestamptz | NULL |  |
| version | integer | NOT NULL / 1 | 乐观锁，必须大于 0 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- UNIQUE(requester_id, client_request_key)。
- request_type IN (ACCESS, SOFTWARE_INSTALL, INCIDENT)。
- status IN (DRAFT, AWAITING_CONFIRMATION, PENDING_APPROVAL, APPROVED, EXECUTING, COMPLETED, REJECTED, FAILED, CANCELLED)。
- DRAFT 允许缺少 resource_id、requested_duration_seconds 和请求时间，用于持久化追问过程。
- status 不在 (DRAFT, CANCELLED) 时，ACCESS/SOFTWARE_INSTALL 必须有 resource_id。
- status 不在 (DRAFT, CANCELLED) 时，ACCESS 必须有 requested_duration_seconds、requested_start_at 和 requested_end_at。
- requested_duration_seconds 为空或大于 0。
- requested_end_at 为空，或 requested_start_at 非空且 requested_end_at > requested_start_at。
- 三个请求时间字段均非空时，requested_end_at - requested_start_at 必须等于 requested_duration_seconds。
- status = COMPLETED 时 completed_at 必须非空。
- version > 0。

必要索引：

- UNIQUE(request_no)。
- UNIQUE(requester_id, client_request_key)。
- INDEX(requester_id, created_at DESC)。
- INDEX(status, updated_at)。
- INDEX(request_type, status)。
- 部分索引 status IN (PENDING_APPROVAL, APPROVED, EXECUTING)。

policy_snapshot 至少保存：制度文档 ID/版本、引用 chunk ID、资源规则版本、最大时长和计算后的有效期。它用于历史可解释性，不能取代提交时和执行前的实时后端校验。

#### 5. approval_steps

用途：保存审批链、待审批人和不可丢失的审批结果。VPN V1 只创建一个直属主管步骤。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| request_id | uuid | NOT NULL | FK service_requests.id |
| step_no | smallint | NOT NULL | 从 1 开始 |
| approval_type | varchar(24) | NOT NULL | MANAGER、RESOURCE_OWNER、SECURITY |
| approver_id | uuid | NOT NULL | FK employees.id，提交时快照 |
| status | varchar(20) | NOT NULL / BLOCKED | 见状态机 |
| decided_by_id | uuid | NULL | FK employees.id，V1 必须等于 approver_id |
| decision_comment | text | NULL |  |
| decided_at | timestamptz | NULL |  |
| version | integer | NOT NULL / 1 | 乐观锁 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- UNIQUE(request_id, step_no)。
- step_no > 0。
- approval_type IN (MANAGER, RESOURCE_OWNER, SECURITY)。
- status IN (BLOCKED, PENDING, APPROVED, REJECTED, SKIPPED, CANCELLED)。
- APPROVED/REJECTED 时 decided_by_id、decided_at 均非空。
- V1 不支持委托，decided_by_id 为空或等于 approver_id。
- version > 0。

必要索引：

- UNIQUE(request_id, step_no)。
- INDEX(approver_id, status, created_at)。
- INDEX(request_id, status)。
- 部分索引 approver_id, created_at WHERE status = PENDING。

审批接口必须使用已认证员工 ID，锁定审批行和申请行，验证身份、状态、版本。重复提交相同决定返回既有结果；冲突决定返回 409，不能覆盖首次有效决定。

V1 唯一的第一审批步骤创建时直接写 PENDING；默认 BLOCKED 只用于未来多级审批中的后续步骤。

#### 6. access_grants

用途：访问权限的本地权威记录，表达期望和已观测的模拟权限系统状态。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| employee_id | uuid | NOT NULL | FK employees.id |
| resource_id | uuid | NOT NULL | FK access_resources.id |
| source_request_id | uuid | NOT NULL | UNIQUE，FK service_requests.id |
| status | varchar(24) | NOT NULL / PENDING | 见状态机 |
| valid_from | timestamptz | NULL | 模拟系统确认生效后写入实际时间 |
| valid_until | timestamptz | NULL | 实际生效时间 + requested_duration_seconds |
| provider_grant_id | varchar(128) | NULL | 模拟权限系统返回 ID |
| granted_at | timestamptz | NULL |  |
| revoked_at | timestamptz | NULL |  |
| revoke_reason | varchar(32) | NULL | EXPIRED、MANUAL、REQUEST_CANCELLED、SECURITY |
| last_error | text | NULL | 摘要；完整轨迹在 execution_attempts |
| version | integer | NOT NULL / 1 | 乐观锁 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- valid_from、valid_until 必须同时为空或同时非空；非空时 valid_until > valid_from。
- status IN (ACTIVE, REVOKE_PENDING, REVOKED, REVOKE_FAILED) 时两者必须非空。
- status IN (PENDING, ACTIVE, GRANT_FAILED, REVOKE_PENDING, REVOKED, REVOKE_FAILED)。
- status = ACTIVE 时 granted_at 必须非空。
- status = REVOKED 时 revoked_at 和 revoke_reason 必须非空。
- revoke_reason 取值受限。
- source_request_id UNIQUE。
- version > 0。

必要索引：

- UNIQUE(source_request_id)。
- INDEX(employee_id, resource_id, status)。
- INDEX(provider_grant_id)。
- 部分 UNIQUE(employee_id, resource_id) WHERE status IN (PENDING, ACTIVE, REVOKE_PENDING, REVOKE_FAILED)。
- 部分 INDEX(valid_until) WHERE status = ACTIVE。

到期不能直接写 EXPIRED，因为外部权限可能仍然存在。到期只触发 REVOKE_PENDING；模拟系统确认回收成功后才写 REVOKED。

审批通过时创建 PENDING grant，此时实际生效时间未知，valid_from/valid_until 可以为空。Worker 收到模拟系统成功结果后，以外部确认的生效时间和申请的 requested_duration_seconds 计算实际有效期，再原子切换为 ACTIVE。

#### 7. execution_tasks

用途：持久化具有副作用的逻辑任务，包括授权、回收和后续软件安装。Redis 只能唤醒任务，不能替代本表。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| request_id | uuid | NOT NULL | FK service_requests.id |
| grant_id | uuid | NULL | FK access_grants.id |
| task_type | varchar(32) | NOT NULL | GRANT_ACCESS、REVOKE_ACCESS、INSTALL_SOFTWARE |
| status | varchar(24) | NOT NULL / PENDING | 见状态机 |
| idempotency_key | varchar(160) | NOT NULL | UNIQUE，调用外部 API 时原样传递 |
| attempt_count | integer | NOT NULL / 0 |  |
| max_attempts | integer | NOT NULL / 3 |  |
| next_attempt_at | timestamptz | NOT NULL / now() |  |
| lease_owner | varchar(128) | NULL | Worker ID |
| lease_expires_at | timestamptz | NULL | 崩溃恢复 |
| external_operation_id | varchar(128) | NULL | 外部操作 ID |
| request_payload | jsonb | NOT NULL / {} | 已校验且已脱敏 |
| result_payload | jsonb | NULL | 已脱敏 |
| last_error_code | varchar(64) | NULL |  |
| last_error_message | text | NULL |  |
| started_at | timestamptz | NULL |  |
| completed_at | timestamptz | NULL |  |
| version | integer | NOT NULL / 1 | 乐观锁 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- task_type IN (GRANT_ACCESS, REVOKE_ACCESS, INSTALL_SOFTWARE)。
- status IN (PENDING, RUNNING, RETRY_WAIT, SUCCEEDED, DEAD_LETTER, CANCELLED)。
- 0 <= attempt_count <= max_attempts 且 max_attempts > 0。
- GRANT_ACCESS/REVOKE_ACCESS 必须有 grant_id。
- status = RUNNING 时 lease_owner、lease_expires_at 必须非空。
- status = SUCCEEDED 时 completed_at 必须非空。
- idempotency_key UNIQUE。
- version > 0。

必要索引：

- UNIQUE(idempotency_key)。
- 部分 UNIQUE(grant_id, task_type) WHERE grant_id IS NOT NULL。
- 部分 INDEX(status, next_attempt_at) WHERE status IN (PENDING, RETRY_WAIT)。
- 部分 INDEX(lease_expires_at) WHERE status = RUNNING。
- INDEX(request_id, created_at)。
- INDEX(external_operation_id)。

Worker 使用短事务和 SELECT ... FOR UPDATE SKIP LOCKED 领取任务、写 RUNNING 与租约后立即提交。真实 HTTP 调用期间不能持有数据库事务。

调用授权工具前必须重新读取 PostgreSQL，确认：申请仍为 APPROVED/EXECUTING、审批记录完整、员工与资源仍有效、不存在 id <> task.grant_id 的其他冲突 ACTIVE/PENDING grant、任务幂等键匹配。任一检查失败都不调用外部系统，并写失败/拒绝审计。

#### 8. execution_attempts

用途：保存每一次真实工具调用，保留失败、超时、重试和响应轨迹。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | bigint identity | NOT NULL | PK |
| task_id | uuid | NOT NULL | FK execution_tasks.id |
| attempt_no | integer | NOT NULL | 从 1 开始 |
| status | varchar(16) | NOT NULL | RUNNING、SUCCEEDED、FAILED、UNKNOWN |
| provider_request_id | varchar(128) | NULL |  |
| http_status | integer | NULL | 100 到 599 |
| request_payload | jsonb | NULL | 脱敏后的实际请求 |
| response_payload | jsonb | NULL | 脱敏后的实际响应 |
| error_code | varchar(64) | NULL |  |
| error_message | text | NULL |  |
| started_at | timestamptz | NOT NULL |  |
| finished_at | timestamptz | NULL |  |
| duration_ms | integer | NULL | 非负 |

检查/唯一约束：

- UNIQUE(task_id, attempt_no)。
- attempt_no > 0。
- status IN (RUNNING, SUCCEEDED, FAILED, UNKNOWN)。
- http_status 为空或在 100 到 599 之间。
- duration_ms 为空或大于等于 0。

必要索引：

- UNIQUE(task_id, attempt_no)，其 B-tree 已可支持按 task_id 查询和反向扫描。

UNKNOWN 表示 HTTP 超时/断连后结果不确定。下一次执行必须先按 idempotency_key 查询模拟权限系统结果，不能直接再次创建授权。

#### 9. tickets

用途：排障无效或查询失败时转人工，并保留 Agent 已尝试的步骤和失败上下文。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| ticket_no | varchar(32) | NOT NULL | UNIQUE |
| source_request_id | uuid | NULL | UNIQUE，FK service_requests.id；PostgreSQL 普通 UNIQUE 允许多个 NULL |
| requester_id | uuid | NOT NULL | FK employees.id |
| assignee_id | uuid | NULL | FK employees.id |
| status | varchar(24) | NOT NULL / OPEN | 见状态机 |
| priority | varchar(12) | NOT NULL / MEDIUM | LOW、MEDIUM、HIGH、URGENT |
| category | varchar(32) | NOT NULL | VPN、SOFTWARE、ACCESS、OTHER |
| subject | varchar(255) | NOT NULL |  |
| description | text | NOT NULL |  |
| attempted_actions | jsonb | NOT NULL / [] | 必须是数组；步骤、结果、时间、证据 |
| failure_context | jsonb | NOT NULL / {} | 错误码、诊断上下文，必须脱敏 |
| resolution | text | NULL |  |
| resolved_at | timestamptz | NULL |  |
| closed_at | timestamptz | NULL |  |
| version | integer | NOT NULL / 1 | 乐观锁 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- status IN (OPEN, TRIAGED, IN_PROGRESS, WAITING_USER, RESOLVED, CLOSED, CANCELLED)。
- priority IN (LOW, MEDIUM, HIGH, URGENT)。
- category IN (VPN, SOFTWARE, ACCESS, OTHER)。
- jsonb_typeof(attempted_actions) = array。
- status = RESOLVED 时 resolved_at 必须非空；status = CLOSED 时 closed_at 必须非空。
- version > 0。

必要索引：

- UNIQUE(ticket_no)。
- UNIQUE(source_request_id)。
- INDEX(status, priority, created_at)。
- INDEX(assignee_id, status)。
- INDEX(requester_id, created_at DESC)。

#### 10. knowledge_documents

用途：知识文档版本、发布状态、来源和访问范围。每个版本一行，不覆盖已经被历史申请引用的版本。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| doc_key | varchar(128) | NOT NULL | 同一文档跨版本稳定键 |
| version | integer | NOT NULL | 大于 0 |
| title | varchar(255) | NOT NULL |  |
| category | varchar(32) | NOT NULL | IT_MANUAL、ACCESS_POLICY、TROUBLESHOOTING、INCIDENT_CASE |
| language | varchar(16) | NOT NULL / zh-CN | Milvus language 的唯一真源 |
| status | varchar(16) | NOT NULL / DRAFT | DRAFT、IN_REVIEW、PUBLISHED、WITHDRAWN、ARCHIVED |
| source_uri | text | NULL | 可合法使用的来源；不得含临时鉴权 Token |
| source_note | text | NULL | 自编/授权/合成说明 |
| checksum | char(64) | NOT NULL | 原文 SHA-256 |
| scope_type | varchar(16) | NOT NULL / ALL | ALL、DEPARTMENT |
| scope_department_id | uuid | NULL | FK departments.id |
| source_ticket_id | uuid | NULL | FK tickets.id，工单知识草稿来源 |
| effective_from | timestamptz | NULL |  |
| effective_until | timestamptz | NULL |  |
| created_by_id | uuid | NULL | FK employees.id；系统生成时可空 |
| approved_by_id | uuid | NULL | FK employees.id |
| published_at | timestamptz | NULL |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- UNIQUE(doc_key, version)。
- version > 0。
- category/status/scope_type 取值受限。
- language 不能为空字符串。
- ALL 时 scope_department_id 必须为空；DEPARTMENT 时必须非空。
- effective_until 为空，或晚于 effective_from。
- PUBLISHED 时 approved_by_id 和 published_at 必须非空。
- 部分 UNIQUE(source_ticket_id) WHERE source_ticket_id IS NOT NULL AND status IN (DRAFT, IN_REVIEW)，同一工单同时最多一个待审草稿；后续发布版本仍可保留相同来源。

必要索引：

- UNIQUE(doc_key, version)。
- 部分 UNIQUE(doc_key) WHERE status = PUBLISHED，保证同一时刻只有一个发布版本。
- 部分 UNIQUE(source_ticket_id) WHERE source_ticket_id IS NOT NULL AND status IN (DRAFT, IN_REVIEW)。
- INDEX(status, category, published_at DESC)。
- INDEX(scope_type, scope_department_id)。
- INDEX(source_ticket_id)。

撤回先写 WITHDRAWN；即使 Milvus 旧向量尚未删除，PostgreSQL 二次校验也必须立即阻止正文进入模型。

发布新版本必须在一个事务中先把旧 PUBLISHED 版本改为 WITHDRAWN，再把新版本改为 PUBLISHED，并同时写激活/删除 Outbox；不能先发布新版本再“随后”撤回旧版本。

#### 11. knowledge_chunks

用途：保存可引用的权威分块正文和向量同步状态。Milvus 使用同一个 UUID 作为主键。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK，同时是 Milvus chunk_id |
| document_id | uuid | NOT NULL | FK knowledge_documents.id |
| chunk_no | integer | NOT NULL | 从 0 开始 |
| heading | varchar(255) | NULL | 章节标题 |
| section_path | varchar(512) | NULL | 层级路径 |
| page_no | integer | NULL | 可用时保存 |
| content | text | NOT NULL | 权威正文 |
| content_hash | char(64) | NOT NULL | SHA-256 |
| token_count | integer | NULL | 正整数 |
| embedding_model | varchar(128) | NOT NULL | 例如 BAAI/bge-m3 |
| embedding_version | integer | NOT NULL / 1 | 向量生成规则版本，Milvus 从本字段派生 |
| embedding_dim | integer | NOT NULL / 1024 | 必须大于 0 |
| embedding_status | varchar(16) | NOT NULL / PENDING | PENDING、INDEXED、FAILED、STALE、DELETED |
| indexed_at | timestamptz | NULL |  |
| last_error | text | NULL |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- UNIQUE(document_id, chunk_no)。
- chunk_no >= 0。
- btrim(content) 不能为空。
- page_no/token_count 为空或为正。
- embedding_version > 0。
- embedding_dim > 0。
- embedding_status 取值受限。

必要索引：

- UNIQUE(document_id, chunk_no)。
- INDEX(document_id, content_hash)，用于对账，不要求相同正文片段唯一。
- 部分 INDEX(embedding_status, updated_at) WHERE embedding_status IN (PENDING, FAILED, STALE)。

引用至少返回：chunk ID、文档标题、文档版本、章节/页码、source_uri。只有距离分数而没有来源信息，不算合格回答。

#### 12. audit_events

用途：追加式审计流水，记录申请、审批、授权、回收、工单、知识发布和规则拒绝。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | bigint identity | NOT NULL | PK |
| occurred_at | timestamptz | NOT NULL / now() |  |
| request_id | uuid | NULL | FK service_requests.id |
| actor_type | varchar(16) | NOT NULL | EMPLOYEE、SYSTEM、WORKER、PROVIDER |
| actor_employee_id | uuid | NULL | FK employees.id |
| action | varchar(64) | NOT NULL | 稳定动作编码 |
| entity_type | varchar(32) | NOT NULL | 多态实体类型 |
| entity_id | uuid | NULL | 多态引用，不设 FK |
| success | boolean | NOT NULL |  |
| trace_id | varchar(64) | NULL |  |
| before_data | jsonb | NULL | 已脱敏 |
| after_data | jsonb | NULL | 已脱敏 |
| error_code | varchar(64) | NULL |  |
| error_message | text | NULL |  |

检查约束：

- actor_type 取值受限。
- actor_type = EMPLOYEE 时 actor_employee_id 必须非空。

必要索引：

- INDEX(request_id, occurred_at)。
- INDEX(entity_type, entity_id, occurred_at)。
- 部分 INDEX(trace_id) WHERE trace_id IS NOT NULL。
- INDEX(actor_employee_id, occurred_at)。

应用账号只允许 INSERT/SELECT，不允许普通业务路径 UPDATE/DELETE。

#### 13. outbox_events

用途：在 PostgreSQL 事务提交后可靠驱动 Milvus 索引、缓存失效和可选的任务通知。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| aggregate_type | varchar(32) | NOT NULL |  |
| aggregate_id | uuid | NOT NULL |  |
| event_type | varchar(64) | NOT NULL | 例如 KNOWLEDGE_UPSERT |
| dedupe_key | varchar(160) | NOT NULL | UNIQUE |
| payload | jsonb | NOT NULL | 只放定位信息和非敏感快照 |
| status | varchar(16) | NOT NULL / PENDING | PENDING、PROCESSING、RETRY_WAIT、PUBLISHED、DEAD_LETTER |
| attempt_count | integer | NOT NULL / 0 |  |
| max_attempts | integer | NOT NULL / 10 |  |
| available_at | timestamptz | NOT NULL / now() |  |
| lease_owner | varchar(128) | NULL |  |
| lease_expires_at | timestamptz | NULL |  |
| last_error | text | NULL |  |
| published_at | timestamptz | NULL |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/唯一约束：

- dedupe_key UNIQUE。
- status 取值受限。
- 0 <= attempt_count <= max_attempts 且 max_attempts > 0。
- status = PROCESSING 时 lease_owner、lease_expires_at 必须非空。
- status = PUBLISHED 时 published_at 必须非空。

必要索引：

- UNIQUE(dedupe_key)。
- 部分 INDEX(status, available_at) WHERE status IN (PENDING, RETRY_WAIT)。
- 部分 INDEX(lease_expires_at) WHERE status = PROCESSING。
- INDEX(aggregate_type, aggregate_id)。

业务数据更新和 Outbox 插入必须在同一个 PostgreSQL 事务中。

dedupe_key 必须包含操作类型和内容版本，不能只使用 aggregate_id。示例：

- knowledge:index:{document_id}:{content_hash}:{embedding_version}
- knowledge:activate:{document_id}:{document_version}
- knowledge:delete:{chunk_id}:{document_version}
- execution:grant:{grant_id}
- execution:revoke:{grant_id}

Worker 每次仍重新读取 PostgreSQL 当前状态，使乱序或延迟事件最终收敛到最新版本。

#### 循环 FK 的迁移规则

V1 存在以下合理但需要显式处理的引用环：

    access_resources -> knowledge_documents
    knowledge_documents -> tickets
    tickets -> service_requests
    service_requests -> access_resources
    service_requests -> knowledge_documents

实施要求：

- SQLAlchemy MetaData 使用统一命名规范，每个约束有稳定名称。
- 循环 FK 使用 use_alter=True，或在所有表创建后由 Alembic op.create_foreign_key 补建。
- downgrade 先按名称删除循环 FK，再逆序删除表。
- 第一版迁移测试必须实际执行 upgrade -> downgrade -> upgrade，不能只生成 SQL 后目测。

### 4.4 LangGraph 的 4 张技术表

使用官方 langgraph-checkpoint-postgres 的 PostgresSaver/AsyncPostgresSaver，并在部署迁移步骤调用一次 setup()。应用 Alembic 不重复维护这些表。

实现时必须先固定兼容版本；以下是本设计核对到的官方 schema 形状：

#### 14. checkpoint_migrations

| 字段 | 类型 | 约束 |
|---|---|---|
| v | integer | PK |

用途：记录 Checkpointer 自身迁移版本。

#### 15. checkpoints

| 字段 | 类型 | 约束 |
|---|---|---|
| thread_id | text | NOT NULL |
| checkpoint_ns | text | NOT NULL DEFAULT 空字符串 |
| checkpoint_id | text | NOT NULL |
| parent_checkpoint_id | text | NULL |
| type | text | NULL |
| checkpoint | jsonb | NOT NULL |
| metadata | jsonb | NOT NULL DEFAULT {} |

主键：(thread_id, checkpoint_ns, checkpoint_id)。

索引：INDEX(thread_id)。

#### 16. checkpoint_blobs

| 字段 | 类型 | 约束 |
|---|---|---|
| thread_id | text | NOT NULL |
| checkpoint_ns | text | NOT NULL DEFAULT 空字符串 |
| channel | text | NOT NULL |
| version | text | NOT NULL |
| type | text | NOT NULL |
| blob | bytea | NULL |

主键：(thread_id, checkpoint_ns, channel, version)。

索引：INDEX(thread_id)。

#### 17. checkpoint_writes

| 字段 | 类型 | 约束 |
|---|---|---|
| thread_id | text | NOT NULL |
| checkpoint_ns | text | NOT NULL DEFAULT 空字符串 |
| checkpoint_id | text | NOT NULL |
| task_id | text | NOT NULL |
| idx | integer | NOT NULL |
| channel | text | NOT NULL |
| type | text | NULL |
| blob | bytea | NOT NULL |
| task_path | text | NOT NULL DEFAULT 空字符串 |

主键：(thread_id, checkpoint_ns, checkpoint_id, task_id, idx)。

索引：INDEX(thread_id)。

说明：

- Python 版 Checkpointer 当前使用未限定表名；V1 可与业务表同库，后续如需独立 schema，应通过专用连接 search_path 并做兼容测试。
- thread_id 使用 service_requests.id 的字符串形式，不能使用会随 Streamlit 重启丢失的 session ID。
- Checkpoint 保存对话/图执行状态；申请、审批、授权等业务状态仍以业务表为准。
- 设置严格的 msgpack 反序列化白名单，并制定 checkpoint 保留/裁剪策略。

### 4.5 Alembic 迁移元数据表

#### 18. alembic_version

| 字段 | 类型 | 约束 |
|---|---|---|
| version_num | varchar(32) | PK、NOT NULL |

用途：记录 13 张业务表的当前 Alembic revision。它不属于业务模型，但计入 PostgreSQL 实际物理表数量。

生命周期边界：

- Alembic upgrade/downgrade 只管理 13 张业务表和 alembic_version。
- 4 张 Checkpointer 表由固定版本 PostgresSaver.setup() 单独、幂等地管理。
- setup 放在一次性的初始化/部署步骤，不由每个 Web Worker 启动时并发执行。
- Alembic downgrade 不应删除 Checkpointer 表。

### 4.6 模拟企业权限系统的独立数据库

模拟权限服务是独立 FastAPI 服务，使用同一 PostgreSQL 容器中的独立数据库 star_mock_iam。它只保存合成标识和模拟状态；Service Desk 数据库账号不得直接读取或写入该数据库。

权限边界必须由数据库账号落实：star_com 和 star_mock_iam 分别使用独立非超级用户及独立连接 URL，各账号只拥有自己数据库的 CONNECT/schema/table 权限。应用运行时和 Alembic 均不得使用 postgres 超级用户；两套 Alembic 使用各自 URL 和迁移历史。

#### M1. mock_iam_operations

用途：模拟外部系统对授权/回收请求的幂等处理结果，支持“成功后断连”恢复。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| idempotency_key | varchar(160) | NOT NULL | UNIQUE |
| operation_type | varchar(16) | NOT NULL | GRANT、REVOKE |
| request_hash | char(64) | NOT NULL | 同一 key 不允许不同请求体 |
| employee_external_id | varchar(64) | NOT NULL | 合成员工稳定标识 |
| resource_key | varchar(128) | NOT NULL | 模拟资源键 |
| status | varchar(16) | NOT NULL / PROCESSING | PROCESSING、SUCCEEDED、FAILED |
| grant_id | uuid | NULL | FK mock_iam_grants.id，建表后补 FK |
| response_payload | jsonb | NULL | 可重复返回的稳定响应 |
| error_code | varchar(64) | NULL |  |
| error_message | text | NULL |  |
| completed_at | timestamptz | NULL |  |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/索引：

- UNIQUE(idempotency_key)。
- operation_type/status 取值受限。
- status IN (SUCCEEDED, FAILED) 时 completed_at 必须非空。
- INDEX(status, created_at)。
- 相同 key + 相同 request_hash 返回第一次结果；相同 key + 不同 request_hash 返回 409。

FAILED 只表示不可重试的稳定业务失败。用于故障注入的瞬时 500/超时如果发生在状态变更前，必须回滚事务且不持久化终态 operation，同一个 key 后续可以重新处理；如果事务已经成功提交后再断连或返回 500，operation 必须已经是 SUCCEEDED，Service Desk 通过按 key 查询恢复。

#### M2. mock_iam_grants

用途：模拟企业权限系统中的实际权限状态，和 Service Desk 的 access_grants 保持独立。

| 字段 | 类型 | 空值/默认 | 约束与说明 |
|---|---|---|---|
| id | uuid | NOT NULL / gen_random_uuid() | PK |
| employee_external_id | varchar(64) | NOT NULL | 合成员工标识 |
| resource_key | varchar(128) | NOT NULL |  |
| status | varchar(16) | NOT NULL / ACTIVE | ACTIVE、REVOKED |
| valid_from | timestamptz | NOT NULL | 模拟实际生效时间 |
| valid_until | timestamptz | NOT NULL | 晚于 valid_from |
| created_by_idempotency_key | varchar(160) | NOT NULL | UNIQUE，授权操作键 |
| revoked_by_idempotency_key | varchar(160) | NULL | UNIQUE，回收操作键；普通 UNIQUE 允许多个 NULL |
| revoked_at | timestamptz | NULL |  |
| version | integer | NOT NULL / 1 | 乐观锁 |
| created_at | timestamptz | NOT NULL / now() |  |
| updated_at | timestamptz | NOT NULL / now() |  |

检查/索引：

- status IN (ACTIVE, REVOKED)。
- valid_until > valid_from。
- status = REVOKED 时 revoked_at、revoked_by_idempotency_key 必须非空。
- version > 0。
- UNIQUE(created_by_idempotency_key)。
- UNIQUE(revoked_by_idempotency_key)。
- 部分 UNIQUE(employee_external_id, resource_key) WHERE status = ACTIVE。
- 部分 INDEX(valid_until) WHERE status = ACTIVE。

#### M3. star_mock_iam.alembic_version

结构与核心数据库的 alembic_version 相同：version_num varchar(32) PK NOT NULL。模拟服务使用自己的 Alembic 历史，不能复用 star_com 的迁移 revision。

模拟服务的 GRANT/REVOKE API 必须在自己的单个数据库事务中同时更新 operation 与 grant。故障注入可在提交成功后主动断开 HTTP 连接，以验证 Service Desk 的查询恢复逻辑。

### 4.7 明确后置的表

以下不是 V1 表，不计入上述核心 18 张或模拟库 3 张；只有真实需求出现后才建：

| 后续表 | 触发条件 |
|---|---|
| roles、permissions、role_permissions、employee_roles | 需要完整 RBAC，而不仅是直属主管审批 |
| role_resource_policies | 资源规则开始按角色差异化 |
| knowledge_document_acl | 一个文档需要多个部门/角色范围 |
| approval_delegations | 需要请假代理审批 |
| service_request_items | 一张申请包含多个资源 |
| ticket_comments | 需要独立评论时间线 |
| attachments | 需要上传截图/日志 |
| notification_deliveries | 需要邮件/IM 通知回执与重试 |
| tool_invocations | 查询类工具也要求独立完整调用轨迹 |

## 5. 关键状态和事务流转

### 5.1 申请

    DRAFT
      -> AWAITING_CONFIRMATION
      -> PENDING_APPROVAL
           -> REJECTED
           -> APPROVED
                -> EXECUTING
                     -> COMPLETED
                     -> FAILED

    DRAFT / AWAITING_CONFIRMATION / PENDING_APPROVAL -> CANCELLED
    FAILED -- 管理员审计后重放 --> EXECUTING

关键规则：

- DRAFT 允许字段不完整，Agent 只负责收集信息。
- 进入 AWAITING_CONFIRMATION 前，后端必须检查员工有效、资源存在、时长上限、已有授权冲突，并保存制度引用及规则快照。
- 只有员工确认接口能进入 PENDING_APPROVAL。
- 模型没有任何直接写 APPROVED 的接口。
- 审批全通过后，同一个 PostgreSQL 事务内更新申请、创建授权记录、创建授权任务、写审计事件。
- 可重试的执行失败只让任务进入 RETRY_WAIT；任务进入 DEAD_LETTER 后申请才写 FAILED。

### 5.2 审批

    BLOCKED -> PENDING -> APPROVED
                       -> REJECTED
    BLOCKED / PENDING -> CANCELLED
    BLOCKED -> SKIPPED

审批事务：

1. 从认证上下文取得 actor_employee_id，不接受请求体中的“我是主管”。
2. 锁定 approval_steps 和 service_requests。
3. 验证 approver_id、状态 PENDING 和 version。
4. 写决定和审计。
5. 若全部步骤批准，同事务创建 access_grants 与 execution_tasks。
6. 重复相同决定返回已有结果；不同决定返回 409。

### 5.3 授权

    PENDING -> ACTIVE
            -> GRANT_FAILED
    GRANT_FAILED -- 管理员重放 --> PENDING

    ACTIVE -> REVOKE_PENDING -> REVOKED
                              -> REVOKE_FAILED
    REVOKE_FAILED -> REVOKE_PENDING

“7 天”V1 约定为授权实际生效时间起连续 168 小时，统一按 UTC 计算。若以后改为“第 7 个自然日 23:59”，必须作为业务规则变更记录，不能只改提示词。

到期扫描：

1. 查询 ACTIVE 且 valid_until <= now()。
2. 使用行锁避免多个 Worker 重复处理。
3. 更新为 REVOKE_PENDING。
4. 以 grant_id + REVOKE_ACCESS 的唯一约束创建回收任务。
5. 模拟系统确认回收成功后写 REVOKED。

### 5.4 执行任务

    PENDING -> RUNNING -> SUCCEEDED
                       -> RETRY_WAIT -> RUNNING
                       -> DEAD_LETTER
    RUNNING -- lease expired --> RETRY_WAIT
    PENDING / RETRY_WAIT -> CANCELLED
    DEAD_LETTER -- 管理员审计后重放 --> RETRY_WAIT

领取和外部调用分为两个短事务：

1. 领取事务：FOR UPDATE SKIP LOCKED，设置 RUNNING、lease、attempt 行，提交。
2. 数据库事务外调用模拟权限 API。
3. 完成事务：写 attempt、task、grant、request 和 audit。
4. Worker 崩溃时，恢复事务把过期 RUNNING 对应的未完成 attempt 标为 UNKNOWN。
5. attempt_count 未达上限时把任务转 RETRY_WAIT；达到上限时转 DEAD_LETTER。
6. 再次执行前用 idempotency_key 查询模拟系统，先收敛外部结果，再决定完成本地提交或重试。

外部超时表示“结果未知”，不等于失败。重试前必须先用同一个 idempotency_key 查询模拟系统。

### 5.5 工单

    OPEN -> TRIAGED -> IN_PROGRESS <-> WAITING_USER
                              -> RESOLVED -> CLOSED
    RESOLVED -> IN_PROGRESS
    任一未关闭状态 -> CANCELLED

故障排查转工单时必须原样结构化保存已尝试操作、每步结果和失败证据。工单 RESOLVED 后可生成 knowledge_documents.DRAFT；人工审核和向量索引完成前不得进入检索。

### 5.6 知识文档

    DRAFT -> IN_REVIEW -> PUBLISHED -> WITHDRAWN / ARCHIVED
       ^          |
       └──────────┘  审核退回

PUBLISHED 前必须满足：

- 人工审核通过。
- 所有当前版本 chunk 的 embedding_status = INDEXED。
- 来源、访问范围和有效期完整。
- 同一 doc_key 没有另一个 PUBLISHED 版本。

索引与发布激活分两步：

1. DRAFT/IN_REVIEW 阶段生成向量，Milvus 记录先写入但 is_active=false。
2. 发布事务先撤回旧版本、发布新版本，并写 KNOWLEDGE_ACTIVATE/KNOWLEDGE_DELETE Outbox。
3. 激活 Worker 可从 PostgreSQL 读取分块，调用双向量存储的 upsert_chunks，传入 is_active=true 以同一主键写入完整记录。
4. 撤回 Worker 按主键幂等删除旧向量；PG 二次校验保证提交后立即不可见。

## 6. Milvus 设计

### 6.1 Collection 数量

V1 只建 1 个 Collection：

    it_knowledge_chunks_v1

可增加 alias：

    it_knowledge_chunks_current -> it_knowledge_chunks_v1

不按部门、文档类型拆 Collection，也不建 partition。30～50 篇初始文档用标量过滤足够；拆分会增加检索合并、迁移和 ACL 管理复杂度。

### 6.2 Schema

| 字段 | Milvus 类型 | 约束/用途 |
|---|---|---|
| chunk_id | VARCHAR(36) | Primary Key，auto_id=false；等于 PostgreSQL knowledge_chunks.id |
| document_id | VARCHAR(36) | 对应 knowledge_documents.id |
| doc_key | VARCHAR(128) | 文档稳定键 |
| document_version | INT64 | 文档版本 |
| chunk_no | INT32 | 分块序号 |
| doc_type | VARCHAR(32) | 与 PG category 完全一致：IT_MANUAL、ACCESS_POLICY、TROUBLESHOOTING、INCIDENT_CASE |
| language | VARCHAR(16) | 例如 zh-CN |
| scope_type | VARCHAR(16) | 与 PG 完全一致：ALL、DEPARTMENT |
| department_id | VARCHAR(36) | 全员文档使用空字符串 |
| is_active | BOOL | 撤回/归档后为 false |
| content_hash | VARCHAR(64) | 与 PostgreSQL 对账 |
| embedding_model | VARCHAR(128) | BAAI/bge-m3 |
| embedding_version | INT32 | V1 为 1 |
| updated_at_epoch | INT64 | UTC epoch ms |
| dense_vector | FLOAT_VECTOR(1024) | BGE-M3 dense float32 |
| sparse_vector | SPARSE_FLOAT_VECTOR | 本地 BGE-M3 输出的词元 ID 和非零权重，无需固定维度 |

Milvus 不保存权威正文。向量检索只返回 chunk_id 和必要元数据，应用批量回 PostgreSQL 读取正文、来源并二次校验 ACL。这让整个 Collection 可以从 PostgreSQL 重建。

### 6.3 索引

向量索引：

- dense_vector：HNSW。
- metric_type：COSINE。
- M = 16。
- efConstruction = 200。
- 查询初始 ef = 64。
- sparse_vector：SPARSE_INVERTED_INDEX，距离度量为 IP。
- 使用 RRF 融合稠密和稀疏候选。两路都使用相同的部门、发布状态和向量版本过滤条件。
- 初始召回 topK = 20，PG 二次过滤和 rerank 后返回 3～5 条。

标量索引：

- document_id、department_id：INVERTED 或 AUTOINDEX。
- doc_type、scope_type、is_active、embedding_version：BITMAP/AUTOINDEX。

V1 禁用 dynamic field，避免摄入脚本写入未审核字段。

V1 使用 Milvus 3.0.4 和配置文件中固定的 PyMilvus 3.0.2。向量存储使用本地 BGE-M3 权重，在一次编码中生成稠密向量和稀疏词元权重。通过环境变量 `EMBEDDING_MODEL` 指定权重目录，通过 `MILVUS_DB_NAME` 和 `MILVUS_COLLECTION` 指定存储位置。先调用 `VectorStore.ensure_collection()` 初始化，再通过 `upsert_chunks()`、`search()` 和 `delete_chunks()` 读写。

### 6.4 ACL 检索

1. 后端从认证上下文和 PostgreSQL 读取员工、部门；不接受模型生成的身份/ACL。
2. 后端使用参数化/安全构造器生成 filter，不拼接模型或请求体提供的表达式：
   - scope_type == "ALL"；或
   - scope_type == "DEPARTMENT" 且 department_id == 认证员工的 department_id。
   同时必须包含 is_active == true 和当前 embedding_version。
3. Milvus 返回候选 chunk_id。
4. PostgreSQL 二次检查文档仍为 PUBLISHED、有效期未过、版本正确、访问范围允许。
5. 只有通过二次检查的正文进入 LLM 上下文。
6. RAG 缓存键必须包含由认证上下文计算的 scope_hash 和缓存代 revision，禁止只按问题文本缓存。

复杂角色、多部门、多主体 ACL 到 V2 再增加 acl_tokens 或独立 ACL 投影；V1 不同时维护两套 ACL 表达。

如果 PG 二次校验后不足目标数量，检索层可按 20 -> 50 -> 100 逐级扩大候选数。配置了 alias 的环境可使用它作为检索入口。

### 6.5 版本升级

结构变化时创建 it_knowledge_chunks_v2：

1. 从 PostgreSQL 全量回填。
2. 校验数量、content_hash、ACL 和抽样召回。
3. 原子切换 alias。
4. 保留 V1 一段回滚窗口后再删除。

已有纯稠密 Collection 的环境应使用新 Collection 名，从 PostgreSQL 正文重新计算两种向量，再切换配置或 alias。

## 7. Redis 设计

现有 RedisManager 自动添加 star: 前缀。下表给出传给封装的逻辑 key，统一再加 v1:，最终形如 star:v1:cache:employee:UUID。

### 7.1 可直接复用 set/get/delete 的缓存

前提：先把 json.load 修为 json.loads，并明确 Redis 失败时仅普通缓存可回源 PostgreSQL。

| 逻辑 key | Redis 类型 | TTL | 用途 |
|---|---|---:|---|
| v1:cache:employee:{employee_id} | String/JSON | 300s | 员工非敏感基础信息 |
| v1:cache:grants:{employee_id}:v{authz_version} | String/JSON | 60s | 当前权限查询缓存 |
| v1:cache:policy:{document_id}:v{version} | String/JSON | 600s | 已发布制度摘要 |
| v1:cache:rag:{scope_hash}:{corpus_revision}:{query_hash} | String/JSON | 300s | 只缓存候选 chunk_id + score，不缓存可直接返回的正文/最终回答 |
| v1:ui-session:{session_id} | String/JSON | 1800s | 可丢失的 Streamlit 展示状态 |

Redis UI session 不能代替 LangGraph checkpoint。Redis 丢失后，用户应能用 request_id 从 PostgreSQL 恢复流程。

RAG 缓存命中后仍要回 PostgreSQL 校验 PUBLISHED、版本、有效期和 ACL。scope_hash 只由认证身份的部门/访问范围生成，不能来自模型或请求参数。

表中的 corpus_revision 就是 v1:version:knowledge-corpus 的当前值。它只是缓存代号，不是业务状态；Redis 清空时 revision 和旧 RAG 缓存一起消失。

### 7.2 需要扩展原封装的原子能力

另建 RedisCoordination，禁止静默内存回退，不要把原有普通 set 伪装成锁。

| key | 类型 | TTL/保留 | 用途 |
|---|---|---:|---|
| v1:idem:http:{actor_id}:{operation}:{client_key} | String | 24h | 快速返回重复 HTTP 结果；PG 唯一约束才是最终保障 |
| v1:version:knowledge-corpus | Counter | 无 TTL | 发布 Outbox 成功后 INCR；Redis 清空时旧缓存和 revision 一起消失 |
| v1:lock:execution:{task_id} | String token | 30s，可续租 | 可选短协调；SET NX PX |
| v1:lock:revoke:{grant_id} | String token | 30s，可续租 | 可选短协调 |
| v1:rl:{actor_id}:{route}:{minute} | Counter | 120s | INCR + EXPIRE 限流 |
| v1:worker:heartbeat:{worker_id} | String | 30s | 跨进程存活提示；Redis 故障时显式 unavailable |
| v1:stream:execution | Stream | MAXLEN 约 10000 | 后续任务唤醒，只传 task_id |
| v1:stream:knowledge-index | Stream | MAXLEN 约 10000 | 后续索引唤醒，只传 outbox event_id |
| v1:retry:execution | ZSET | 终态删除成员 | 后续低延迟重试调度 |

需要新增的窄接口：

- set_if_absent(key, value, ttl)。
- increment(key, ttl=None)；限流传 TTL，corpus revision 不传 TTL。
- acquire_lock / renew_lock / release_lock；释放必须 compare-and-delete。
- Stream/ZSet API 只在确实引入对应阶段时实现。

第一条流程跑通前不要求 Redis Stream。Worker 直接轮询 PostgreSQL 任务表，可靠性更清晰；Redis 以后只降低延迟。

### 7.3 现有 Redis 封装必须先修的点

- get 中 json.load(data) 改为 json.loads(data)。
- ttl = ttl or default_ttl 改为显式判断 None。
- delete 返回真实删除结果。
- invalidate_pattern 同步处理本地 fallback，或生产环境取消本地 fallback。
- 缓存故障可回源；锁、限流、队列故障必须显式失败，不能假装成功。
- 审批、授权、工单、checkpoint、到期计划绝不依赖进程内字典。
- 员工/权限缓存只用于普通查询和 UI；审批人校验、ACL、重复授权检查和执行前校验每次读取 PostgreSQL 最新状态。

## 8. 跨数据库一致性、删除与恢复

### 8.1 知识新增/修改

1. 一个 PostgreSQL 事务内写 knowledge_documents、knowledge_chunks 和 KNOWLEDGE_UPSERT outbox。
2. Outbox Worker 领取事件后，重新读取 PostgreSQL 当前版本，不能盲信旧 payload。
3. 调用 BGE-M3。
4. 以 chunk_id 幂等 upsert Milvus，索引阶段一律写 is_active=false。
5. 每个成功 chunk 回写 INDEXED；所有 chunk 成功且人工审核完成后才允许发布。
6. Milvus 成功但 PG 回写失败时，重复 upsert 不产生重复向量。
7. 失败记录次数、错误、next attempt；超过阈值进入 DEAD_LETTER，支持人工重放。

修改文档时创建新文档版本和新 chunk UUID。新版本全部可用后，在同一个 PG 事务中先把旧版本置 WITHDRAWN，再把新版本置 PUBLISHED，并写激活/删除 Outbox。Worker 激活新向量、删除旧向量，避免“半新半旧”和部分唯一索引冲突。

### 8.2 知识撤回/删除

1. 先在 PG 写 WITHDRAWN，同事务写 KNOWLEDGE_DELETE outbox。
2. 从提交瞬间起，PG 二次校验阻止正文进入模型。
3. Worker 异步按 chunk 主键幂等删除 Milvus 向量；PG 已保证即时不可见，无需依赖 is_active 更新成功。
4. v1:version:knowledge-corpus 递增，使旧 RAG 缓存自然失效；再 best-effort 删除相关 key。
5. 有历史申请/审计引用时只软删除。到保留期且无引用后才考虑硬删除。

### 8.3 Redis 缓存更新

- 先提交 PostgreSQL，再删除/版本化缓存。
- 授权变化时在同一个 PG 事务递增 employees.authz_version，新请求使用新版本 key。
- 缓存删除失败由短 TTL 和版本化 key 兜底。
- Redis 不可用时回源 PostgreSQL，不改变业务状态。

### 8.4 模拟权限 API

1. 审批事务先持久化 grant、execution_task 和唯一 idempotency_key。
2. Worker 每次调用都发送同一个 key。
3. 模拟服务自身也必须对 idempotency_key 建唯一约束，并返回第一次操作结果。
4. HTTP 超时/断连后先查询操作结果，再决定是否重试。
5. 外部成功、PG 完成事务前崩溃时，恢复后查询外部结果并完成本地状态，不重复授权。
6. 定时 reconciliation 比较 PG 有效授权与模拟系统实际状态，发现差异后补偿或告警。

### 8.5 服务重启恢复

- LangGraph 从 PostgreSQL checkpoint 恢复图状态。
- 待审批列表从 approval_steps.PENDING 恢复。
- Worker 扫描 PENDING/RETRY_WAIT 和租约过期 RUNNING 任务。
- 恢复租约过期任务时，把未完成 attempt 标为 UNKNOWN，并先按 idempotency_key 查询模拟系统。
- Worker 扫描租约过期的 outbox_events.PROCESSING，并按重试上限转 RETRY_WAIT 或 DEAD_LETTER。
- 到期回收扫描 access_grants.ACTIVE + valid_until，不依赖 Redis 定时 key。
- Milvus 可由已发布 PostgreSQL chunks 全量重建。
- Redis 可以整体清空，不影响业务正确性。

建议定时对账：

- 租约过期的任务/Outbox。
- APPROVED 但没有执行任务的申请。
- 到期但未创建回收任务的授权。
- INDEXED 状态与 Milvus content_hash 不一致的 chunk。
- PUBLISHED 文档缺少有效向量。
- PostgreSQL 与模拟权限系统授权不一致。
- 停机期间跨过 valid_until 的 ACTIVE 授权；服务恢复后必须补建回收任务。

## 9. 分阶段开发顺序与可验证交付

### 阶段 0：基线、安全与配置收口

内容：

- 统一 star_com 数据库名、主机名、端口和 URL scheme。
- 创建 star_com 的独立非超级用户，移除应用运行时对 postgres 超级用户的依赖。
- 选择一套 PostgreSQL 驱动路径；建议 SQLAlchemy 与 LangGraph 统一基于 Psycopg 3，避免同时维护 psycopg2 + asyncpg。
- 将 SQLAlchemy、psycopg、greenlet、Alembic、langgraph-checkpoint-postgres 固定进依赖。
- 保留 Milvus 3.0.4。requirements.txt 已固定 PyMilvus 3.0.2，安装环境时按依赖文件收口。
- 修复 Redis JSON 读取。
- 在首个模型前把 ORM 基类改为 UUID 主键、每表显式 __tablename__，并配置统一约束命名规范。
- 把 .env、logs、docker 数据、模型权重加入 .gitignore；从 Git 索引移除真实 .env。若密钥曾外发则轮换。
- 提供 .env.example，不含真实密码。
- 建立模拟 SSO/签名 JWT 的最小认证适配器契约；不接受可伪造的员工请求头作为生产式身份。
- 增加 PG/Redis/Milvus/BGE-M3 健康检查。

可验证交付：

- 从干净环境按文档安装依赖后，后端核心模块可以导入。
- /health/dependencies 能报告四类依赖状态和版本。
- Redis set/get/delete 集成测试确认命中真实 Redis，而不是内存 fallback。
- 临时 Milvus Collection 冒烟测试覆盖建表、稠密和稀疏索引、过滤混合检索、upsert 和 delete。
- 仓库扫描没有真实密钥和数据卷文件。

### 阶段 1：PostgreSQL 业务骨架

内容：

- 建立 Alembic。
- 落地 13 张业务表和约束/索引；处理循环 FK 的命名、upgrade 和 downgrade。
- 由固定版本 PostgresSaver setup 创建 4 张技术表；Alembic 另有 1 张 alembic_version。
- 建 Repository/Service 事务边界。
- 加入明确标注为合成数据的部门、员工、直属主管、资源和已有权限种子。

可验证交付：

- 空库 Alembic upgrade -> downgrade -> upgrade 可重复成功，且只管理业务表/迁移元数据。
- PostgresSaver setup 可幂等执行并单独验证版本迁移。
- 数据库实际存在 13 张业务表、4 张 Checkpointer 表和 1 张 Alembic 元数据表。
- 约束测试覆盖重复申请、重复有效授权、非法状态/时长。
- 服务重启后 DRAFT 申请、对话 checkpoint 和待审批记录仍存在。

### 阶段 2：模拟企业权限服务

内容：

- 独立 FastAPI 模拟服务。
- 在独立数据库 star_mock_iam 落地 2 张业务表和自己的 alembic_version；Service Desk 无跨库权限。
- 为模拟服务创建独立非超级用户和独立 Alembic URL，并用权限测试证明两个应用账号不能跨库 CONNECT。
- 查询员工权限、授权、回收、按 idempotency_key 查询操作结果。
- 模拟延迟、500、超时、成功后断连。
- 所有页面和 OpenAPI 明确标注“模拟企业权限系统”。

可验证交付：

- 相同 idempotency_key 调用多次只产生一份授权。
- 相同 idempotency_key 携带不同请求体时返回 409。
- 瞬时 500 回滚后同 key 可重试；成功提交后断连则按 key 查询到 SUCCEEDED。
- 可查询授权起止时间和当前状态。
- “成功后断连”场景可通过查询恢复，不重复授权。

### 阶段 3：最小知识摄入与受控检索

内容：

- 先准备支撑 VPN 流程的少量制度/手册，纵向流程稳定后补足约 30～50 篇。
- PG 保存文档、版本、chunk、引用元数据。
- Outbox 驱动 BGE-M3 与 Milvus。
- Milvus ACL 前置过滤 + PG 二次校验。
- 建立 20～30 条小型检索评测集。

可验证交付：

- 回答返回文档名、版本、章节/页码和 chunk ID。
- 无证据时明确返回“依据不足”，不编造制度。
- 非所属部门用户不能拿到受限正文。
- 伪造 employee_id/department_id 请求参数无效；两个部门相同问题的缓存互不复用。
- 文档撤回后，即使 Redis/Milvus 尚有旧数据也不能返回正文。
- 在 disposable 测试 Collection 中执行清空与重建，并通过数量/hash 对账；不得清空共享 Collection。
- 故障注入“Milvus upsert 成功、PG 回写前崩溃”，重试后只有同一主键向量且最终为 INDEXED。

### 阶段 4：七天 VPN 申请的执行前半程

内容：

- LangGraph：意图识别、缺失字段追问、制度检索、员工/权限查询、确认摘要。
- 首次识别意图后创建 DRAFT request，并以其 ID 作为 thread_id。
- 确认前只做查询，不创建审批/授权任务。

可验证交付：

- “帮我申请 VPN”会追问用途、时长等缺失字段。
- “申请七天 VPN 权限”会给出制度引用和确认摘要。
- 已有有效 VPN 权限时给出明确提示，不重复申请。
- 重启服务后能从原节点继续。

### 阶段 5：申请与人工审批

内容：

- 员工确认后创建/提交申请和直属主管审批步骤。
- Streamlit 审批列表、详情、批准/拒绝。
- 后端身份校验、行锁、乐观锁和重复决定处理。
- 审批完成后恢复 LangGraph。

可验证交付：

- 重复点击确认只产生一张申请。
- 非指定审批人得到 403。
- 篡改请求体 employee_id/department_id 不能改变 token 对应身份。
- 重复批准返回原结果，不重复创建 grant/task。
- 拒绝后不产生执行任务。
- 重启后待审批和后续恢复正常。

### 阶段 6：授权执行、失败恢复与到期回收

内容：

- PostgreSQL Worker 领取 execution_tasks。
- 调用模拟权限 API，记录 execution_attempts。
- 成功后更新 grant/request/audit。
- 到期扫描创建唯一回收任务。
- 对账任务修复外部成功、本地未落库等异常。

可验证交付：

- 多 Worker、重复投递、重复按钮均只产生一次授权。
- 可重试失败保留完整轨迹。
- 外部成功但本地提交前崩溃后可以恢复。
- 测试时使用可控时钟或短有效期验证自动回收。
- Worker 停机跨过 valid_until 后，恢复时仍能扫描并完成回收。
- 回收失败产生告警/DEAD_LETTER，不误报 REVOKED。

完成本阶段才算第一条核心业务链真正打通。

### 阶段 7：扩展首版另外两个场景

内容：

- VPN 故障排查。
- 软件安装咨询/申请。
- 测试环境等访问申请复用 access_resources。
- 查询失败或排障无效自动创建带 attempted_actions 的工单。
- 工单解决后生成知识草稿，人工审核后发布。

可验证交付：

- 无效排障自动携带步骤、结果、错误创建工单。
- 软件咨询有来源；需要安装时进入申请/审批而非模型直接执行。
- 知识草稿未经审核不能检索，发布后可以被引用。

### 阶段 8：简历级工程化收尾

内容：

- 并发、幂等、ACL、故障注入和恢复测试。
- 结构化日志、审计时间线和基础指标。
- PostgreSQL 恢复、Milvus 重建、Redis 清空演练。
- 架构图、状态机、OpenAPI、演示脚本和量化评测结果。
- 核心流程稳定后再接 MCP；A2A 继续后置。

可验证交付：

- 自动化 E2E 覆盖“申请 -> 审批 -> 授权 -> 到期回收”。
- 有一套可重复的失败恢复演示。
- README 明确真实组件和模拟组件边界。
- 能展示检索引用率、ACL 越权用例通过率、重复请求去重、失败恢复时间等指标。

## 10. 实施前必须确认的决策

本设计默认以下取值；如无异议，后续实现按此执行：

1. 7 天按生效时刻起连续 168 小时计算。
2. VPN V1 只做直属主管一级审批。
3. 一张申请只包含一个资源。
4. PostgreSQL 是唯一业务真相源。
5. V1 任务 Worker 轮询 PostgreSQL，不先上 Redis Stream/Celery。
6. Milvus V1 使用一个 Collection，采用 1024 维稠密向量和 BGE-M3 稀疏词元权重，经 RRF 融合检索。Milvus 3.0.4 配 PyMilvus 3.0.2。
7. 权限服务是模拟系统，名称和 UI 不伪装成真实企业系统。
8. V1 先支持全员/单部门知识范围；复杂 RBAC 和多范围 ACL 后置。
9. 模拟权限服务使用独立 star_mock_iam 数据库，Service Desk 只通过 HTTP 访问。

## 11. 参考实现依据

- [LangGraph Checkpoint Postgres](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-postgres)：官方包要求首次使用 setup() 创建并迁移 checkpoint 表；生产流程使用持久化 Checkpointer，不使用仅内存保存。
- [LangGraph Checkpoint Postgres migrations](https://github.com/langchain-ai/langgraph/blob/main/libs/checkpoint-postgres/langgraph/checkpoint/postgres/base.py)：本设计中的 4 张技术表以官方迁移源码为基线，实施时再以固定依赖版本为准。
- [PostgreSQL 18 SELECT / SKIP LOCKED](https://www.postgresql.org/docs/18/sql-select.html)：SKIP LOCKED 适合多个消费者领取队列式工作项，但不适合普通一致性查询。
- [Milvus HNSW](https://milvus.io/docs/hnsw.md) 与 [Filtered Search](https://milvus.io/docs/filtered-search.md)：HNSW 支持 COSINE，过滤检索可在 ANN 前应用元数据条件。即便如此，本项目仍必须在 PostgreSQL 做 ACL 二次校验。
- [BGE-M3 词元权重示例](https://github.com/FlagOpen/FlagEmbedding/tree/master/research/BGE_M3) 和 [Milvus 稀疏索引](https://milvus.io/docs/sparse-inverted-index.md) 对应本地稀疏向量生成与内积检索。
- [Milvus 3.0.4 release matrix](https://github.com/milvus-io/milvus/releases)：Milvus 3.0.4 对应推荐的 Python SDK 版本为 3.0.2。

