# SPL Dashboard 交互式网页技术方案

> 适用场景：BBM CN Commercial Leadership Position（SL2）岗位继任与校准会议展示。  
> 数据语义约定：**Position 表示“岗位”主数据；Talent 表示“人员/候选人”主数据；Nomination 表示“岗位与人员之间的提名关系”。**

---

## 1. 项目目标

1. 在 Dashboard 中按岗位查看 Division、Function、Position、Location、Incumbent、Risk Position、Ready-Now、2–3 Years Ready、3 Years+ Ready、Reminder 等信息。
2. 在 Ready-Now、2–3 Years Ready、3 Years+ Ready 下拉框中搜索并选择人员。
3. 选择人员后，立即保存“岗位—候选人—成熟度阶段”的提名关系。
4. 点击已选择人员，跳转到该岗位下该人员的详细校准页面，对应图 2 的详细信息区域。
5. 每个下拉框保留一个手工输入框，用于补充未进入人员主数据的姓名、备注或临时信息，并且刷新页面后仍能保留。
6. 自动计算并展示业务提醒：
   - 每个岗位至少 2 名继任者；
   - 每个岗位至少 1 名 Ready-Now；
   - 每个岗位至少 1 名 Cross-GB/Cross-Division 候选人；
   - 每名人才最多关联 2 个岗位；
   - Risk Position、任职年限、退休倒计时、Performance 等校验。
7. 支持内部多用户访问、权限控制、操作留痕、数据导入导出及备份。

---

## 2. 现有 Excel 数据理解

上传的工作簿包含两个核心工作表。

### 2.1 `position overview`

该表是岗位概览数据，建议作为 `position` 表的初始导入来源。

| Excel 字段 | 业务含义 | 建议系统字段 |
|---|---|---|
| Division | 事业部 | `division` |
| Function | 职能 | `function_name` |
| Position | 岗位编码/岗位名称 | `position_code`、`position_name` |
| Location | 岗位所在地 | `location` |
| Incumbent | 现任岗位人员 | `incumbent_talent_id` 或 `incumbent_name_snapshot` |
| Vacancy Risk | 岗位空缺风险 | `vacancy_risk` |
| Vacancy Triggers | 风险触发原因 | `vacancy_triggers` |
| Estimated timeline | 预计时间 | `estimated_timeline` |

### 2.2 `position detail`

该表包含岗位现任人员及人员评估信息，可作为人员主数据和岗位详细信息的初始导入来源。

| 数据类别 | 现有字段示例 |
|---|---|
| 岗位信息 | Division、Position、Location、Grade |
| 人员信息 | Incumbent、Gender、Hire Date、In Current Position Since |
| 风险信息 | Retirement countdown、Tenure count、unstable |
| 绩效与人才信息 | Performance、TPinfo、TP Date |
| Career Elements | Cross division、Cross function、International、Leadership、Project |
| 备注 | notes、other forecast |

### 2.3 导入时必须处理的数据质量问题

现有 Excel 中存在空格、大小写、日期序列、不同引号、`Y/N/y/n` 混用、岗位字段合并等情况，导入脚本应完成：

- 去除字段首尾空格；
- 将 `Y/y/Yes` 统一为 `true`，将 `N/n/No` 统一为 `false`；
- 将 Excel 日期序列转换为标准日期；
- 将弯引号、全角逗号等字符标准化；
- 不使用姓名作为永久唯一键；
- 为每个岗位生成稳定的 `position_id`；
- 为每个人员生成稳定的 `talent_id`，优先使用内部员工号的脱敏标识；
- 对一个单元格内包含多个岗位编码的情况进行人工确认或拆分；
- 保存导入批次号，便于回滚和追踪来源。

---

## 3. 是否必须使用数据库

### 3.1 可以不使用数据库，但只适合静态演示

| 存储方式 | 是否需要数据库服务 | 能否刷新后保留 | 多用户共享 | 并发与审计 | 适用范围 |
|---|---:|---:|---:|---:|---|
| 浏览器 `localStorage` / IndexedDB | 否 | 是 | 否 | 很弱 | 单机 Demo、界面贡献展示 |
| 服务器 JSON 文件 | 否 | 是 | 勉强 | 文件锁、冲突、审计困难 | 单用户或极小型 PoC |
| Excel 文件直接写回 | 否 | 是 | 较差 | 并发写容易冲突 | 临时过渡，不建议作为正式后端 |
| SharePoint List | 不需要自行运维数据库 | 是 | 是 | 一般 | 已有 Microsoft 365 权限、数据量较小时 |
| SQLite | 不需要独立数据库服务器 | 是 | 有限 | 单实例低并发可用 | 单台服务器、小规模 PoC |
| PostgreSQL | 是 | 是 | 是 | 完整 | 多用户正式使用，推荐 |

