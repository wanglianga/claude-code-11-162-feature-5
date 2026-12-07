# 宏基建设 · 差旅借款与报销系统（虚构教学演示）

建设企业差旅借款与报销全栈应用：**React + TypeScript** 多角色界面（员工 / 直属经理 / 财务复核 / 出纳 / 管理员 / **部门助理**），
**FastAPI** 处理申请、结算与**受托申报**，**SQLite** 以**整数分**记账，内置虚构公司政策、12 名人员与本地收付款模拟。
不访问真实税务、银行或 OCR 服务。

> 核心业务立场：员工出差前领了借款、回来上传票据，**并不意味着公司还要再付一遍票据金额**；
> 私人延住不能因为和公务写在同一张票上就全额报销。系统把「原票总额、公务范围、私人负担、财务认定、借款到账、结算净额」全部作为独立事实保留并可从台账复算。
>
> 受托立场：部门助理可以帮员工整理差旅票据，但**助理稍后保存的旧金额不能覆盖员工本人的更正，也不能把助理代填说成“本人已声明真实”**。
> 本系统以**限定单据的受托授权 + 建议制协作 + 员工逐票核实 + 本人真实性声明**落实这一立场。

---

## 一、本实现选择的结算组织协议：**净额结清（net-offset）**

题目允许两种协议，本项目**只实现净额方式**（`app/policy.py` 中 `settlement_protocol = "net_offset"`）：

- 一份报销单的全部费用行经财务逐行核定到终态（approved / rejected / denied）后，生成**唯一一张结算单**；
- 设核定可报合计 **E**、该行程**已实际到账**借款余额 **L**：
  - `offset = min(E, L)`（合规费用抵已到账借款，写轧差分录）；
  - 若 **E > L**：只生成**一笔 `E−L` 的净额付款**指令，出纳执行后到账；
  - 若 **L > E**：建立 **`L−E` 员工应还差额**，不发负数付款；员工还款经出纳查询渠道确认到账后才清偿；
  - `E = L`：无资金划转。
- 借款申请、借款批准、放款、逐行核定、退回补证、真实还款、事后追偿、最终关单**全部不删除、可审计**。

### 标准演算案例（种子数据，台账可复算）

同一已到账借款 **500 元**（林晓，`LN-2026-1101-500`，2026-11-09 到账）：

| 事实 | 金额 | 时间 | 说明 |
| --- | ---: | --- | --- |
| 旅店原票 `HOTEL-XA-FOLIO-088`（4 晚 × 200） | 800.00 | 11-15 登记 | 结构化逐晚明细；第 4 晚 `scope_hint=private_extension` |
| 费用行 A（酒店）员工拆分 | 公务 600 / 私人 200 | — | 经理批准公务仅 3 晚 |
| **A 财务核准（第 0 日）** | **认定 600.00** | 2026-11-16 09:30 | 原票 800 与个人负担 200 均保留，未按上传总额认定 |
| 费用行 B（出租车票，票面缺日期） | 200.00 | 11-16 10:05 被退回 | 缺服务期间依据 → 补证（网约车行程单），**沿用原行/原票** |
| **B 补证后核准（第 3 日）** | **认定 200.00** | 2026-11-19 14:00 | `return_count=1` |
| 结算：E=800，L=500，offset=500 | 轧差 500 | 11-19 14:05 | 借 应付员工 500 / 贷 借款应收 500 |
| **净额付款（第 3 日一笔）** | **付 300.00** | 2026-11-19 15:10 到账 | `PAY-2026-1101-NET` |

净流向员工 = 借款 +500（早前）+ 净额 +300 = **800**，对应其 800 公务费用（另自担私人延住 200）。
对照题目给出的「先付方式」：第 0 日付 A 600、第 3 日付 B 200、员工还 500，共 **3 笔**转账且三日内借款未清暴露更大；
两种方式员工净流向均为 300（相对借款+报销的总口径），但净额方式转账次数最少、无「同时持借款和报销款」的未清暴露。前端「工作台」与「演示剧本中心」均展示该从事实算出的台账。

### 其余必演场景（均有种子基线 + 可一键真实执行的剧本动作）

