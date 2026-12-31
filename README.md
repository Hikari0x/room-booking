# 校园教室/设备预约平台

师生在鸿蒙 App 上查空闲资源、选时段、提交申请；管理员线上审批；系统自动拦截冲突与违规预约。面向高校，亦适用于企业/实训室。

- 前端：鸿蒙 ArkTS + ArkUI（`harmony/`），Navigation 路由，V2 状态管理
- 后端：Python FastAPI + SQLite（`server-python/`），JWT 鉴权，PBKDF2 密码哈希

## 快速启动

```bash
cd server-python
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed --reset
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

也可直接 `python app/main.py` 启动（入口为 `app/main.py` 的 `__main__` 块，默认监听 `127.0.0.1:8000`）；IDE 中可直接运行 `Backend (app.main)` 配置。

Swagger：`http://localhost:8000/docs`。演示账号密码统一 `123456`（可用 `.env` 的 `ROOM_BOOKING_DEMO_PASSWORD` 覆盖）。

| 账号 | 角色 | 说明 |
|---|---|---|
| `root` | 超级管理员 | 全部资源审批、用户管理、统计看板 |
| `admin` | 管理员 | 负责资源的审批、委托、违规登记 |
| `liming` / `zhanghua` | 申请人 | 查资源、提交/候补预约、查看通知 |

鸿蒙端用 DevEco Studio 打开 `harmony/` 运行；真机调试或上线前改 `EnvConfig.ets` 的 `API_BASE_URL`。命令行编译：

```bash
cd harmony
DEVECO_SDK_HOME=/Applications/DevEco-Studio.app/Contents/sdk \
  /Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw \
  --mode module -p module=entry@default -p product=default assembleHap
```

## 功能

- **资源**：教室/实验室/会议室/设备，按类型、关键词、院系筛选；实时占用时段
- **预约**：窗口校验（≤8h、≥2h 提前量、≤14 天、开放时段、不跨天）；时段冲突自动拦截，可选申请候补，占用释放后按提交顺序 FIFO 自动转正
- **审批**：三级角色（申请人/管理员/超级管理员）；管理员仅能审批负责或被委托的资源；驳回需填原因；超时未审批自动取消
- **防违规**：违规累计达阈值自动限制预约（软黑名单）；单人活跃预约配额
- **通知**：审批结果、候补转正、超时取消生成站内信，支持未读计数与批量已读
- **管理**：用户增删改、审批委托、违规登记、周期预约模板
- **数据**：占用率看板、状态汇总、CSV 报表导出
- **工程**：幂等键（Idempotency-Key）防重复提交、OpenAPI 契约测试、CI 流水线

## 核心规则

1. **不重叠**：`[start, end)` 半开区间，与 `pending`/`approved` 均不可重叠，首尾相接允许；冲突检查在 SQLite `BEGIN IMMEDIATE` 写事务内完成，并发双写只成功一个。
2. **状态机**：`pending → approved/rejected/cancelled`，`approved → cancelled`，`waitlisted → pending/cancelled`；`rejected`/`cancelled` 为终态。非法流转返回 `INVALID_TRANSITION`。
3. **权限**：集中在 `domain.py` 的 policy 函数，接口层与 service 层共用；越权返回 `FORBIDDEN`。

## 架构与约束落点（反金字塔）

| 层级 | 落点 |
|---|---|
| L1 架构 | 表结构唯一真相源 `models.py`（metadata 建表，无手写 DDL）；授权集中 `domain.py`；写路径唯一入口 `service.py`；`BEGIN IMMEDIATE` 从结构上杜绝并发冲突 |
| L2 静态 | `ruff check`、`mypy --strict`、pytest（单元 + hypothesis 属性 + 并发 + 契约）、OpenAPI 自动生成 |
| L3 运行 | 真实 HTTP 全链路 `verify_live.py` + 并发双写测试 + 鸿蒙 HAP 编译产物 |
| L4 文档 | 仅本文件，写启动与规则；其余信息以代码/测试为准 |
| L5 抽检 | CI 跑 L2，人工抽检提交历史与 HAP 产物 |

## 验证记录（真实运行）

```bash
cd server-python && source .venv/bin/activate
ruff check app tests          # All checks passed!
mypy app                      # Success: no issues found in 9 source files
python -m pytest tests -q     # 46 passed（规则/API/并发/增强能力/生产配置/OpenAPI 契约）
python verify_live.py         # 真实 HTTP 全链路（需先启动服务；重复运行建议先 --reset 重建库）
```

真实 HTTP 链路（服务访问日志实测）：登录 → 建预约 201 → 冲突 409 → 越权 403 → 审批 200 → 重复审批 409 → 通知 → 取消 200 → 释放重建 201 → 候补 201 → 幂等重放 → 用户管理 → 委托 → 统计/CSV 全 200。

鸿蒙端：`hvigorw assembleHap` → `BUILD SUCCESSFUL`，产物 `entry/build/default/outputs/default/entry-default-unsigned.hap`。

## 目录结构

```
server-python/app/
  config.py          # 配置中心与生产模式强校验
  models.py          # 表结构/枚举/状态机唯一真相源（ORM + 约束 + 索引）
  schemas.py         # Pydantic 请求/响应契约
  domain.py          # 领域内核：结构化错误、纯规则、密码哈希、JWT 解码、授权策略
  database.py        # SQLite 引擎、BEGIN IMMEDIATE 事务、通用 CRUD 与通知/审计出口
  service.py         # 业务服务层：预约写路径、候补转正、统计报表、用户/委托/违规/模板
  main.py            # FastAPI 入口：鉴权依赖、幂等中间件、异常转换、27 条路由
  seed.py            # 演示数据初始化
server-python/tests/  # 规则/API/并发/增强能力/契约测试
harmony/entry/src/main/ets/
  model/ Types.ets / Session.ets / EnvConfig.ets
  service/ Api.ets / TimeUtil.ets
  pages/ 登录/资源/预约列表/详情/新建/审批/通知/看板
```

## 上线配置

**后端**（`cd server-python`）：

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

编辑 `.env`：填入生成的 `ROOM_BOOKING_JWT_SECRET`、真实前端域名 `ROOM_BOOKING_CORS_ORIGINS`、强口令 `ROOM_BOOKING_DEMO_PASSWORD`。开启 `ROOM_BOOKING_PRODUCTION=true` 后，上述任一仍为默认或占位值时服务会直接拒绝启动（含测试保障）。

首次部署初始化数据，之后勿重复执行 `--reset`；生产建议置于 Nginx/Caddy 反向代理后启用 HTTPS，由代理负责限流与 TLS：

```bash
python -m app.seed --reset
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

数据落在 `server-python/room_booking.db`，上线后需定期备份（WAL 模式下建议停服或用 SQLite `.backup`）。多实例部署须迁移至支持行级锁的关系库，并相应调整幂等与冲突事务语义。

**鸿蒙端**：

1. 改 `harmony/entry/src/main/ets/model/EnvConfig.ets` 的 `API_BASE_URL` 为 HTTPS 域名（真机调试填电脑局域网 IP），重新执行 `assembleHap`。
2. DevEco Studio → `File > Project Structure > Signing Configs`，填入自己的 `.p12` / `.cer` / `.p7b` 并配置签名，生成可安装 HAP（命令行产物为 unsigned，仅能用于验证编译）。
3. 后端 `CORS_ORIGINS` 须与前端实际访问域名一致。