### 3.2 推荐结论

- **仅做界面贡献展示、单人演示：** React 静态页面 + `localStorage`，部署最简单。
- **需要多人在校准会议中共同使用：** 必须使用服务端存储，推荐 PostgreSQL。
- **暂时无法申请 PostgreSQL：** 可先使用 SQLite，后续通过 SQLAlchemy 和 Alembic 平滑迁移到 PostgreSQL。
- **已有 SharePoint 权限且不希望维护服务器：** 可将 SharePoint List 作为中间方案，但复杂查询、版本控制和并发体验通常不如 PostgreSQL。

不建议将正式版本的数据仅保存在浏览器或 Excel 中，因为 Ready-Now 选择、手工输入、会议结果、修改历史都会因设备、浏览器和文件并发而产生不可控风险。

---

## 4. 推荐技术栈

### 4.1 正式版本技术栈

| 层级 | 推荐技术 | 作用 |
|---|---|---|
| 前端 | React 19 + TypeScript + Vite | Dashboard、搜索下拉框、详情页、表单交互 |
| UI 组件 | Ant Design 或 MUI，按博世品牌规范定制 | Table、Autocomplete、Drawer、Form、Tag、Alert |
| 状态管理 | TanStack Query + Zustand | 服务端数据缓存、局部页面状态 |
| 路由 | React Router | Dashboard 与人员详情页跳转 |
| 后端 | Python 3.12 + FastAPI | REST API、权限、业务规则、Excel 导入 |
| ORM | SQLAlchemy 2.x | 数据访问层，兼容 SQLite/PostgreSQL |
| 数据校验 | Pydantic 2.x | 请求和响应模型校验 |
| 数据库迁移 | Alembic | 数据库版本管理 |
| 数据库 | PostgreSQL 16 | 正式数据持久化、并发、事务、审计 |
| 身份认证 | 公司批准的 OIDC/SSO，例如企业 Entra ID 或内部身份平台 | 单点登录和用户识别 |
| 反向代理 | Nginx | HTTPS、静态文件、API 转发 |
| 部署 | Docker / Docker Compose；生产环境可用 Kubernetes/OpenShift | 标准化部署 |
| 测试 | Pytest、Vitest、Playwright | 后端、前端和端到端测试 |
| 日志 | Python Structured Logging + 容器日志平台 | 操作排错和审计 |

### 4.2 不使用数据库的 Demo 技术栈

- React + TypeScript + Vite；
- IndexedDB，推荐使用 `Dexie.js` 封装；
- Excel 初始数据转为 JSON 静态文件；
- Nginx 托管静态网站；
- 所有修改仅保存在当前浏览器；
- 页面增加“导出 JSON/Excel”按钮，避免数据完全无法带走。

该模式不需要后端，但**不同电脑、不同浏览器、不同用户之间无法共享修改结果**。

---

## 5. 总体系统架构

```mermaid
flowchart LR
    U[内部用户浏览器] -->|HTTPS / SSO| N[Nginx / Ingress]
    N --> FE[React 前端]
    N --> API[FastAPI 后端]
    API --> PG[(PostgreSQL)]
    API --> IMP[Excel 导入服务]
    IMP --> X1[position overview]
    IMP --> X2[position detail]
    API --> AUDIT[操作日志 / 审计记录]
```

### 5.1 组件职责

- **React 前端：** 展示岗位列表、统计卡片、下拉候选人、手工输入框、人员详情及校准结果。
- **FastAPI：** 处理人员搜索、提名保存、业务规则校验、详情读取、Excel 导入和权限判断。
- **PostgreSQL：** 保存岗位、人员、提名、手工输入、校准结果和操作历史。
- **Nginx/Ingress：** 提供统一内部访问地址、TLS、反向代理和静态资源缓存。

---

## 6. 领域模型设计

### 6.1 核心实体