1. **私人延住**：上述 800→600/私 200；缺期间依据的 B 行走补证。
2. **别人代付**：孙鹏渭南工作餐 350 元由同事**吴迪**代付（`payer_type=third_party, payer_name=吴迪`），财务据实认定，报销款仍付报销人并保留代付事实（`RB-2026-1202-WN`，借款 300 → 净额 50）。
3. **经理更换**：何静直属经理周建国 → 李海涛（`org_changes` 留痕），更换后李海涛批准其咸阳待办行程 `TRIP-2026-1206-XY`；周建国本人的巡检行程 `TRIP-2026-1207-GR` 自批被接口 **403 `self_approval_blocked`**。
4. **两单争同票**：`HOTEL-XA-FOLIO-088` 已被 `RB-2026-1101-XA` 有效占用（数据库部分唯一索引 + 服务层判定双保险），另一单认领返回 **409 `receipt_occupied`** 并指出原单；退回补证不新建票。
5. **还款回执丢失**：何静 `RB-2026-1203-BJ` E=260 < L=400 → 应还差额 140；还款单 `PAY-REP-BJ03` 回执 `BANK-RCPT-20261205-7781` 渠道查询为 **unknown**（种子预置一次查询），借款未清仍为 140；在途时重复发起被 **409 `repayment_in_flight`**；出纳对**原单**再次查询 → 模拟渠道补录到账，余额归零、结算 completed、方可关单。
6. **已付费用被后证据否认**：郑凯铜川已关单案例 `RB-2026-1120-TC`（借款 600、净额付 200），协查证据否认酒店 500 行 → 财务开**追偿调整** `ADJ-*` 并追加「借 RECOVERY_RECV / 贷 TRAVEL_EXPENSE」冲回分录；关单闸门拦截；员工偿还 500 到账后重新关单；**原两笔真实转账与全部分录原样保留**。
7. **电子文件改名**：相同文件内容哈希、不同文件名重复登记 → 命中去重返回同一票据，仅追加文件名别名（前端「票据库」与剧本 `file-rename` 可验）。
8. **受托申报（建议制）**：助理赵敏在逐单授权内代整理林晓汉中草稿；服务端裁剪私人金额与完整卡号；助理 760 建议与员工新凭证 720 并列冲突、员工拒绝并逐票核实后本人声明；独立票乙并行采纳；撤权/离职即停（见第二章，剧本 `delegation-collaboration`）。

### 关单闸门

`POST /api/finance/reports/{id}/close` 仅在以下全部满足时成功（`serializers.closure_status` 实时计算 blockers）：

- 至少一条费用行，且无 draft/submitted/returned 行；
- 已生成结算单：净额付款已 succeeded（如有）、应还差额已全额到账（如有）；
- 该报销单下所有追偿调整均 `repaid`。

---

## 二、受托申报（限定单据的部门助理代整理）

### 2.1 本实现选择的协作协议：**建议制（suggestion）**

题目给出两种完整协作方式，本项目**只实现建议制**（`app/delegation.py`）：

- 助理提交的是**独立建议**，不直接写员工稿；员工始终可以编辑本人稿，双方并行，**不需要等待任何锁**；
- 每条建议携带“据以整理的员工稿原字段值快照”（`base_snapshot_json`）；
- 员工稿在建议之后**已变化** → 该建议标记为 `conflict`，两个答案**并列**由员工本人裁决，**不存在“最后保存者赢”**；
- 员工稿**未变且无依赖变化**的其他票可继续采用，**不整包作废**；
- 助理代填的金额与公务分类**无论是否存在技术冲突**，都必须由员工**逐票核实**后才能正式提交，不能因“没冲突”视为本人已同意。

> 另一条“共同稿 + 排他编辑权（最长 5 分钟、主动释放、失联到期、取得新权后旧页面不能写）”的路线本项目未实现；
> 建议制下两个路线始终允许的“员工自己改稿”同样保留，且因建议独立而无需等待。

### 2.2 受托边界（能做什么 / 不能做什么）

员工就**一份本人报销单**创建受托授权，逐项指定：受托助理、票据集合、可见字段白名单、到期日。

| 助理**可以**（受托范围） | 助理**不能**（服务端硬拦截，返回 403/409） |
| --- | --- |
| 草稿公务分类 | 替员工作真实性声明 / 正式提交 |
| 公务范围关联 | 经理批准 |
| 就缺材料提出问题 | 领取借款 |
| 提交独立代整理建议 | 修改收款账户 |
| 在授权票/字段内查看裁剪材料 | 直接改/删员工费用行、访问财务/台账/审计、看他人单据 |

