# 区域温湿度气压数据发布订阅与分析系统

物联网应用概论课程小型项目。使用 **Python 3.12 + uv + Streamlit + Mosquitto + SQLite** 完成“发布 → Broker → 独立订阅/接收 → 持久化 → 分析预测”的流程。默认可在单机 `localhost` 演示，也支持把 Broker 放在一台电脑、发布/订阅/分析端放在同一局域网的其他电脑。

> 默认本机开发模式仍在 `127.0.0.1:1883` 使用匿名访问，便于原有脚本和单元测试；项目已提供 **MQTTS + 账号密码 + ACL** 的安全模式（`8883`），答辩和跨设备演示建议使用安全模式，见 3.4 节。两种模式都不应直接暴露到公网。

## 1. 功能

- **发布端**（`apps/publisher.py`，http://localhost:8501 ）：读取原始文本、按日期和指标筛选、按原始观测时间顺序回放，支持连接、开始、暂停、继续、停止、进度和发送计数。
- **订阅端**（`apps/subscriber.py`，http://localhost:8502 ）：独立 MQTT 客户端。连接后默认不接收任何内容；可在“按指标和测点选择”中多选温度/湿度/气压，并可填站点、设备筛选，也可切换“自定义 MQTT 主题过滤器”。点击“应用订阅”才生效；改变选择会取消旧订阅并清空旧表，只接收新选择；支持“取消全部订阅”。实时表显示接收时间、主题、观测时间、读数、QoS 和格式校验结果。
- **分析端**（`apps/analysis.py`，http://localhost:8503 ）：自己订阅 `iot/+/+/+` 并写入本地 SQLite，提供：
  - 最新读数与三指标实时曲线；
  - 可选日期/指标的原始历史曲线、日均值和统计量；
  - Pearson/Spearman 相关系数矩阵及散点图；
  - 小时温度的直接多步岭回归预测、时间外回测和未来 24 小时预测导出；
  - 左侧“导入原始数据（离线全量）”可把 `data/raw` 三份文件幂等导入 SQLite，快速补齐预测所需历史，不替代正常 MQTT 演示。
- **Broker**：直接使用 Windows 已安装的 Mosquitto 服务，无需自己实现 MQTT 协议，也无需 Docker。

四个角色可以在同一台电脑上运行；跨设备时，Broker 所在电脑运行 Mosquitto，其余电脑只需要 Python 环境和浏览器。三个 Streamlit 始终是独立进程，订阅端和分析端之间没有数据转发依赖。

## 2. 环境准备

需要：

1. Windows 10/11，已安装 `uv`（本项目在 uv 0.10.4 上验证）；
2. Broker 电脑已安装 Eclipse Mosquitto 2.x，并已把 `C:\Program Files\mosquitto` 加入用户 `PATH`（仅影响命令行测试，Python 代码通过 TCP 连接 Broker）。只运行发布/订阅/分析的电脑不需要安装 Mosquitto；
3. 现代浏览器。

不需要单独安装 Python、Node.js、Docker、MySQL 或 Redis。`uv` 会根据 [.python-version](.python-version) 使用 Python 3.12，并创建仓库内的 `.venv`。

首次进入仓库执行：

```powershell
uv sync --locked
```

三份原始数据已复制到 `data/raw/`，是仓库文件；不要把原始数据的空字符串预填成 0。运行产生的 `data/iot_history.db` 被 `.gitignore` 忽略。

确认 Mosquitto 服务正在运行：

```powershell
Get-Service mosquitto | Format-Table Name, Status, StartType
```

Windows 安装版通常自动启动名为 `mosquitto` 的服务。**服务已运行时不要再用相同的 1883 端口手动启动一份。**仓库中的 [config/mosquitto.conf](config/mosquitto.conf) 仅是没有注册服务时的一种最小本地配置示例。

## 3. 运行完整流程

### 方式 A：Windows 一键脚本（推荐）

分别双击或在三个终端中运行：