1. **Position：岗位数据**  
   例如 `ME/CTG-CN`。一个岗位可关联多个候选人。

2. **Talent：人员数据**  
   例如候选人或现任岗位人员。一个人员可被提名到最多两个岗位。

3. **Nomination：岗位提名关系**  
   记录某个人被提名到某个岗位的成熟度阶段，如 Ready-Now、2–3 Years、3 Years+。

4. **Calibration Result：校准会议结果**  
   保存图 2 底部的 Ready-now、2–3 years、3–5 years 和 Development Action。

5. **Talent Assessment：人员评估信息**  
   保存 Competency & Leadership、Potential & Willingness、Mobility Check、Career Elements、Performance、TP 信息等。

6. **Audit Log：操作日志**  
   保存谁在什么时间修改了哪个岗位、哪个人员和什么字段。

### 6.2 实体关系图

```mermaid
erDiagram
    POSITION ||--o{ NOMINATION : contains
    TALENT ||--o{ NOMINATION : nominated_to
    POSITION ||--o{ CALIBRATION_RESULT : has
    TALENT ||--o{ CALIBRATION_RESULT : evaluated_in
    TALENT ||--o| TALENT_ASSESSMENT : has
    USER ||--o{ AUDIT_LOG : creates
    NOMINATION ||--o{ AUDIT_LOG : changes

    POSITION {
      uuid id PK
      string position_code UK
      string position_name
      string division
      string function_name
      string location
      uuid incumbent_talent_id FK
      boolean vacancy_risk
      text vacancy_triggers
      string estimated_timeline
      int version
    }

    TALENT {
      uuid id PK
      string employee_ref UK
      string display_name
      string grade
      string location
      string status
    }

    NOMINATION {
      uuid id PK
      uuid position_id FK
      uuid talent_id FK
      string readiness_level
      string source_type
      text manual_input
      boolean cross_gb
      int sort_order
      string status
    }
```

---

## 7. PostgreSQL 表结构建议

以下是核心结构示例，实际字段应由 HR、业务负责人和数据保护负责人确认。

