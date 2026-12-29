# 第三期集中管理指南

适用于 v0.72.1-admin.5 起的增强版。部署前请核对 [验收要求](phase3.md)、[安装包](openwrt.md) 和 [账号与安全](operations.md#账号与安全)。服务端和客户端均须升级才能获得全部能力。

## 面板导航

admin.8 的[客户端管理指南](phase4-guide.md)涵盖新版导航。admin.6 和 admin.7 采用以下导航，地址以 `/static/#/` 开头。下表列出管理员的主菜单。操作员、只读用户仅可进入其角色允许的页面。

| 主菜单 | 地址 | 使用场景 |
|---|---|---|
| 服务概览 | `#/` | 查看 frps 运行和流量 |
| 服务端管理 | `#/server/config` | 管理 frps 配置。全局限制、版本历史、维护与升级各有独立页面 |
| 全局映射 | `#/proxies` | 检查所有在线和离线映射，从详情跳转到所属设备 |
| 客户端列表 | `#/clients` | 查看全部连接、原版客户端与管理状态 |
| 设备管理 | `#/devices/summary` | 选择一台 frpc，按标签管理映射、Visitor、监控、诊断、日志、配置、任务及配额 |
| 注册设备 | `#/enroll` | 获取接入模板 |
| 模板与批量 | `#/batch` | 选择来源、勾选目标，预览配置或批量改名 |
| 账号与安全 | `#/security/profile` | 设置个人动态口令。管理员可在用户与 API 令牌页维护账号 |
| 操作审计 | `#/audit` | 筛选、订阅和导出审计记录 |

设备页链接带有固定设备 ID，刷新及浏览器前进、后退保留选中对象。旧链接 `#/manage?tab=server` 自动跳转至服务端配置页。旧设备链接保留目标 ID，未识别的设备显示注册指引。单台设备的端口、域名和流量配额在「设备管理 → 资源配额」中管理，面向整个服务的限制在「服务端管理 → 全局限制」中管理。

## 可信接入与共用 TCP 120

以下为私有管理网示例。将两个占位密码换成不同的长随机口令，并把两个监听地址替换为同一个实际的管理网地址。若使用容器，请挂载可写的配置目录和持久化数据目录。先准备目录并限制访问权限。

```toml
bindAddr = "192.168.10.2"
bindPort = 120
adminPortReuse = true
adminAutoCert = true
adminStore = "/var/lib/frp/devices"
auth.token = "REPLACE_WITH_REGISTRATION_TOKEN"
transport.tls.force = true
webServer.addr = "192.168.10.2"
webServer.port = 120
webServer.user = "admin"
webServer.password = "REPLACE_WITH_DASHBOARD_PASSWORD"
```

启动 frps 后通过可信途径取得控制证书的公钥指纹。管理员可在“服务端管理 → 维护与升级”查看，也可以在服务器上运行以下命令核对。

```sh
openssl x509 -in /var/lib/frp/devices/control.pem -pubkey -noout |
  openssl pkey -pubin -outform DER | openssl dgst -sha256
```

在“客户端 → 注册设备”复制地址、端口与指纹，核对无误后填写注册令牌。不要通过不可信 HTTP 网络获取指纹或输入口令。指纹和令牌共同构成配对凭据。

```toml
serverAddr = "192.168.10.2"
serverPort = 120
auth.token = "REPLACE_WITH_REGISTRATION_TOKEN"
adminMode = "full"
adminServerPin = "REPLACE_WITH_64_HEX_DIGITS"
loginFailExit = false
transport.tls.enable = true
```

- 自动证书存于 `adminStore/control.pem`，包含私钥。使用公有或内部 CA 时改用确切域名和 `transport.tls.useSystemCa = true` 或 `transport.tls.trustedCaFile`。同时设置指纹和 CA 会同时检查。使用自生成证书配对时要关闭模板中的系统 CA 校验并配置可信指纹。
- 120 复用只合并 HTTP 面板与 FRP 控制入口（TCP、内部 TLS、WebSocket、WSS）。面板自身是 HTTP，控制证书不能保护网页。建议通过受限网络或 SSH 隧道访问。需独立 HTTPS 面板时关闭复用，使用不同的端口。业务映射、HTTP/HTTPS 虚拟主机、TCPMUX 和 KCP/QUIC 的 UDP 监听按需另配。
- 首次启动 full 可省略 ClientID，自动 ID 在指定设备密钥旁的 `.id`，未指定时在配置文件旁的 `.id`。设备随机密钥默认是配置文件旁的 `.device`，OpenWrt 默认使用 `/etc/frp-admin/device.key`。每台设备使用独立可写目录。原版、旧版及未完成注册的客户端只能查看可观测信息。
- “配置与备注”修改显示名、分组和标签。显示名不改变主机名。修改登录 ClientID 或 user 要在配置中心操作，会触发重连。user 参与代理名称和 Visitor 寻址。变更前检查依赖、分组策略与域名，保留原始绑定和密钥。设备同名冲突时不可直接替代原设备。

## 配置、任务与回退

1. **full** 读取独立 TOML、YAML 或 JSON，自动导入代理和 Visitor。使用 includes、模板或启用 Store 时，应先在本地整理为独立文件。**merge** 仅叠加受管条目，保留本地映射。**local** 停用远程管理。只有本机能授予文件和插件权限，管理员无需逐次请求用户批准。
2. 配置中心使用统一的受管文档。`common` 包含登录、端点、传输和资源参数，`common.options` 使用原生字段（认证、TLS、日志、WebServer、元数据、特性开关等）。`proxies`、`visitors` 与原生结构一致，`interval` 为上报周期。导入前核对文档结构和预览，避免把原始启动文件当作受管模板。全文写入会规范化排版，尽力保留文件开头的独立注释。先保存原件。
3. 管理员预览配置差异、冲突和双端依赖，再确认下发。自动端口填 0，分配后看运行记录。启用插件须在本地授权 `adminPlugins`，涉及路径还须指定 `adminPluginPaths`。新证书文件预置在配置目录的 `certs` 下并填写绝对路径。不要改动保留凭据占位符。重命名、跨设备复制和迁移涉及密钥时重新输入。批量模板会替换目标映射，默认保留各设备的连接配置。多机一次提交，分别同步。迁移独占端口时先停用源映射并等待释放。
4. 草稿不下发。比较目标版本、已应用版本、磁盘和运行摘要。full 默认 `adminConflictPolicy = "server"`，本地漂移先留备份再恢复期望。使用 `manual` 时先比较两边快照再下发，`local` 优先接受通过冲突检查的本地修改。离线可排队，旧版本或过期摘要会被拒绝。任务中心可取消未发送的配置、重试失败版本或执行服务操作。暂停保留配置。断开后客户端可能自动重连。解绑保留密钥和历史，禁止接入用于阻止再次登录，轮换密钥需要原设备在线完成交接。
5. 映射和上报周期通常可热更新。变更主机、认证、ClientID、网络等公共参数需重连。试运行默认 90 秒，连续 5 次登录失败、启动失败或未确认时恢复原文件。失败版本停止自动重试。服务端可热改 `maxPortsPerClient`、`userConnTimeout`，其他影响监听或服务初始化的配置通过重启试运行。正常窗口 60 秒，面板变更 120 秒。重启会影响已有连接并使登录会话失效，必须在新入口重新登录并点击“确认保留”。
6. 面板监控页在没有设备时显示注册检查项。已注册设备按需订阅事件和资源。最近 500 条结构化事件及独立的 500 条操作审计可筛选下载。日志不读取主机任意文件。已配置的 TCP 服务可检查解析、连接及 HTTP HEAD。外网可达性需要独立验证。资源按 5 分钟记录，超过一天按小时聚合，超过 7 天按 3 小时聚合，最多保留 30 天。低资源模式按至少 60 秒采样，连接和配置变化按需上报。

## 入口迁移和升级

- 保留旧控制入口时，在 frps 顶层添加 `adminLegacyPort`，按需预置 `adminLegacyToken`、`adminLegacyCertFile` 和 `adminLegacyKeyFile`。先确认原版客户端仍可连接，再分批调整新端口、认证和指纹。使用同一份身份库，禁止多个进程并发改写。跨主机迁移先在设备上授权 `adminDestinations = ["host:port"]`。本地预置的 `adminTokens` 可通过 `adminCredential` 别名切换。可设置最多 8 个 `adminFallbacks`，格式为 host:port，共用认证和信任设置。试运行只验证新主地址。核对全部客户端的接入监听后再退役旧端口。
- “版本与升级”按系统与架构匹配发行包，显示上游版本、增强修订和管理协议。下载只接受指定仓库的正式版本，文件长度和 SHA-256 匹配后才返回。安装在宿主机执行，面板不持有 Docker Socket 或远程 Shell。Docker 记录旧镜像 ID、绑定目录和版本，拉取固定标签，核对镜像来源和修订，只替换目标服务。健康检查和注册失败时恢复旧镜像及对应数据。
- OpenWrt 使用 [离线升级脚本](../packaging/openwrt/upgrade.sh)，将新旧同架构归档、脚本通过 SSH 传入设备。分别从 GitHub Release 的资产元数据取得两份 SHA-256（不含前缀）。预留两个归档和临时解包空间。示例为升级已有 frpc 与同版本 LuCI。若安装有 frps，再将角色换为 frps 运行一次。脚本校验归档和包签名，检查配置、原服务开关、在线与原有注册状态。失败时尝试恢复旧包、配置和 UCI；返回 2 表示已回退。若宿主机掉电或包管理器损坏，需要使用独立备份修复。

```sh
sh upgrade.sh frpc new.tar "$NEW_SHA256" previous.tar "$OLD_SHA256"
```

- DEB 先保留原版本并用 dpkg 安装匹配包，检查 systemd、服务日志和注册状态，失败时安装旧包并恢复备份。独立二进制先解包到新目录，停服切换，保留旧目录供回退。Windows 保留原服务账号和工作目录。

## 备份与恢复演练

网页普通导出仅保留脱敏配置。服务端管理内的历史包含当时的凭据，选择历史时校验 SHA-256，预览不写入。客户端历史恢复由管理员在原设备上进行，服务端保管的密钥按所选版本恢复，本地密钥需原设备保有。两端服务端历史各 30 份，客户端本地文件轮转 3 份。清单恢复按 ID 匹配并检查修订，未确认前不会生效。

完整恢复需要受限、加密、独立存放的停服备份。备份 frps 的整个配置目录、证书与 adminStore（含 control.pem、账号、设备绑定和策略），以及各 frpc 原配置、证书、设备密钥、自动 ID、UCI 与版本。保存哈希清单并在独立隔离环境验证。先恢复相同版本 frps，核对指纹、登录和历史，再逐台恢复原设备，核对设备 ID、目标版本和真实转发。不要同时启动同一身份的副本。密钥遗失且无备份时应隔离旧身份，改用新 ClientID 和新密钥，核对设备后重新下发。