1. `scripts\run_analysis.cmd` → 浏览器打开 http://localhost:8503 ，在左侧点击 **“启动采集并写入”**。
2. `scripts\run_subscriber.cmd` → 浏览器打开 http://localhost:8502 ，点击左侧 **“连接 Broker”**；随后在主区域“选择订阅内容”中勾选想看的指标（默认三项全选，可只保留一项），点击 **“应用订阅”**。此时只接收所选内容，等页面显示当前订阅后再进入下一步。
3. `scripts\run_publisher.cmd` → 浏览器打开 http://localhost:8501 ，点击左侧 **“连接 Broker”**，保留默认的全部日期、三个指标、间隔 `0.02` 秒，点击 **“开始回放”**。

脚本把服务绑定在 `127.0.0.1`。完整回放有 8,222 个时间戳（无任何读数的整行会跳过），预计约 3 分钟；可随时在分析端点击左侧“刷新数据与图表”查看已到达的部分数据。

回放完成后：

- 订阅端“累计接收 = 有效遥测 = 24,617”，格式异常为 0；
- 分析端数据库共有 24,617 条观测：温度 8,207、湿度 8,207、气压 8,203；
- 分析端刷新后，“实时监控 / 历史曲线 / 相关性 / 温度预测”四个标签均应有内容；
- 预测页给出未来 24 小时（从 `2014-06-09 00:00` 起）的预测。

演示顺序建议为 **Broker → 分析端启动采集 → 订阅端连接 → 发布端回放**。MQTT 的 QoS 1 不保证离线期间的消息被保留；若先发布后打开接收端，重新回放即可，分析端会按业务键幂等去重，不会重复入库。

### 方式 B：手动终端

在仓库根目录开三个 PowerShell 窗口，分别执行：

```powershell
uv run --locked streamlit run apps/analysis.py --server.address 127.0.0.1 --server.port 8503
uv run --locked streamlit run apps/subscriber.py --server.address 127.0.0.1 --server.port 8502
uv run --locked streamlit run apps/publisher.py --server.address 127.0.0.1 --server.port 8501
```

不传参数时使用本机 `127.0.0.1:1883`。跨设备运行见下面的“方式 C”。

停止采集后，SQLite 文件仍保留；重新打开分析页会立即看到历史数据。新页面的采集按钮再次启动接收线程，不需要重新导入。

### 方式 C：局域网多设备演示（含两人试跑）

两人试跑时可以让 **D 只做 Broker，另一名同学在自己的电脑上运行发布、订阅、分析三个进程**。这时 MQTT 的真实网络路径是：同学电脑上的三个客户端 → 局域网 → 你电脑上的 Mosquitto；三个 Python 角色仍相互独立。正式答辩若要求四个角色各占一台设备，也只需把后三个进程分别放到三台电脑上，使用同一个 Broker IP 即可。

#### 1. Broker 电脑：一次性开启局域网监听

在 Broker 电脑上右键 [scripts/setup_broker_lan.cmd](scripts/setup_broker_lan.cmd)，选择 **“以管理员身份运行”**。脚本会：

- 首次运行时把原 `C:\Program Files\mosquitto\mosquitto.conf` 备份为 `mosquitto.conf.iot-backup`；
- 在原配置末尾加入 `listener 1883 0.0.0.0`、`allow_anonymous true`、`persistence false` 的标记块；
- 新增一条临时 Windows 防火墙规则，仅允许 `mosquitto.exe` 从**本地子网**访问入站 TCP `1883`；
- 重启现有的 `mosquitto` Windows 服务并检查是否出现 `0.0.0.0:1883`；
- 打印本机各网卡的 IPv4 地址。请选择**与同学电脑处于同一网络**的那个 IP（同一 Wi-Fi、手机热点或双方已连接的 Radmin VPN）。

随后可双击 [scripts/show_broker_info.cmd](scripts/show_broker_info.cmd) 查看状态，正常应包含：

```text
Service: mosquitto / Running
Listening on TCP 1883: 0.0.0.0
LAN binding: OK (all IPv4 interfaces)
Windows Firewall rule: True / Allow
```