```sql
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TYPE readiness_level AS ENUM (
  'READY_NOW',
  'READY_2_3_YEARS',
  'READY_3_PLUS_YEARS'
);

CREATE TYPE nomination_source AS ENUM (
  'DROPDOWN',
  'MANUAL'
);

CREATE TABLE position (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  position_code VARCHAR(120) NOT NULL UNIQUE,
  position_name VARCHAR(200),
  division VARCHAR(50) NOT NULL,
  function_name VARCHAR(80),
  location VARCHAR(80),
  incumbent_talent_id UUID,
  incumbent_name_snapshot VARCHAR(160),
  vacancy_risk BOOLEAN NOT NULL DEFAULT FALSE,
  vacancy_triggers TEXT,
  estimated_timeline VARCHAR(100),
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  version INTEGER NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE talent (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  employee_ref VARCHAR(100) UNIQUE,
  display_name VARCHAR(160) NOT NULL,
  grade VARCHAR(40),
  division VARCHAR(50),
  function_name VARCHAR(80),
  location VARCHAR(80),
  performance VARCHAR(20),
  tp_info VARCHAR(50),
  tp_year INTEGER,
  current_position_since DATE,
  retirement_countdown VARCHAR(30),
  tenure_count VARCHAR(30),
  is_unstable BOOLEAN,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE position
  ADD CONSTRAINT fk_position_incumbent
  FOREIGN KEY (incumbent_talent_id) REFERENCES talent(id);

CREATE TABLE talent_assessment (
  talent_id UUID PRIMARY KEY REFERENCES talent(id) ON DELETE CASCADE,
  competency_leadership TEXT,
  potential_willingness TEXT,
  mobility_check TEXT,
  cross_division BOOLEAN,
  cross_function BOOLEAN,
  international_experience BOOLEAN,
  leadership_experience BOOLEAN,
  project_experience BOOLEAN,
  movement_notes TEXT,
  updated_by VARCHAR(160),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE nomination (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  position_id UUID NOT NULL REFERENCES position(id) ON DELETE CASCADE,
  talent_id UUID REFERENCES talent(id),
  readiness readiness_level NOT NULL,
  source_type nomination_source NOT NULL,
  manual_input TEXT,
  cross_gb BOOLEAN NOT NULL DEFAULT FALSE,
  sort_order INTEGER NOT NULL DEFAULT 1,
  status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',
  created_by VARCHAR(160) NOT NULL,
  updated_by VARCHAR(160) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (
    (source_type = 'DROPDOWN' AND talent_id IS NOT NULL)
    OR
    (source_type = 'MANUAL' AND manual_input IS NOT NULL)
  )
);

CREATE UNIQUE INDEX uq_nomination_position_talent_readiness
  ON nomination(position_id, talent_id, readiness)
  WHERE talent_id IS NOT NULL;

CREATE TABLE calibration_result (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  position_id UUID NOT NULL REFERENCES position(id) ON DELETE CASCADE,
  talent_id UUID NOT NULL REFERENCES talent(id) ON DELETE CASCADE,
  calibration_year INTEGER NOT NULL,
  ready_now_result TEXT,
  ready_2_3_result TEXT,
  ready_3_5_result TEXT,
  development_action TEXT,
  meeting_status VARCHAR(30) NOT NULL DEFAULT 'DRAFT',
  version INTEGER NOT NULL DEFAULT 1,
  updated_by VARCHAR(160),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE(position_id, talent_id, calibration_year)
);

CREATE TABLE audit_log (
  id BIGSERIAL PRIMARY KEY,
  user_id VARCHAR(160) NOT NULL,
  action VARCHAR(40) NOT NULL,
  entity_type VARCHAR(50) NOT NULL,
  entity_id UUID,
  before_data JSONB,
  after_data JSONB,
  request_id VARCHAR(80),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 7.1 手工输入的保存方式

下拉框下方的输入框不应只作为前端临时状态。建议保存到 `nomination.manual_input`：

- 从下拉框选择已有人员：`source_type = DROPDOWN`，保存 `talent_id`；
- 输入临时姓名或补充信息：`source_type = MANUAL`，保存 `manual_input`；
- 若同时需要“选择人员 + 备注”，可增加 `nomination_note` 字段，不与 `manual_input` 混用；
- 页面刷新时，前端从 API 重新读取并回填；
- 每次修改写入 `audit_log`。

---

## 8. 图 1 Dashboard 页面设计

### 8.1 页面模块

1. **顶部指标卡片**
   - Total Positions；
   - Ready-Now Covered；
   - 2–3 Years Ready；
   - 3 Years+ Ready；
   - Risk Position；
   - Cross-GB Covered。

2. **规则校验卡片**
   - 2 Successors / Position；
   - 1 Ready-Now / Position；
   - 1 Cross-GB / Position；
   - Max 2 Positions / Talent。

3. **岗位表格**
   - Division；
   - Function；
   - Position；
   - Location；
   - Incumbent；
   - Risk Position；
   - Ready-Now；
   - 2–3 Years Ready；
   - 3 Years+ Ready；
   - Reminder。

### 8.2 下拉框交互设计

每个成熟度列使用“可搜索组合框 + 手工输入框”组件：

```text
Ready-Now
┌──────────────────────────┐
│ Search / Select talent ▼ │
└──────────────────────────┘
Manual / Notes
┌──────────────────────────┐
│ Type name or note...     │
└──────────────────────────┘
        Saved 12:36
```

推荐行为：

1. 点击下拉框后，按姓名、员工编号、Division、Function、Location 模糊搜索。
2. 选中人员后，前端调用保存接口。
3. 保存成功后将人员显示为可点击链接或 Tag。
4. 点击人员名称，跳转到详细页：

```text
/positions/{positionId}/talents/{talentId}/calibration?year=2027
```

5. 手工输入框使用 600–1000 ms 防抖自动保存，并在失焦时再次保存。
6. 显示 `Saving...`、`Saved`、`Save failed` 状态，不允许静默失败。
7. 若同一人员已被提名到两个岗位，第三次选择时阻止保存并提示对应岗位。
8. 删除提名时使用软删除或状态字段，便于恢复和审计。

### 8.3 Ready-Now 选择后的跳转流程

```mermaid
sequenceDiagram
    actor User as 用户
    participant UI as Dashboard
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Detail as Calibration Detail

    User->>UI: 在 Ready-Now 下拉框选择人员
    UI->>API: POST /positions/{id}/nominations
    API->>DB: 校验并保存提名
    DB-->>API: nomination_id
    API-->>UI: 保存成功 + 校验结果
    UI->>UI: 更新统计卡与 Reminder
    User->>UI: 点击已选人员
    UI->>Detail: 跳转 positionId + talentId
    Detail->>API: GET 校准详情
    API->>DB: 查询岗位、人员、评估、会议结果
    DB-->>API: 聚合数据
    API-->>Detail: 返回详情页数据
