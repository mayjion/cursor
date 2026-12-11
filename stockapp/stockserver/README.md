# stockserver — 投资观察后台（Phase C+ 择时）

常驻 Web 服务：公开行情 + 评分灯色 + 赛道轮动 + 预警。  
**零付费数据源**（东方财富 A 股/ETF + 东财美股公开日K 代理）。

## A形态月线监控（只做 A 股）

独立服务，不改原来的 ETF 仪表盘。按月扫描「MACD 金叉 + DIF≤0 + 36 个月分位≤20%」，跟踪补仓、止损和到期，并推到手机。不下单。

Mac、Linux 都用同一个脚本：

```bash
cd stockserver
chmod +x scripts/run_apattern.sh scripts/run_apattern.command scripts/install_apattern_service.sh
./scripts/run_apattern.sh
```

浏览器打开 http://127.0.0.1:8790/ （只监听本机）。Mac 也可以在访达里双击 `scripts/run_apattern.command`。

开机自启：`./scripts/install_apattern_service.sh`（Linux 是 systemd 用户服务，macOS 是 launchd）。

第一次要先把月线拉下来，否则没有信号。全市场大约五千只，可能要一小时，中断后重跑会接着下：

```bash
./scripts/run_apattern.sh backfill
./scripts/run_apattern.sh scan
./scripts/run_apattern.sh status
```

只试几只：`./scripts/run_apattern.sh backfill --codes 600436,000001`

推送到手机（都是免费额度，配一个就能用）：

1. 复制 `.env.apattern.example` 为 `.env.apattern`
2. QQ 邮箱最省事：填授权码和收件人，手机装 QQ 邮箱。或填 PushPlus / Server酱 token 推到微信，也可以企业微信、钉钉、ntfy
3. `./scripts/run_apattern.sh notify-test`，手机收到「A形态·推送测试」即通

录入已经买下的半仓：`./scripts/run_apattern.sh open --code 600436 --date 2026-11-03 --price 48.5`  
确认补仓或卖出也可以在网页上填实际成交价。

口径按《A形态监控服务需求文档》：月线 MACD 用 `adjust=False` 且 `min_periods` 等于周期；分位是入场价相对前 36 根月收盘；补仓线 0.925P，止损线 0.9625P×0.85；到期月只平仓。未走完的月份只做观察预估，不当正式信号。主行情源是 baostock，连不上就改用东财公开接口（akshare 用的也是这一路，这里直接请求，避免装那个很重的包）。

## 快速启动（Linux / macOS）

```bash
cd stockserver
chmod +x scripts/run.sh scripts/collect_once.sh
./scripts/run.sh
```

浏览器打开：

- 本机：http://127.0.0.1:8787
- 局域网：http://\<本机IP\>:8787
- 预警页：http://127.0.0.1:8787/alerts
- App 发现：UDP `48787` 广播 + `/api/health`（手机「搜索局域网」）
- App 连接密码：默认 `sprite123`（`config/settings.yaml` 的 `app_password`，或环境变量 `APP_PASSWORD`）；除 `/api/health`、`/api/auth` 外需请求头 `X-App-Password`

## Docker

```bash
docker compose up -d --build
```

## 主要接口

| 路径 | 说明 |
|---|---|
| `GET /` | 网页仪表盘（温度/轮动/预警摘要） |
| `GET /alerts` | 预警中心 |
| `GET /etf/{code}` | ETF 详情（因子 + 仓位建议） |
| `GET /api/health` | 健康检查 |
| `GET /api/universe` | 10+3 池配置 |
| `GET /api/dashboard?refresh=1` | JSON 仪表盘 |
| `GET /api/allocation` | 赛道轮动权重 |
| `GET /api/timing` | 今日择时行动（受回测门控） |
| `GET /api/timing/backtest?window=252` | 半年/一年加→减交易与指标 |
| `POST /api/admin/collect` | 全量采集评分 |
| `GET /api/stocks/pool` | A 股初选推荐池 |
| `GET /api/watchlist` | 自选列表 + 加入后收益率统计 |
| `POST /api/watchlist` | 加入自选（记录加入价） |
| `DELETE /api/watchlist/{code}` | 移除自选 |
| `POST /api/admin/stock-screen` | 强制重跑初选（需 admin token） |

## 配置

- `config/etf_universe.yaml` — ETF 池与因子（`public` / `proxy` / `stub`）
- `config/settings.yaml` — 端口、限频、缓存 TTL
- `config/events.yaml` — 手工事件（并入预警）
- `选股方案_V1.0.md` — 现行选股定义。价值股 `VALUE-SCREEN-1.6`：每天 0 点起筛全部 A 股。多年窗口用年报；最新一季或半年报用来挡住年报之后已经变坏的盈利。缺数且现有数据否决不了的进待观察。每日推送最多 20 只。涨停推送 `LIMITUP-PUSH-1.0`：只推近 5 年分位 ≤ 20%。线上代码在按该文档改完之前，仍跑下面两份旧配置。
- `config/stock_screen.yaml` — 旧初选：所有权信号 ∩ 研报上行 ∩ 综合估值分。不再加门槛。
- `config/limitup_board.yaml` — 旧涨停榜：市值、主力、放量、观察池/重点池。不再加门槛。

## 数据策略

- 禁止 Wind / iFinD / 付费 Tushare 等
- **Phase A**：实时行情快照
- **Phase B**：日 K + ETF 份额/净申购 + 通用因子加权评分
- **Phase C**：东财美股外盘代理因子、赛道轮动参考、规则预警 + events.yaml
- **Phase C+**：点位择时（无未来函数回测）；未达门控不推加仓；满仓权重降为折叠参考

## 手动全量采集并评分

```bash
./scripts/collect_once.sh
# 或
curl -X POST http://127.0.0.1:8787/api/admin/collect
```

定时任务：每个交易日 11:35 / 16:10（Asia/Shanghai）自动全量采集评分。

## 免责声明

仅供个人研究学习，不构成投资建议。