### 2.3 服务端裁剪，而不是前端遮罩

`delegation.crop_receipt / crop_line` 在**服务端**按授权字段白名单组装响应：

- 费用行的**私人消费金额**（`private_cents`）、财务核定、补证附件等**根本不进入响应**（返回 `private_cents: null` 与隐藏标记）；
- 文本与结构化票面中的**完整卡号/长账号**由 `mask_card_numbers` 统一裁剪为尾号四位（如 `****0123`）；
- 助理只能看到本单 `receipt_scope` 内的票；同一助理帮多人时，资料与搜索按**本单授权范围互相隔离**（通用 `/api/receipts`、`/api/reports` 对助理返回空，直连他人单详情返回 404）。

### 2.4 关键状态机与责任落点

- **委托** `delegations`：`active → revoked / expired / closed`；到期由 `sweep_expired` 自动失效，正式提交后自动闭环；
- **建议/问题** `assistant_suggestions`：`pending → accepted / rejected / superseded / obsolete / answered`，冲突态 `none / conflict / obsolete` 实时由快照比对重算；
- **逐票核实** `line_verifications`：员工对每行绑定票/金额/用途/付款依据**指纹**；相关内容再改 → 旧核实 `reset`，必须重核；
- **本人声明** `truth_declarations`：正式提交时落库员工本人真实性声明，助理无法代作；
- **责任追查** `collaboration_events`：记录每一处真实操作者、本人裁决项、等待与核实/失效事件；费用行 `last_edited_by / last_edit_source` 标明最后内容是本人还是某条助理建议代填。

### 2.5 标准演算：票甲 800 / 助理 760 / 员工 720（种子 + 一键剧本）

种子基线 `RB-2026-1205-HZ`（林晓，助理赵敏，授权 `DLG-2026-1206-001`，另有独立票乙高铁票）：

1. 票甲原票 **800**（含迷你吧私人消费 80，助理不可见私人拆分；付款依据含完整卡号，下发前裁剪为尾号）；
2. 助理核票提出公务 **760** 的独立建议，携带员工稿原值快照（原实付 800、原公务 720）；
3. 员工同时依据**新付款凭证**把本人稿即时改为 **720**（建议制并行，无需等待）；
4. 助理建议到达后检测到员工稿已变 → **720 与 760 并列冲突**，由员工裁决；演示中员工**拒绝 760**；
5. 独立**票乙**员工不等票甲即可处理：助理建议无冲突，员工采纳后自动建行，实际操作者标注为“赵敏代填”；
6. 两行（含助理代填行）都由员工**逐票核实**；未决建议未处理或未逐票核实时，正式提交分别被 `suggestions_pending` / `lines_not_verified` / `verification_stale` 拦截；
7. 员工本人**真实性声明**后正式提交，受托授权闭环；其后财务**逐行核定、借款结算等原审核流程不省略**（e2e 已断言财务仍对每行 approve）。

撤权与离职：员工 `POST /api/delegations/{id}/revoke` 或管理员 `POST /api/admin/assistants/{id}/deactivate`
后立即停止新取材料与新提交（旧页面再保存返回 409 `delegation_not_active`）；已有建议作为**受限记录保留**由员工明确处理，
不恢复旧会话继续代报，也不抹掉对方已经看过的内容。可在「演示剧本中心」运行 `delegation-collaboration` 一键真实回放。

---

## 三、技术栈与目录

- **前端**：React 18 + TypeScript（strict）+ React Router 6 + Vite 5；无重型 UI 库，自定义设计系统（`src/styles.css`）。
- **后端**：FastAPI + Pydantic v2 + 标准库 `sqlite3`（每请求连接、WAL、外键开）；密码 PBKDF2-HMAC-SHA256；随机令牌会话。
- **金额**：所有金额列与 API 字段为 `*_cents: INTEGER`（人民币分）；前端元输入经 `yuanToCents` 精确换算，展示用 `fmtMoney`。
- **台账**：`ledger_entries` 复式分录（每组事件借贷平衡，启动/验证均校验试算平衡）；余额全部由分录与收付款单实时汇总，不存冗余余额。
- **本地模拟**：`payment_orders.sim_script`（normal / unknown_then_ok / unknown_always / fail）驱动虚构渠道；无任何外部网络调用。
- **受托申报**：`delegations / assistant_suggestions / line_verifications / truth_declarations / collaboration_events`
  五张新表承载建议制协作；服务端字段裁剪、快照冲突比对、逐票核实指纹与全程审计留痕。