也可在普通 PowerShell 用 `Test-NetConnection <Broker的IP> -Port 1883` 检查 `TcpTestSucceeded : True`。脚本只应在一台 Broker 电脑上运行；其他设备不运行 Mosquitto。

> 当前开发机的 WLAN 和 Radmin VPN 都被 Windows 标为 Public。脚本创建的规则仅针对 Mosquitto 的 1883 端口且 RemoteAddress 限本地子网，适合临时课程演示；不要将 1883 端口映射到公网。演示结束后推荐以管理员身份运行 [scripts/restore_broker_local.cmd](scripts/restore_broker_local.cmd)，恢复原配置并移除防火墙规则。

#### 2. 其他电脑：用 Broker IP 启动角色

先在客户端电脑取得最新项目代码并安装依赖（只需一次）：

```powershell
uv sync --locked
```

不要把客户端脚本里的地址填成 `127.0.0.1`，因为那会指向客户端自己。将命令中的 `BROKER_IP` 换成 Broker 电脑打印出的 IPv4 地址，例如 `100.81.43.178`：

```powershell
# 推荐：同一台客户端电脑一次启动三个独立角色窗口
scripts\run_remote_trio.cmd BROKER_IP
```

也可以手动开三个终端，分别运行：

```powershell
scripts\run_analysis.cmd BROKER_IP
scripts\run_subscriber.cmd BROKER_IP
scripts\run_publisher.cmd BROKER_IP
```

启动脚本把 `BROKER_IP` 写入 `IOT_BROKER_HOST`，三个页面的侧栏“Broker 地址”会自动预填为这个 IP、端口 `1883`。如果已经打开页面且地址仍是 `127.0.0.1`，断开连接后可直接在侧栏改成 Broker IP。

#### 3. 现场顺序与预期

1. 你（Broker 电脑）保持 `show_broker_info.cmd` 显示 `0.0.0.0` 监听和 `Running`，不需要打开三个前端。
2. 同学先启动分析端 → 点击“启动采集并写入”；再启动订阅端 → 点击“连接 Broker”，在“选择订阅内容”里勾选所需指标（默认全选三项，可只选其中一项）→ 点击“应用订阅”；最后启动发布端 → 点击“连接 BROKER”，此时侧栏应显示你的 IP → 点击“开始回放”。
3. 三个前端都仍由客户端电脑的 `http://localhost:8501/8502/8503` 打开；只有 MQTT 流量走你的 IP:1883。数据库文件保存在客户端分析端电脑。
4. 全量完成后订阅端有效接收 24,617 条；分析端数据库 24,617 条，预测页正常。用 `show_broker_info.cmd` 可同时给出 Broker 的监听证据。
5. 如果连接超时，依次确认：两边在同一可互通网络（校园 Wi-Fi 可能开启客户端隔离，改用手机热点或 Radmin VPN）→ 填的是当前正确的局域网 IPv4 → Broker 状态脚本显示 `0.0.0.0` 与防火墙 Allow → 用 `Test-NetConnection <IP> -Port 1883` 检查 `TcpTestSucceeded`。

### 方式 D：安全模式（MQTTS + 账号密码 + ACL，推荐答辩演示）

安全模式使用 8883 端口的 MQTT over TLS（MQTTS），并在 Broker 上关闭匿名登录、启用密码文件和按角色划分的 ACL。

1. 在仓库根目录生成/刷新课程演示证书、密码文件和 ACL：

```powershell
scripts\setup_broker_tls.cmd
```