```

---

## 9. 图 2 详细页设计

详细页不是单纯的“人员详情”，而是**某个人员针对某个岗位的提名与校准详情**。因此 URL 必须同时包含 `positionId` 和 `talentId`，避免同一人员被提名到不同岗位时数据混淆。

### 9.1 页头

- Position Nomination；
- Calibration Year，例如 2027；
- `Ready for {Position Code}`；
- Division；
- Function；
- 页面序号或岗位序号；
- 返回 Dashboard；
- Save Draft、Submit Result。

### 9.2 左侧人员信息卡

- 头像或默认头像；
- Display Name；
- 脱敏后的员工标识；
- Age 或年龄区间；
- Org Unit；
- Salary Grade；
- Function；
- Key to Retain；
- Current Position；
- Position Since；
- Seniority；
- Span of Control。

### 9.3 中间评估区域

- Competency & Leadership；
- Potential & Willingness；
- Mobility Check；
- Career Elements：
  - Cross-Division；
  - Cross-Function；
  - International；
  - Leadership；
  - Project；
- Movement Notes。

### 9.4 右侧检查区域

- Performance Check；
- Tenure Check；
- Retirement Check；
- TP Info；
- TP2/TP3 Career Element；
- Readiness Pool。

每一项应由后端规则返回 `MEET / NOT_MEET / WARNING / NOT_AVAILABLE`，前端只负责展示，避免业务规则散落在页面代码中。

### 9.5 底部 Calibration Meeting Result

- Ready-now for position；
- 2–3 years ready for position；
- 3–5 years ready for position；
- Development Action；
- 具体岗位、具体能力、完成时限、Owner；
- Draft / Submitted 状态；
- Last updated by / Last updated at。

### 9.6 保存策略

- 文本字段每 800 ms 防抖自动保存；
- 点击离开页面前检查未保存状态；
- `Submit Result` 后默认只读，管理员可重新打开；
- 使用 `version` 字段进行乐观锁控制；
- 当两名用户同时编辑时，后提交者收到冲突提示，不直接覆盖前一个人的数据。

---

## 10. 后端 API 设计

### 10.1 Dashboard

| 方法 | API | 用途 |
|---|---|---|
| GET | `/api/v1/dashboard/summary` | 获取顶部指标和规则卡片 |
| GET | `/api/v1/positions` | 分页、筛选岗位列表 |
| GET | `/api/v1/positions/{position_id}` | 获取岗位详情 |
| GET | `/api/v1/positions/{position_id}/reminders` | 获取岗位业务提醒 |

### 10.2 人员搜索与提名

| 方法 | API | 用途 |
|---|---|---|
| GET | `/api/v1/talents/search?q=&position_id=&limit=20` | 下拉框模糊搜索人员 |
| POST | `/api/v1/positions/{position_id}/nominations` | 新建人员提名或手工输入 |
| PATCH | `/api/v1/nominations/{nomination_id}` | 修改成熟度、备注、顺序 |
| DELETE | `/api/v1/nominations/{nomination_id}` | 删除或停用提名 |
| GET | `/api/v1/talents/{talent_id}/position-count` | 检查人员已关联岗位数 |

### 10.3 详细页与校准结果

| 方法 | API | 用途 |
|---|---|---|
| GET | `/api/v1/positions/{position_id}/talents/{talent_id}/calibration?year=2027` | 获取图 2 全部数据 |
| PATCH | `/api/v1/talents/{talent_id}/assessment` | 保存人员评估字段 |
| PUT | `/api/v1/positions/{position_id}/talents/{talent_id}/calibration/{year}` | 保存会议结果 |
| POST | `/api/v1/positions/{position_id}/talents/{talent_id}/calibration/{year}/submit` | 提交并锁定结果 |

### 10.4 导入导出

| 方法 | API | 用途 |
|---|---|---|
| POST | `/api/v1/import/excel/preview` | 预览 Excel 导入及错误 |
| POST | `/api/v1/import/excel/commit` | 正式导入 |
| GET | `/api/v1/export/excel` | 导出当前 Dashboard 数据 |
| GET | `/api/v1/audit-logs` | 管理员查看修改记录 |

---

## 11. 关键业务规则

建议由后端统一实现以下规则，并将计算结果返回给前端：

```text
RULE-01 每个 Position 至少有 2 名有效继任者。
RULE-02 每个 Position 至少有 1 名 READY_NOW 人员。
RULE-03 每个 Position 至少有 1 名 Cross-GB/Cross-Division 人员。
RULE-04 每个 Talent 最多关联 2 个有效 Position。
RULE-05 同一 Talent 不允许在同一 Position、同一 Readiness 中重复。
RULE-06 Risk Position 为 Yes 时必须填写风险原因或 Trigger。
RULE-07 手工输入候选人时必须填写原因或备注。
RULE-08 Submit 前必须完成必填的 Calibration Result。
RULE-09 已提交结果只允许管理员或指定 Owner 重新打开。
```

Dashboard 的 Reminder 不应直接存成固定文本，而应根据规则实时计算，例如：

```json
{
  "positionId": "...",
  "severity": "ERROR",
  "codes": ["NO_READY_NOW", "INSUFFICIENT_SUCCESSORS", "NO_CROSS_GB"],
  "message": "No ready-now; need 2 more successors; no cross-GB"
}
```

---

## 12. 权限与数据安全

该应用涉及人员绩效、继任、退休倒计时、人才盘点等敏感 HR 数据，部署前必须完成内部数据保护和信息安全评估。

### 12.1 建议角色

| 角色 | 权限 |
|---|---|
| Viewer | 只读查看 Dashboard 和已授权详情 |
| Calibration Editor | 修改被授权岗位的提名与校准结果 |
| HR Admin | 导入数据、管理岗位、解锁结果、查看审计 |
| System Admin | 系统配置和运维，不默认查看业务敏感字段 |

### 12.2 最小化原则

- 不在浏览器控制台、URL、日志中输出姓名以外的敏感字段；
- 不使用出生日期作为前端展示必需字段，可改为年龄区间或退休倒计时；
- 员工号使用脱敏引用，不在页面暴露完整标识；
- 数据库备份加密；
- 所有访问必须使用 HTTPS；
- API 按用户身份进行岗位级授权；
- 审计日志中记录修改，但避免重复复制过多敏感内容；
- 前端不得把全部人员数据一次性下载到浏览器，只返回搜索结果所需字段；
- Production 环境禁止使用默认数据库密码和共享账号。

---

## 13. 博世内部部署建议

具体平台名称和准入要求需要由所在组织的 IT、InfoSec、Data Privacy 和 HR 数据负责人确认。技术上有以下可行路径。

### 13.1 方案 A：现有内部 Linux 服务器 + Docker Compose

**适合：** 贡献展示、PoC、少量内部用户、快速上线。

部署组件：

- `spl-frontend`：React 构建后的静态文件，由 Nginx 提供；
- `spl-api`：FastAPI；
- `spl-db`：PostgreSQL；
- `spl-nginx`：统一入口和 HTTPS；
- Docker Volume：数据库持久化；
- 内部 DNS：例如 `spl-dashboard.<internal-domain>`。

优点：

- 与现有公司 Linux 服务器工作方式一致；
- 部署快、成本低；
- 数据留在内部网络；
- 后续可迁移到 Kubernetes/OpenShift。

注意事项：

- 服务器必须允许 Docker 和持久化卷；
- 需要 IT 提供内部域名、证书、防火墙和备份策略；
- PostgreSQL 端口不应暴露给普通用户网络；
- 仅 Nginx 的 443 端口对内部用户开放。

### 13.2 方案 B：内部 Kubernetes / OpenShift 平台

**适合：** 正式生产、跨部门使用、高可用和标准化运维。

建议部署：

- 前端和后端分别创建 Deployment；
- 通过 Ingress/Route 暴露内部 HTTPS 地址；
- 数据库使用平台批准的托管 PostgreSQL，或由 DBA 管理；
- Secret 保存数据库连接和 OIDC 配置；
- ConfigMap 保存非敏感配置；
- 定时 Job 进行备份或数据同步；
- 日志接入企业日志平台。

这是正式版本的优先方向，但需要企业平台资源和审批。

### 13.3 方案 C：企业云租户

在内部云政策允许时，可部署为：

- 前端：静态 Web Hosting 或 App Service；
- 后端：Container Apps / App Service / Kubernetes；
- 数据库：托管 PostgreSQL；
- 登录：企业 OIDC/SSO；
- 网络：Private Endpoint、内部 VNet、禁止公网数据库访问。

该方案必须经过企业云、数据驻留和隐私审批，不能直接使用个人云账号部署。

### 13.4 方案 D：纯静态内部网站

**适合：** 仅展示交互原型，不作为正式数据系统。

- React 编译为静态文件；
- 数据保存在 IndexedDB；
- 部署到任何内部静态 Web Server；
- 提供“导入 Excel”和“导出 JSON”功能。

该方案不支持真正的多人协作，不能作为正式校准会议的数据源。

### 13.5 推荐部署路径

```text
阶段 1：本地 React 原型 + IndexedDB，验证页面和流程
阶段 2：内部 Linux + Docker Compose + PostgreSQL，完成可用 PoC
阶段 3：接入企业 SSO、权限、审计和备份
阶段 4：迁移到内部 Kubernetes/OpenShift 或批准的企业云平台
```

---

## 14. Docker Compose PoC 示例

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: spl_dashboard
      POSTGRES_USER: spl_app
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - spl_pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U spl_app -d spl_dashboard"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks: [spl_internal]

  api:
    build: ./backend
    environment:
      DATABASE_URL: postgresql+psycopg://spl_app:${POSTGRES_PASSWORD}@db:5432/spl_dashboard
      APP_ENV: production
      OIDC_ISSUER: ${OIDC_ISSUER}
      OIDC_CLIENT_ID: ${OIDC_CLIENT_ID}
    depends_on:
      db:
        condition: service_healthy
    networks: [spl_internal]

  frontend:
    build: ./frontend
    depends_on: [api]
    networks: [spl_internal]

  nginx:
    image: nginx:alpine
    ports:
      - "443:443"
    volumes:
      - ./deploy/nginx.conf:/etc/nginx/nginx.conf:ro
      - ./deploy/certs:/etc/nginx/certs:ro
    depends_on: [frontend, api]
    networks: [spl_internal]

volumes:
  spl_pgdata:

networks:
  spl_internal:
    internal: true
```