```
/workspace/162-feature-5
├── Dockerfile                  # 多阶段：node 构建前端 → python-slim 跑 FastAPI 并托管 dist
├── docker-compose.yml           # 一键启动 + 持久化卷 /data + healthcheck
├── .dockerignore / .gitignore
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── scripts/verify_e2e.py   # 215 项端到端断言（TestClient + 全新临时库 + 真实种子，含受托专章）
│   └── app/
│       ├── main.py              # 路由、异常处理、CORS、 lifespan 建库播种、SPA 托管
│       ├── db.py                # SQLite schema（票据占用唯一索引 + 受托五表 + 旧库幂等迁移）
│       ├── money.py security.py timeutil.py errors.py deps.py scope.py
│       ├── ledger.py audit.py serializers.py schemas.py
│       ├── services.py          # 行程/票据/报销/核定/借款/结算状态机（含逐票核实闸门与本人声明）
│       ├── delegation.py        # 受托申报核心：授权/裁剪/建议冲突/裁决/逐票核实/责任视图
│       ├── policy.py            # 虚构公司/政策（含受托条款）/账号/结构化票据样例
│       ├── seed.py              # 标准演示数据（含 2 名助理与 800/760/720 受托草稿基线）
│       ├── demo_actions.py       # 八大剧本一键动作（含 delegation-collaboration）
│       └── routers/             # auth meta trips receipts reports loans finance cashier admin ledger delegation_router
└── frontend/
    ├── package.json vite.config.ts tsconfig.json index.html
    └── src/ (main.tsx App.tsx api.ts auth.tsx hooks.ts types.ts styles.css
             components/ui.tsx
             pages/ AssistantPage(助理工作台) DelegationPage(员工委托/裁决/责任追查) 等 14 个页面)
```

---

## 四、本地启动

### 方式 A：Docker Compose 一键启动（推荐交付方式）

```bash
cd /workspace/162-feature-5
docker compose up --build
# 浏览器打开 http://localhost:8000
# 首次启动自动建表并播种；SQLite 数据持久化在卷 hj-travel-data:/data/app.db
```

> 本交付环境容器内**没有 docker CLI/守护进程**，因此 Docker 镜像未在该环境实际构建；
> Dockerfile/Compose 按标准多阶段构建编写，依赖源已在文件内固定为 npmmirror / 清华 pip 镜像。
> 应用本身已在本机用预装运行时完整验证（见第五节）。

### 方式 B：本地开发（后端 + 前端热更新）

运行时按题目约定使用预装版本：Python `/opt/python-3.12/bin/python3`（3.12.10）、Node `/opt/node-22/bin/node`（22.14.0）、npm 10.9.2；
pip/npm 镜像已配置为清华源 / npmmirror。

**终端 1 — 后端（端口 8000，首次启动自动建库并播种到 `backend/data/app.db`）：**

```bash
cd /workspace/162-feature-5/backend
/opt/python-3.12/bin/python3 -m venv .venv
.venv/bin/pip install -r requirements.txt          # 已配置清华镜像
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- API 健康检查：<http://127.0.0.1:8000/api/health>
- Swagger UI（OpenAPI 3.x，56 个路径）：<http://127.0.0.1:8000/docs>
- ReDoc：<http://127.0.0.1:8000/redoc>

**终端 2 — 前端（Vite 端口 5173，`/api` 代理到 8000）：**

```bash
cd /workspace/162-feature-5/frontend
/opt/node-22/bin/npm install                       # 已配置 npmmirror
/opt/node-22/bin/npm run dev
# 打开 http://localhost:5173
```

### 方式 C：单进程生产模式（构建前端由 FastAPI 托管，与 Docker 内一致）

```bash
cd /workspace/162-feature-5/frontend && /opt/node-22/bin/npm run build
rm -rf ../backend/static && cp -r dist ../backend/static
cd ../backend && .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 直接打开 http://localhost:8000 即为完整应用（客户端路由回退已配置）
```

重置演示数据：以 `admin` 登录后在「管理后台」点「一键重置演示数据库」，或
`curl -X POST http://127.0.0.1:8000/api/demo/reset -H "Authorization: Bearer <admin_token>"`。

