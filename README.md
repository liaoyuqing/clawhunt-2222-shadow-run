# clawhunt-2222-shadow-run

会员空间平台「评分权重影子运行」（S6-CAL-017）的后端参考实现：在生产每日任务照常重算健康分与匹配的同时，用 **候选权重** 在同一批基础因子上并行重算一份影子结果，只写 `calib.*` 影子表，不触发生命周期动作、待办、通知与复核队列；按天沉淀差异指标，窗口到期自动停止并把摘要写回校准运行记录。

- 语言/运行时：Python 3.11+
- 框架：FastAPI + SQLAlchemy 2.x + Alembic
- 数据库：**PostgreSQL 16**（唯一支持的库；生产用 `calib` schema，测试与多 schema 部署由 `schema_translate_map` 把 `calib.*` 映射到独立 schema）
- 连接串只从环境变量 `DATABASE_URL` 读取，缺失或非 `postgresql` 驱动直接启动失败，没有 SQLite 回退
- 外部依赖：无第三方 SaaS，无出网调用；密钥只从环境变量读取

## 依赖

```
fastapi==0.115.6
uvicorn[standard]==0.32.1
SQLAlchemy==2.0.36
alembic==1.14.0
psycopg[binary]==3.2.3
pydantic==2.10.3
pytest==8.4.2
httpx==0.28.1
```

## 安装

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows: .venv\\Scripts\\pip install -r requirements.txt
```

## 迁移

```bash
export DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<db>"   # 只从环境变量注入
alembic upgrade head                                                            # 对真库执行
```

迁移 `0001_calib_shadow` 在目标库创建 `calib` schema 与 6 张表：`scoring_version`、`calibration_run`、`shadow_health_score`、`shadow_match_result`、`shadow_daily_diff`、`shadow_job`（均带唯一约束与索引，见 `alembic/versions/0001_calib_shadow_run.py`）。schema 名可用 `CALIB_SCHEMA=demo` 覆盖，多租户部署时每个租户一个 schema。

实测输出见 `docs/checks/alembic-upgrade.log`，版本行见 `docs/checks/pg-version.log`，DDL 与索引见 `docs/checks/pg-schema.sql`。

## 运行

生产每日任务（健康分重算 + 当天需求卡 Top10 匹配 + 内联调度影子作业）：

```bash
export DATABASE_URL="postgresql+psycopg://..."
python -m app.jobs.production_daily_job --date 2026-01-05
```

影子作业独立消费（与生产解耦，可单独部署、单独超时）：

```bash
python -m app.jobs.shadow_worker --date 2026-01-05     # 入队 + 消费一轮
python -m app.jobs.shadow_worker --loop --poll 300     # 常驻轮询
```

切换调度方式：`SHADOW_DISPATCH=inline`（在生产事务提交后内联执行，失败仅记录不影响生产）或 `queue`（只入队，由 worker 消费）。内部触发接口：

```
GET  /healthz
POST /internal/shadow/run      Header: X-Internal-Token: $INTERNAL_API_TOKEN
```

关键环境变量（全部有默认值，密钥只从环境读取）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | 无（必填） | PostgreSQL 16 连接串，缺失即启动失败 |
| `DB_SCHEMA` | 空（用 `calib`） | 把 `calib.*` 与业务表落到指定 schema（测试/多租户隔离） |
| `SHADOW_RUN_DAYS` | 14 | 影子窗口天数 |
| `SHADOW_RUN_TIMEOUT_SECONDS` | 1800 | 单个影子作业超时（30 分钟） |
| `SHADOW_MATCH_TOP_N` | 10 | 匹配候选数 |
| `SHADOW_DISPATCH` | inline | inline / queue |
| `SHADOW_POLL_INTERVAL_SECONDS` | 300 | worker 轮询间隔 |
| `INTERNAL_API_TOKEN` | 空 | 未配置时内部接口返回 503 |

## 测试

测试跑在真 PostgreSQL 16 上，每个用例在测试库内建自己的独立 schema（`clawhunt2222_<label>_<随机>`），结束 `DROP SCHEMA ... CASCADE`，互不串数据、不残留。

```bash
export TEST_DATABASE_URL="postgresql+psycopg://<user>:<password>@<host>:5432/<db>"
python -m pytest -q
```

测试只需设置 `TEST_DATABASE_URL` 一个变量：`tests/conftest.py` 在导入任何应用模块之前把它桥接成 `DATABASE_URL`（应用配置只读后者），因此不会出现「只导出测试库变量却收集阶段报未设置 DATABASE_URL」。两个变量都设置时，测试用 `TEST_DATABASE_URL` 指向的库、应用自身仍读 `DATABASE_URL`；两个都不设置则收集阶段直接失败并提示导出 `DATABASE_URL`，不会静默改用 SQLite。

实测（PostgreSQL 16.16，Windows 本机，干净解包目录、只导出 `TEST_DATABASE_URL`）：`29 passed, 1 warning in 174.04s`，日志 `docs/checks/pytest-all.log`；分文件日志 `docs/checks/pytest-test_*.log`（ac1 1、ac2 2、ac3 3、api 3、config 9、diff_metrics 7、shadow_schema 4）。

测试全程只连本机 PostgreSQL，无外网、无第三方 SDK、无真实客户数据；用例跑完会把自己的 schema 全部 DROP，测试库不留残留（`docs/checks/ac-states.log` 末行 `schemas_dropped=N` 可核对）。

### 技术约定（PostgreSQL 16）

- 唯一后端是 PostgreSQL 16：`app/core/config.py` 只接受 `postgresql` 驱动的连接串，`sqlite`、`mysql`、空串一律在构造 `Settings` 或 `build_engine` 时就抛错，没有默认值、没有本地文件回落。
- 迁移用真库执行：`python -m alembic upgrade head`（日志 `docs/checks/alembic-upgrade.log`，含 downgrade→upgrade 往返），版本行与 `version()` 见 `docs/checks/pg-version.log`，`calib` 六表字段与索引见 `docs/checks/pg-schema.sql`。
- 测试库隔离：同一实例内一用例一 schema，`schema_translate_map={"calib": schema}` 把 `calib.*` 映射进该 schema，`search_path` 指向它，业务表同样落进去；连接串只从 `TEST_DATABASE_URL`/`DATABASE_URL` 读。

逐条复跑验收场景并输出固定字段（AC / 检查项 / 期望 / 实测 / 结论）：

```bash
python scripts/emit_evidence.py      # 输出见 docs/checks/ac-states.log
```

本地演示（虚构数据，落在演示 schema）：

```bash
export DATABASE_URL="postgresql+psycopg://..."
python scripts/seed_demo.py --schema demo --date 2026-01-05
DB_SCHEMA=demo python -m app.jobs.production_daily_job --date 2026-01-05 --no-shadow
DB_SCHEMA=demo python -m app.jobs.shadow_worker --date 2026-01-05
python scripts/demo_counts.py --schema demo
```

实测输出见 `docs/checks/cli-demo.log`。

## 目录结构

```
app/
  core/        Settings（环境变量）、Clock/FrozenClock
  db/          Base、引擎与会话、影子写入护栏 guard.py
  models/      crm / match / ops（生产侧）与 calib（影子侧）
  services/    health 打分、lifecycle 迁移、matching 排序、diff 指标、
               shadow_runner 影子执行、shadow_queue 队列/调度、production_daily 生产主流程
  api/         /healthz 与 /internal/shadow/run
  jobs/        production_daily_job、shadow_worker 两个 CLI