生产环境中不应将密码写入仓库，应由企业 Secret 管理平台或受控环境变量注入。

---

## 15. 建议项目目录

```text
spl-dashboard/
├─ frontend/
│  ├─ src/
│  │  ├─ pages/
│  │  │  ├─ DashboardPage.tsx
│  │  │  └─ CalibrationDetailPage.tsx
│  │  ├─ components/
│  │  │  ├─ PositionTable/
│  │  │  ├─ TalentAutocomplete/
│  │  │  ├─ ManualInputAutosave/
│  │  │  ├─ ReminderBadge/
│  │  │  └─ CalibrationForm/
│  │  ├─ api/
│  │  ├─ routes/
│  │  ├─ stores/
│  │  └─ types/
│  └─ Dockerfile
├─ backend/
│  ├─ app/
│  │  ├─ api/v1/
│  │  ├─ models/
│  │  ├─ schemas/
│  │  ├─ services/
│  │  │  ├─ nomination_service.py
│  │  │  ├─ rule_engine.py
│  │  │  └─ excel_import_service.py
│  │  ├─ repositories/
│  │  ├─ security/
│  │  └─ main.py
│  ├─ alembic/
│  ├─ tests/
│  └─ Dockerfile
├─ deploy/
│  ├─ nginx.conf
│  ├─ docker-compose.yml
│  └─ k8s/
├─ scripts/
│  ├─ import_excel.py
│  └─ backup_postgres.sh
└─ README.md
```