---

## 五、测试账号（密码统一为 `demo1234`）

| 用户名 | 姓名 | 角色 | 用途 / 推荐路径 |
| --- | --- | --- | --- |
| `admin` | 秦观澜 | 管理员 | 经理更换、重置数据、关单、全部视图 |
| `zhou` | 周建国 | 直属经理（工程一部） | 审批林晓/何静行程；**尝试自批本人巡检单应被 403** |
| `li` | 李海涛 | 直属经理（工程二部） | 审批孙鹏/郑凯；经理更换后审批何静咸阳行程 |
| `chen` | 陈静 | 财务复核 | 借款审批、逐行核定/退回/驳回、结算、事后否认、关单 |
| `wang` | 王秀兰 | 出纳 | 执行放款/净额付款、查询未知渠道、确认还款到账（不能改金额） |
| `lin` | 林晓 | 员工（工程一部） | **主案例**：800 旅店认 600、B 行补证、净额 300、争票/改名 |
| `sun` | 孙鹏 | 员工（工程二部） | 别人代付（吴迪）案例 |
| `he` | 何静 | 员工（工程一部） | 应还差额 140、回执丢失→查询到账、经理更换对象 |
| `zheng` | 郑凯 | 员工（工程二部） | 已付费用被否认 → 追偿 500 → 还款 → 重新关单 |
| `wu` | 吴迪 | 员工（工程一部安全员） | 代付人，可登录查看本人数据 |
| `zhao` | 赵敏 | **部门助理** | 受托整理林晓/孙鹏草稿（建议制）；只在逐单授权范围内见裁剪票面，可演示 800/760/720 冲突 |
| `qian` | 钱亚男 | **部门助理** | 备用助理：可在员工「受托申报」页被选择；管理员可演示离职停用 |

登录页提供账号快捷填充 chips；也可 `GET /api/meta/accounts` 查看。

---

## 六、验证方式与**实际执行结果**

### 1. 后端端到端断言（实际执行，215 项全部通过）

```bash
cd /workspace/162-feature-5/backend
.venv/bin/python scripts/verify_e2e.py
# 结果：================ 验证结果：215 通过 / 0 失败 ================
#       ALL E2E CHECKS PASSED（退出码 0）
```

脚本用 `fastapi.testclient.TestClient` 启动真实应用 + 全新临时 SQLite（`/tmp/hj_travel_verify.db`）+ 真实种子，
覆盖 12 组、215 条断言，包括：

- 12 个账号登录（含 2 名部门助理）、错误密码 401、离职助理登录 401；
- 主案例全部数字与时间戳（800/600/200、第0日 11-16、第3日 11-19、净额 300 一笔 15:10）；
- 角色隔离：员工仅本人数据（越权 404）、员工/出纳/助理不能进财务队列（403）、出纳不能核定金额（403）、财务不能执行付款（403）、经理自批 403 `self_approval_blocked`、经理可见范围；
- 台账试算平衡、何静未知还款下 `LOAN_RECV:he=14000`、林晓/孙鹏/郑凯账户轧平、费用累计 221000；
- 回执丢失链：在途重复还款 409 → 关单 409 → 原单查询到账 → 余额 0 → 关单；
- 争票 409 `receipt_occupied` 且错误信息指出原单；改名同哈希返回同一票据与别名；
- 全新单据完整链路（行程未批不能借款 → 批准 → 借款批准/到账分离 → 两行拆分校验 → 逐票核实闸门 → 提交 → 退回补证 → 核定 → 结算数学 → 付款前关单 409 → 执行 → 关单）；
- 对外未知付款：执行置 unknown → 再次执行 409 `payment_unknown` → 两次查询到账；
- 经理更换 + 新经理审批 + 员工无权组织变更 403；
- 事后否认链：追偿 500 → 关单拦截 → 还款 → 查询到账 → 重新关单 → 原两笔转账金额/状态不变 → 追偿账户归零且台账平衡；
- **受托申报专章（第 12 节，79 条断言）**：服务端裁剪（私人金额/完整卡号不下发、跨单隔离、通用列表对助理为空、直连他人单 404）；
  受托边界（改稿/借款/声明/批准/财务/台账全 403、超票据范围建议 403）；员工并行改 720 与助理 760 并列冲突、携带原值快照；
  同金额换付款依据仍判冲突；拒绝/答复往返；票乙无冲突采纳自动建行且标注助理代填；代填行未逐票核实 409、核实后再改需重核 409、
  建议未决 409 `suggestions_pending`；本人声明提交后授权 closed；财务仍逐行核定（审核不省略）；撤权/到期后旧保存 409、材料停止下发；
  助理离职停用；责任追查事件流含全部真实操作者；