alembic/       0001_calib_shadow_run.py
scripts/       seed_demo、emit_evidence、demo_counts
tests/         factories/helpers（真 PG schema 夹具）+ AC1/AC2/AC3/指标/schema/API/配置约定七组测试
docs/checks/   实测日志（PG 版本、迁移升级、schema DDL、pytest、AC TSV、CLI 演示、环境与文件清单）
```

## 验收标准对照

| AC | 判据 | 测试入口 | 证据 |
| --- | --- | --- | --- |
| AC1 影子不改变生产 | 开启影子前后 14 天，`lifecycle_state`、待办、通知、动作、复核、匹配行与全文快照完全相等 | `tests/test_ac1_isolation.py` | `docs/checks/pytest-test_ac1_isolation.log`、`docs/checks/ac-states.log` 的 AC1 段（17 条） |
| AC2 到期自动停止 | 冻结时钟跑 16 天：前 14 天每日入队 2 个作业，第 15/16 天 0；两个运行记录 `stopped`/`duration_reached`/`days_completed=14`，摘要落入 `calibration_run.summary` | `tests/test_ac2_expiry.py` | `docs/checks/pytest-test_ac2_expiry.log`、`ac-states.log` AC2 段 |
| AC3 失败不影响生产 | 注入影子异常/0 秒超时/调度层崩溃，生产企业数、匹配行、快照仍与对照组一致；作业记 `failed`，运行记录 `shadow_error`/`shadow_timeout` | `tests/test_ac3_failure.py` | `docs/checks/pytest-test_ac3_failure.log`、`ac-states.log` AC3 段 |
| 技术约定 PostgreSQL 16 | 连接串只认 postgresql 驱动、缺失即启动失败；真库执行 `alembic upgrade head`；测试连接真库并通过 | `tests/test_config.py` + `alembic/versions/0001_calib_shadow_run.py` | `docs/checks/pg-version.log`、`docs/checks/alembic-upgrade.log`、`docs/checks/pg-schema.sql`、`docs/checks/pytest-test_config.log` |

## 指标口径

- 健康分差异：`delta = 影子分 - 生产分`；`MAD` 为绝对差均值；`P50/P90/max` 为绝对差的分位数（线性插值）。
- 状态改变：影子 `lifecycle_state` 与生产不同即计入，按方向（升级 `up` / 降级 `down`）分组，比例分母为当日参与重算的企业数。
- 匹配差异：仅统计当日新发布需求卡；`overlap_ratio = |生产 TopN ∩ 影子 TopN| / min(两侧数量)`；`Kendall tau` 用共同企业实体的名次向量计算 tau-a（样本 < 2 记 `null`）；`top1_changed_ratio` 为 Top-1 企业变化的需求卡占比。
- 每日差异落 `calib.shadow_daily_diff`（健康分与匹配各一行/日），窗口结束汇总（均值、总计）写 `calib.calibration_run.summary`。

## 与相邻工单的 mock 对接点

本仓库自带生产侧最小实现（Company 因子、DemandCard、MatchResult、生命周期动作/待办/通知/复核），便于独立运行；接入真实系统时按下表替换，影子侧不需要改动：

| 依赖 | 本仓库 mock | 对接方式 |
| --- | --- | --- |
| S2-CRM 企业因子与健康分 | `app/models/crm.py`、`app/services/health.py` | 由 S2-CRM 提供 `activity/engagement/commercial/renewal` 四因子与生命周期阈值；本仓库只读因子，影子分一律用候选权重重算，不回写企业档案 |
| S2-CRM 生命周期动作/待办/通知/复核 | `app/services/lifecycle.py`、`app/models/ops.py` | 生产侧调用真实服务；影子侧不导入该模块（护栏亦禁止写这些表） |
| S3-MATCH 需求卡与匹配 | `app/models/match.py`、`app/services/matching.py` | 生产侧写 `match_result`；影子侧读当日新卡 + 生产 TopN 做对比，只写 `calib.shadow_match_result` |
| 调度平台 | `app/jobs/*` CLI、`/internal/shadow/run` | 由调度平台按日调用 CLI 或用内部 token 触发；`SHADOW_DISPATCH=queue` 时生产与影子可分开部署 |

## 已知限制

- 只做影子重算与差异统计，不自动采纳候选权重；是否晋级由人工依据差异报告决定。
- 「当日新增需求卡」以 `demand_card.published_on` 等于运行日为准；历史卡不回溯补算（避免与已归档匹配结果冲突）。
- 只支持 PostgreSQL 16：不提供 SQLite/MySQL 分支，也不做跨库方言兜底；`alembic upgrade head --offline` 生成的离线 SQL 只用于比对本仓库 DDL，实际执行以真库升级为准。
- 队列消费为单 worker 轮询模型，多实例并发时依赖 `shadow_job` 的唯一约束与状态机防重；未实现优先级队列。
- 差异指标为平台内统计口径，不构成对业务效果的因果结论。

## 仓库信息

- 仓库地址：https://github.com/liaoyuqing/clawhunt-2222-shadow-run
- 默认分支：`main`
- 当前 HEAD 以仓库首页 `main` 分支最新提交为准（每次补充证据都会追加提交，不在文件内写死提交号以免自指）
- 可见性：public，未登录即可拉取；匿名整包下载 `https://codeload.github.com/liaoyuqing/clawhunt-2222-shadow-run/tar.gz/refs/heads/main` 返回 200，解包 67 个文件，抽查记录见 `docs/checks/repo-access.log`
- 分支内容与本 README 的测试证据一一对应：`docs/checks/pg-version.log`（PostgreSQL 16.16 版本行）、`docs/checks/alembic-upgrade.log`（真库迁移）、`docs/checks/pytest-all.log`（`29 passed, 1 warning in 174.04s`）