需要本机有 `openssl` 或 WSL Ubuntu（内部调用 openssl），以及 Mosquitto 自带的 `mosquitto_passwd.exe`。脚本会在 `config\certs\` 生成 CA、服务器证书、私钥、密码文件和 `aclfile`（该目录已加入 `.gitignore`，不要提交私钥）。演示账号：`iot_publisher`、`iot_subscriber`、`iot_analyst`，初始密码见脚本输出和桌面《IoT项目传输安全处理说明》。

2. 启动安全 Broker（保持窗口打开；不要与 1883 的 Windows 服务混淆）：

```powershell
scripts\run_secure_broker.cmd
```

它读取 [config/mosquitto.secure.conf](config/mosquitto.secure.conf)，只监听 `127.0.0.1:8883`，要求客户端使用 CA 校验证书并登录。

3. 启动三端安全模式：

```powershell
# 同一台电脑
scripts\run_secure_trio.cmd
# 或跨设备：Broker 电脑运行安全 Broker，客户端电脑执行
scripts\run_secure_trio.cmd <BROKER_IP>
```

三个包装脚本会分别设置 `IOT_BROKER_PORT=8883`、`IOT_TLS_ENABLED=1`、`IOT_TLS_CA=config\certs\ca.crt` 和对应角色账号；也可以单独运行 `run_secure_publisher.cmd`、`run_secure_subscriber.cmd`、`run_secure_analysis.cmd`。页面侧栏也提供 TLS、CA、客户端证书/私钥、用户名和密码输入，方便手工验证。

安全模式的处理边界：

- **加密与完整性**：客户端始终调用 `tls_set(..., tls_version=ssl.PROTOCOL_TLS_CLIENT)`，并调用 `tls_insecure_set(False)`，不提供跳过证书/主机名校验的开关；服务器证书 SAN 包含 `localhost`、`127.0.0.1` 和本机局域网 IPv4。
- **认证**：`allow_anonymous false`，`mosquitto_passwd` 生成哈希密码；普通 TLS 只验证服务器，若需双向认证可在客户端证书/私钥栏填写 mTLS 文件，并在 Broker 配置 `require_certificate true`。
- **授权**：`aclfile` 只允许发布账号写 `iot/+/+/+`，订阅账号和分析账号只读 `iot/+/+/+`，不能用订阅账号发布，也不能用发布账号窃听。
- **默认本机边界**：安全配置默认只监听 `127.0.0.1`；局域网演示时才改为 `0.0.0.0` 并用防火墙只放行本地子网 TCP 8883，不要把 8883 映射到公网。
- **未覆盖**：这是课程演示用自签 CA 和演示密码；生产环境应使用受管 CA、密钥库、证书轮换、最小权限账号和设备级证书。

## 4. 数据说明

原始文件位于 `data/raw/`：

| 文件 | 指标 | 非空读数 | 空值 | 范围 |
|---|---|---:|---:|---|
| `temperature.txt` | 温度 °C | 8,207 | 15 | -3～25 |
| `humidity.txt` | 湿度 %RH | 8,207 | 15 | 12～100 |
| `pressure.txt` | 气压 hPa | 8,203 | 19 | 986～1038 |

数据质量事实（由程序读取验证）：

- 每份文件 116 行，每行是一整天的 JSON 对象，不是逐条记录；全部可解析。
- 三个文件各有 8,222 个时间键且完全一致，无重复键；时间范围 `2014-02-13T00:00:00` 至 `2014-06-08T23:50:00`。
- 时间键未排序、采样间隔不规则（以 10/20/30 分钟为主，最大间隔 4 小时），读取时排序。
- 值原来是字符串，有 `"3"`、`"3.0"` 两种形式；转成数值后计算。空字符串是缺失，入库和原始图表均保留缺口，不填零。
- 15 个时间戳三项全缺失，4 个时间戳只有气压缺失，所以三项完整记录为 8,203 条。数据库只保存收到的读数，不创建“三项全为空”的占位行；因此入库后宽表为 8,207 行，不等于原始对齐索引的 8,222 行。
- 数据来自 2014 年，页面横轴是观测时间，不是当前系统时间。

## 5. MQTT 消息约定

主题：`iot/<site>/<device>/<metric>`，默认站点 `demo`、设备 `sim01`、指标 `temperature|humidity|pressure`。默认发布三指标；订阅端默认订阅 `iot/+/+/+`。

UTF-8 JSON 示例：

```json
{
  "schema": "iot-env/v1",
  "site": "demo",
  "device": "sim01",
  "metric": "temperature",
  "ts": "2014-02-13T00:20:00",
  "value": 4.0,
  "unit": "°C",
  "seq": 2,
  "sent_at": "2026-12-20T17:00:00+08:00"
}
```

- `ts` 保留原始观测时间且不带时区；`sent_at` 是本次回放的发送时间。
- `seq` 是本次回放中的消息序号，仅用于观察，不用作去重键。
- QoS 1，非保留消息，clean session；各角色使用不同随机 client ID。
- 订阅端对无效 JSON、字段缺失、错误单位、主题与载荷不匹配的消息只标记“格式异常”，不影响有效消息处理。
- 分析端按 `(site, device, metric, ts)` 幂等写入：同一业务键无论重复收到多少次，只保留第一条，防止 QoS 1 重复投递放大数据。

## 6. 存储、预测与实现要点

### SQLite

`src/iot_system/storage.py` 用短连接打开 `data/iot_history.db`（WAL 模式、busy_timeout）。`observations` 表同时保存规范化字段和原始载荷，方便审计。分析端读取时把长表透视为以时间为索引的宽表。

**高频回放的关键实现**：paho 的 `on_message` 回调不能逐条同步开关 SQLite 连接；实测这种写法在无间隔全量回放时虽然客户端收到全部消息，但 Broker 的内存队列会因写库过慢而溢出。现在回调只做解析和入队，单独的写库线程每次合并最多 500 条在同一个事务里 `executemany INSERT OR IGNORE`。全量回放测试验证 24,617 条全部入库，无丢失、无重复。

### 温度预测

`src/iot_system/forecast.py`：

- 原始数据重采样为整点小时均值，只用于建模；最多连续 6 小时的内部缺口按时间线性插值，原始表和原始曲线不变。本数据中每项指标合计插值 16 个小时。
- 目标为温度；特征包括起点可获得的温度滞后、湿度/气压水平与变化、滑动均值/标准差、目标时刻的小时/年内日序/星期周期与趋势项。训练时按特征列使用标准化 + Ridge。
- **直接多步策略**：对预测步长 1～24 小时分别训练一个岭回归，避免递归一步预测的误差累积；不把未知的未来湿度、气压当作已知。
- 时间外回测：训练段为 `2014-02-13 00:00` 至 `2014-06-01 23:00`；测试段固定为最后 7 天 `2014-06-02 00:00` 至 `2014-06-08 23:00`，每 24 小时滚动一个起点，每次预测未来 24 小时。测试期没有参与参数拟合，也没有随机划分。
- 固定数据上当前结果：

| 模型 | MAE（°C） | RMSE（°C） | R² |
|---|---:|---:|---:|
| 持续性基线 | 3.234 | 3.861 | -0.265 |
| 日周期基线 | 2.054 | 2.515 | 0.464 |
| **直接多步岭回归（页面推荐）** | **1.324** | **1.725** | **0.748** |

这些数字只描述该历史数据的回测，不是对未来真实天气的性能保证。页面同时显示基线和模型、回测期和预测区间，避免只展示一条“好看”的拟合线。

### 图表与界面

三个页面由 `src/iot_system/ui.py` 统一为 StyleKit **Swiss International（瑞士国际风格）**：严格左对齐的 12 栏网格（内容上限 1200px、桌面栏距 24px）、Helvetica 系无衬线字体且仅用 400/700 两档、白底黑字、信号红只用于小面积结构与关键标记、一个 Cadmium Yellow 海报色块作为页头分区。零圆角、零阴影、无装饰性渐变；KPI 用 2px 黑线和大字号分组而非卡片，空状态引导是 2px 灰线的结构性索引行，hover 只把线条激活为红色。Plotly 图表同步改为黑白灰配色，信号红只标记推荐预测、线性趋势与关键末值。实时区域使用 Streamlit 原生 fragment 定时刷新，不额外引入 Redis、Celery 或前端构建工具。

## 7. 项目结构

```text
.
├─ apps/
│  ├─ publisher.py       # 发布端 GUI
│  ├─ subscriber.py      # 订阅端 GUI
│  └─ analysis.py        # 分析端 GUI
├─ src/iot_system/
│  ├─ config.py          # 指标元数据、默认配置、主题
│  ├─ protocol.py        # 消息数据类、编码与校验
│  ├─ data_source.py     # 原始日 JSON 展开、清洗、范围筛选
│  ├─ mqtt_client.py     # 发布/接收封装、分析端批量写库
│  ├─ replay.py          # 可暂停的后台回放线程
│  ├─ storage.py         # SQLite 表、幂等写入、查询
│  ├─ analytics.py       # 描述统计、相关性、线性拟合
│  ├─ forecast.py        # 时间序列特征、回测、训练、预测
│  ├─ charts.py          # Plotly 图表构造
│  └─ ui.py              # Streamlit 公共样式与组件
├─ config/mosquitto.conf
├─ data/raw/             # 三份原始数据
├─ scripts/              # 三个 Windows 启动脚本
├─ tests/                # 单元测试与真实 Broker 集成测试
├─ docs/                 # 需求与设计说明
├─ pyproject.toml
├─ uv.lock
└─ Readme.txt            # 课程提交用的小组成员与分工模板
```

## 8. 测试

```powershell
uv run --locked pytest
```

Mosquitto 正在本机运行时执行全部 34 项测试；没有运行 Broker 时真实 MQTT 测试自动跳过，其余测试仍可运行。覆盖：

- 原始数据行数、范围、缺失、日期筛选；
- 消息约定、非法输入、主题不匹配；
- SQLite 幂等写入、批量事务与查询；
- 回放顺序、缺失跳过、暂停/继续/停止；
- 预测时间切分、指标一致性、未来预测区间；
- 真实 Mosquitto 发布/接收/入库，以及 5,000 条高频突发消息零丢失。
- 订阅选项生成：留空站点/设备时使用三个具体指标过滤器而非 `iot/+/+/+`；单选只生成一个过滤；非法站点/设备被拒绝。
- 真实 MQTT 选择性接收：选温度时即使发布三指标也只收到温度；改为湿度和气压后旧温度订阅被取消、计数与消息表清空，只收新选择；取消全部后不再接收。

## 9. 常见问题

- **`mosquitto` 命令找不到但服务 Running**：安装目录未加入 PATH。把 `C:\Program Files\mosquitto` 加到当前用户 `Path`，重开终端；不影响本项目 Python 代码连接 Broker。
- **端口 8501/8502/8503 已占用**：关闭之前未退出的 Streamlit 进程，或手动命令改用其他 `--server.port`。不要同时运行两个发布页进程。
- **分析页数据库为空**：先在分析页左侧启动采集，再回放；计数每秒更新，图表在点击“刷新数据与图表”后重新读取。
- **预测提示小时数不足**：需要数据库中至少有 760 小时的有效温度序列（三指标齐全）；回放完整日期范围后满足。只回放最后几天不够建回归特征和 7 天回测；可在分析端左侧点击“导入原始数据（离线全量）”快速补齐（约 24,617 条观测）。
- **回放太慢/太快**：调整每个时间戳间隔；`0.02` 秒用于正常演示，脚本级全量测试可用 `0`。暂停后后台线程等待，不丢当前批次。
- **中文终端乱码**：脚本已设置 `PYTHONUTF8=1`，手动运行 PowerShell 可先执行 `$env:PYTHONUTF8='1'`。
- **uv 缓存目录权限问题**：如果机器策略限制默认缓存，可先设置 `$env:UV_CACHE_DIR` 指向可写目录再运行 `uv sync --locked`。

## 10. 局限与后续可做

- 默认是本机演示；局域网模式使用临时脚本配置且匿名、无 TLS，只适合可信实验网络。生产化需要账号、ACL、TLS、持久会话等，不属于本项目范围。
- 训练数据仅约四个月、单一模拟测点；预测模型是统计回测演示，不能用于真实业务决策。
- 可选的测点位置/地图、告警、更多指标等扩展不影响当前核心闭环。