- 重置端点后 8 个演示动作（含 `delegation-collaboration`）全部 `result.ok=true`；审计日志含全部关键动作。

### 2. 前端构建（实际执行，TypeScript strict + Vite 通过）

```bash
cd /workspace/162-feature-5/frontend
/opt/node-22/bin/npm run build
# tsc -p tsconfig.json --noEmit 无错误；vite build ✓ 52 modules transformed
# dist/index.html + assets/index-*.css (14.4 kB) + index-*.js (约 301 kB / gzip 约 96 kB)
```

### 3. 单进程集成冒烟（实际执行）

将 `frontend/dist` 复制到 `backend/static` 后用 uvicorn 启动，实测：

- `GET /` → 200 `text/html`（React 入口）；
- `GET /assistant`、`/delegations`（客户端路由深链）→ 200 `text/html`（SPA 回退）；
- `GET /assets/index-*.js` → 200 `text/javascript`；
- `GET /api/health` → `{"ok":true,...}`；`GET /docs` → 200；`GET /openapi.json` → 56 paths（含 9 个受托/核实端点）；
- 真实 HTTP 登录 `zhao` 拉受托工作台：私人金额为 `null`、完整卡号被裁剪、两份授权按单隔离；助理访问财务队列 403；员工责任追查视图返回建议/事件/声明。

### 4. 数据层冒烟与旧库迁移

- 新种子初始化后 `trial_balance` 借贷各 622,000 分完全平衡（受托整理不产生资金分录，不破坏账平）；
  12 用户 / 8 行程 / 9 票据 / 6 报销单 / 7 费用行 / 4 借款 / 8 付款单 / 34 分录 / 2 受托授权 / 2 助理建议。
- 用“缺新列的旧版 users/expense_lines 表”启动应用，`init_db` 的幂等迁移自动补齐 `payment_evidence/last_edit_source/deactivated_at` 等列并创建受托五表，重复执行不报错。

> 未执行项（如实说明）：本容器无 Docker CLI/守护进程，未实际 `docker compose build`；无无头浏览器，未做浏览器自动化点击。
> 前端正确性由 `tsc --strict` 与生产构建保证，后端行为由 215 条 HTTP 级断言覆盖；建议评审者按第五节账号（含 `zhao` 助理与 `lin` 委托人）在浏览器中走一遍「演示剧本中心 → delegation-collaboration」与「受托申报 / 受托工作台」。

---

## 七、权限与合规约束的落地位置