---

## 16. 前端核心状态定义示例

```ts
export type ReadinessLevel =
  | 'READY_NOW'
  | 'READY_2_3_YEARS'
  | 'READY_3_PLUS_YEARS';

export interface Position {
  id: string;
  positionCode: string;
  positionName?: string;
  division: string;
  functionName?: string;
  location?: string;
  incumbentName?: string;
  vacancyRisk: boolean;
  nominations: Nomination[];
  reminders: Reminder[];
}

export interface TalentOption {
  id: string;
  employeeRefMasked?: string;
  displayName: string;
  division?: string;
  functionName?: string;
  location?: string;
  positionCount: number;
}

export interface Nomination {
  id: string;
  positionId: string;
  talent?: TalentOption;
  readiness: ReadinessLevel;
  sourceType: 'DROPDOWN' | 'MANUAL';
  manualInput?: string;
  nominationNote?: string;
  updatedAt: string;
}
```

---

## 17. Excel 导入实施方式

### 17.1 推荐流程

1. 管理员上传 Excel；
2. 后端读取 `position overview` 和 `position detail`；
3. 对岗位编码、人员、日期、Y/N 字段进行标准化；
4. 生成“新增、更新、冲突、错误”预览；
5. 管理员确认后提交；
6. 使用数据库事务一次性写入；
7. 保存导入批次和原始文件哈希；
8. 失败时整体回滚，不产生半导入数据。