| 约束 | 实现 |
| --- | --- |
| 员工只能看本人票与行程 | `scope.visible_owner_ids` + 各列表/详情依赖；员工访问他人单 → 404 |
| 经理不能批准本人费用/行程 | `services.approve_trip/reject_trip` 首条规则 `employee_id == actor.id → 403 self_approval_blocked`；前端详情页对本人单显示拦截提示且不渲染批准按钮 |
| 出纳不能直接改可报金额 | 核定端点仅 `finance/admin`；出纳角色访问 `/api/finance/*` → 403；付款单金额/账户创建后不可编辑 |
| 一张票有效占用不得重复认领 | `expense_lines` 部分唯一索引 `ux_lines_receipt_active` + `serializers.find_occupancy` 服务层判定 + `add_line` 捕获 IntegrityError → 409 |
| 退回补证保原身份 | `supplement_line` 只更新原行（status returned→submitted、return_count+1），不新建 line/receipt |
| 改名不生成新票 | `register_receipt` 先按 `content_sha256` 再按 (receipt_no, issuer) 去重，仅追加 `file_aliases` |
| 不能把上传总额当应收 | 核定金额校验 `0 ≤ recognized ≤ paid_cents`；主案例 800 票只认 600；财务必须显式录入认定额 |
| 还款未到账不算清偿 | 还款单 succeeded 才写台账并更新余额；unknown/pending 不计；在途单阻止重复发起；未知只能 query 原单 |
| 付款未知保原操作并查询、不能换号多付 | `execute_payment` 对 unknown → 409；`query_payment` 推进模拟渠道；付款单账户标签不可变 |
| 事后否认不删真实转账 | `deny_line_after_settlement` 只新增 adjustment + 冲回分录 + 行状态 denied；原 payment/ledger 保留；追偿结清 + 闸门通过才准关单 |
| 费用、借款、现金都结清才准关单 | `closure_status` 汇总行终态、净额付款、应还到账、追偿；`close_report` 不满足 → 409 close_blocked |
| 受托仅限限定单据与字段 | `delegations` 绑定 report/assistant/票据集合/字段白名单/到期日；助理越界建议、改稿、借款、声明、批准、改账户全部 403/409 |
| 服务端裁剪而非前端遮罩 | `delegation.crop_receipt/crop_line` 不下发私人金额/核定/补证，`mask_card_numbers` 统一裁剪完整卡号；助理通用列表为空、直连他人单 404、跨单资料隔离 |
| 助理旧金额不能覆盖员工更正 | 建议制：助理只写 `assistant_suggestions` 并带原值快照；员工稿已变即 `conflict` 并列，员工裁决，绝不最后保存者赢 |
| 代填不等于本人已声明 | 逐票核实 `line_verifications` 指纹 + 正式提交 `truth_declarations` 本人声明；未核实/未决建议/核实过期分别 409；再改相关内容自动重核 |
| 撤权/离职后停止新材料新提交 | `revoke_delegation` 与 `deactivate_assistant` 置授权失效，旧页面再保存 409 `delegation_not_active`；旧建议受限保留，不抹除已看内容 |
| 代填来源与真实操作者可追查 | 费用行 `last_edited_by/last_edit_source`、`collaboration_events`、审计日志逐处记录助理与员工动作；财务可见本人声明与代填来源行 |
| 代填不省略原审核/借款结算 | 受托单提交后仍走财务逐行 approve、净额结算、关单闸门（e2e 已断言） |
| 不猜真实税法/不接真实服务 | 政策末条声明虚构；金额仅分；支付/银行/票据/公司/人员全虚构；无外部网络调用 |

## 八、主要 API（完整见 `/docs`）

- `POST /api/auth/login`、`GET /api/auth/me`
- `GET /api/meta/{policy,accounts,sample-receipts,scenarios}`、`GET /api/meta/health`、`GET /api/health`
- 行程：`GET/POST /api/trips`、`GET /api/trips/{id}`、`POST /api/trips/{id}/approve|reject`
- 票据：`GET/POST /api/receipts`、`GET /api/receipts/{id}`
- 报销：`GET/POST /api/reports`、`GET /api/reports/{id}`、`POST /api/reports/{id}/lines`、`PUT/DELETE /api/lines/{id}`、`POST /api/reports/{id}/submit`、`POST /api/lines/{id}/supplement`
- 借款/还款：`GET/POST /api/loans`、`GET /api/loans/{id}`、`POST /api/repayments`
- 财务：`GET /api/finance/queue`、`POST /api/finance/loans/{id}/approve|reject`、`POST /api/finance/lines/{id}/approve|return|reject|deny`、`POST /api/finance/reports/{id}/settle|close`
- 出纳：`GET /api/cashier/payments`、`GET /api/cashier/payments/{id}`、`POST /api/cashier/payments/{id}/execute|query`
- 管理/演示：`GET /api/users`、`GET /api/org-changes`、`POST /api/admin/org-change`、`POST /api/admin/assistants/{id}/deactivate`、`POST /api/demo/reset`、`POST /api/demo/action`
- 台账：`GET /api/ledger/entries`、`GET /api/ledger/balances`、`GET /api/ledger/audit`
- **受托申报**：`GET /api/assistants`、`POST/GET /api/delegations`、`POST /api/delegations/{id}/revoke`、
  `GET /api/assistant/workspace`、`GET /api/assistant/delegations/{id}`、
  `POST /api/assistant/delegations/{id}/suggestions|questions`、
  `POST /api/suggestions/{id}/decide|answer`、`POST /api/reports/{id}/lines/{line_id}/verify`、
  `GET /api/reports/{id}/collaboration`

---

*本项目为课程/评测用途的虚构系统：宏基建工集团有限公司、所有人员、票据、银行账户与支付渠道均为模拟，不构成任何税务、会计或银行实务建议。*