### 17.2 关键匹配规则

- 岗位优先按 `position_code` 匹配；
- 人员优先按内部员工唯一标识匹配；
- 若只有姓名，则必须由管理员确认重名情况；
- Excel 中的 Incumbent 应作为岗位与人员的关联，不应只保留文本；
- `position overview` 和 `position detail` 出现同一岗位但信息不一致时，进入冲突清单，不自动覆盖。

---

## 18. 实施阶段与交付物

### 阶段 1：原型验证

- 还原图 1 Dashboard；
- 还原图 2 详情页；
- 使用静态 JSON 或 IndexedDB；
- 实现选择、跳转、手工输入和刷新保留；
- 验证业务流程和页面布局。

### 阶段 2：后端与数据库

- 建立 FastAPI 项目；
- 建立 PostgreSQL 表结构和 Alembic；
- 实现岗位、人员、提名、校准接口；
- 实现 Excel 导入和导出；
- 实现规则引擎和 Reminder。

### 阶段 3：企业能力

- 接入 SSO；
- 建立角色和岗位级权限；
- 审计日志；
- 数据备份与恢复；
- HTTPS 和内部域名；
- 安全测试。

### 阶段 4：上线与验收

- 部署内部测试环境；
- 导入脱敏测试数据；
- 进行 UAT；
- 修复并发、权限和数据质量问题；
- 部署生产环境；
- 提供操作手册和运维手册。

---

## 19. 验收标准

1. Dashboard 正确显示所有岗位和汇总指标。
2. Ready-Now、2–3 Years、3 Years+ 均支持搜索选择人员。
3. 人员选择保存后，刷新页面仍然存在。
4. 点击已选择人员可进入与当前 Position 对应的详细页。
5. 同一人员在不同 Position 下的校准结果互不覆盖。
6. 手工输入内容自动保存，刷新和重新登录后仍能恢复。
7. 每个人员最多两个岗位的规则能够阻止第三次提名。
8. 每个岗位的继任者数量、Ready-Now、Cross-GB 规则正确计算。
9. 未保存、保存失败、并发冲突均有明确提示。
10. 所有修改均能追踪到操作用户和时间。
11. 普通用户无法访问未授权岗位和敏感人员数据。
12. Excel 导入出现冲突时不会静默覆盖数据。
13. 数据库备份能够在测试环境成功恢复。

---

## 20. 最终推荐方案

### 建议用于本项目的目标架构

```text
React + TypeScript + Vite
        ↓ HTTPS
Nginx / Internal Ingress
        ↓
FastAPI + SQLAlchemy + Alembic
        ↓
PostgreSQL
        ↓
Internal SSO + RBAC + Audit Log
```

### 建议的实际推进方式

- 第一版先在现有内部 Linux 服务器上通过 Docker Compose 部署；
- 数据库使用 PostgreSQL，而不是浏览器本地存储；
- Excel 仅作为初始化导入和结果导出渠道，不作为在线系统的主存储；
- Dashboard 中的人员选择和手工输入都保存为 `Nomination` 数据；
- 详情页以 `positionId + talentId + calibrationYear` 唯一定位；
- 完成 PoC 后，再根据内部 IT 平台情况迁移到 Kubernetes/OpenShift 或批准的企业云环境；
- 正式展示前完成 HR 数据最小化、SSO、权限、审计和数据保护审批。

该方案既可以满足图 1 的可交互岗位 Dashboard，也能实现图 2 的人员详细校准页面，并能够保证下拉选择、手工输入、业务规则和会议结果长期可靠保存。
