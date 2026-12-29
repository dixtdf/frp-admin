# frp-admin

[OpenWrt 双端安装、LuCI 与配置托管](docs/openwrt.md) · [下载发行包](https://github.com/dixtdf/frp-admin/releases)

[![Verify](https://github.com/dixtdf/frp-admin/actions/workflows/ci.yml/badge.svg)](https://github.com/dixtdf/frp-admin/actions/workflows/ci.yml)
[![Release](https://github.com/dixtdf/frp-admin/actions/workflows/release.yml/badge.svg)](https://github.com/dixtdf/frp-admin/actions/workflows/release.yml)

在 frps 的 Dashboard 中管理多台 frpc、代理和 Visitor。[下载 v0.72.1-admin.9](https://github.com/dixtdf/frp-admin/releases/tag/v0.72.1-admin.9) · [全部发行版](https://github.com/dixtdf/frp-admin/releases) · [需求和验收](REQUIREMENTS.md) · [补丁目录](patches/series) · [上游 frp](https://github.com/fatedier/frp)

这是独立增强版。安装方式仍为 frps、frpc 两个程序。无需额外 Agent、客户端管理端口或独立数据库。仅在增强版间协商管理功能，未增强设备可从“客户端管理”查看。

[第五期 LuCI 需求](docs/phase5.md) · [第五期验收与截图](docs/phase5-acceptance.md)

[第四期客户端管理指南](docs/phase4-guide.md) · [R48–R67 需求](docs/phase4.md) · [第四期验收记录](docs/phase4-acceptance.md) · [第三期配置、配对、升级与灾备](docs/phase3-guide.md) · [第三期验收要求](docs/phase3.md) · [R26–R47 逐项验收](docs/phase3-acceptance.md) · [第二期管理指南](docs/operations.md) · [早期验收记录](docs/verification.md)

## [面板导航](docs/phase4-guide.md)

admin.9 更新 OpenWrt 的 LuCI。单端直接显示已安装的服务，双端可以切换。完整配置默认脱敏，支持 TOML 编辑、差异比较、历史恢复和远程变更提醒。使用 [OpenWrt 安装与升级指南](docs/openwrt.md) 选择对应架构和包管理器。

admin.8 将普通连接、受管设备和离线记录汇总到「客户端管理」`#/clients`。进入设备后可独立查看概览、映射、Visitor、监控、日志、配置、任务及设置。批量管理、配置模板、任务中心、日志与告警有独立主菜单。原有设备链接保持兼容，仅更新 frps 即可使用新界面。可选的远程升级需要在客户端宿主机[单独授权](docs/phase4-guide.md#可选的-linux-升级服务)。

面板统一了登录页、导航、列表、图表与配置编辑器的浅色和深色主题。蓝色箭头表示流入，绿色箭头表示流出。手机上可在配置编辑器中点“全屏”，完成后点“收起”。以下截图来自 [GitHub Actions 浏览器测试](https://github.com/dixtdf/frp-admin/actions/runs/52450775932)，使用测试设备和示例配置。

| 页面 | 预览 |
| --- | --- |
| 登录与概览 | [登录](docs/login.png) · [服务概览](docs/overview.png) · [手机概览](docs/overview-mobile.png) |
| 服务端管理 | [浅色](docs/server.png) · [深色](docs/server-dark.png) · [手机配置](docs/server-mobile.png) |
| 客户端 | [列表](docs/clients.png) · [手机](docs/clients-mobile.png) · [详情](docs/client-detail.png) · [日志与告警](docs/monitor.png) |
| 全局记录 | [任务中心](docs/tasks.png) · [日志与告警](docs/events.png) |
| 代理映射 | [全局映射](docs/proxies.png) · [详情与流量](docs/proxy-detail.png) · [手机管理](docs/mobile.png) |

![frpc 代理映射管理页面](docs/devices.png)

## 首次部署

推荐按 [TCP 120 复用与自动配对指南](docs/phase3-guide.md) 部署。以下示例使用独立面板和自备证书。

准备两端独立的运行目录。使用匹配服务域名的 TLS 证书和私钥，替换下列占位值。设备、面板使用不同的长随机口令。示例用回环地址保护面板，适合服务器本地访问或通过安全隧道连接。

**服务端 frps.toml**

```toml
bindPort = 7000
adminStore = "./data/devices"
auth.token = "REPLACE_WITH_RANDOM_FRP_TOKEN"
transport.tls.certFile = "./server.crt"
transport.tls.keyFile = "./server.key"
transport.tls.force = true

webServer.addr = "127.0.0.1"
webServer.port = 7500
webServer.user = "admin"
webServer.password = "REPLACE_WITH_SEPARATE_RANDOM_PASSWORD"

# 按需启用对应监听端口
# vhostHTTPPort = 8080
# vhostHTTPSPort = 8443
# tcpmuxHTTPConnectPort = 5002
# kcpBindPort = 7001
# quicBindPort = 7002
```

**客户端 frpc.toml**

```toml
serverAddr = "frps.example.com"
serverPort = 7000
adminMode = "full"
clientID = "home-nas"
adminKeyFile = "./data/home-nas.device"
auth.token = "REPLACE_WITH_RANDOM_FRP_TOKEN"
transport.tls.enable = true
transport.tls.useSystemCa = true
# 私有 CA 可将 useSystemCa 改为 false，配置下行
# transport.tls.trustedCaFile = "./ca.crt"
```

1. 分别运行 `./frps -c frps.toml` 和 `./frpc -c frpc.toml`。Windows 使用对应 exe。
2. 打开 [本地管理面板](http://127.0.0.1:7500/)，用 webServer 账号登录，进入 **设备管理**。如果经网络访问，请使用独立管理域名、HTTPS 和访问控制。不要在同一主机名的其他端口托管不可信服务，浏览器 Cookie 不按端口隔离。代理终止 TLS 时需设置安全 Cookie 标志并透传正确 Host。
3. 选择设备，添加映射，填入客户端可达的本地地址和端口。确认保存后分别查看目标版本、已应用版本与映射运行状态。使用官方的全局代理名规则，建议给不同客户端的映射加唯一前缀。
4. 新设备使用不同的 clientID 和密钥文件，不要复制其他设备的密钥。注册时自动绑定，后续管理无需客户端逐次确认。设置 `adminDisabled = true` 可以在本地关闭管理。

## 运行和安全边界

- frps 需要启用 Dashboard，设置非空用户名、密码及 frp Token 或 OIDC。会话保存在内存中，重启后重新登录。浏览器采用表单登录，6 次失败后该来源暂停 1 分钟。未为管理员启用 TOTP 时，旧 API 与 /metrics 支持主动发送 Basic 凭据，不发浏览器挑战。
- 增强版 frpc 需要稳定的 clientID（full 可自动生成）和 TLS 身份校验（指纹、系统 CA 或私有 CA）。未满足条件时检查“客户端管理”。设备密钥默认放在配置文件旁，后缀 .device。目录需可写。初次绑定前须保证注册凭据和 ID 分配可信。
- 只有可信管理员应能访问面板。管理员可以创建通向客户端可达服务的映射。使用最小权限运行 frpc，限制网络、文件和端口访问。服务端记录含代理密钥等敏感配置，以本地 JSON 存储。保护并备份设备目录及客户端密钥。密钥遗失后先停用旧凭据，核实身份再进行人工恢复。
- full 模式会接管并重写客户端独立配置文件，默认服务端优先。merge 保留原有本地配置与 Store，远程条目以增量方式合并，同名项会被拒绝。local 禁止受管。两端各保留 30 份历史。单设备保存请求上限 96 KiB，单设备上限 256 条受管项。
- 按当前版本的配置类型生成表单，覆盖 TCP、UDP、HTTP、HTTPS、TCPMUX、STCP、SUDP、XTCP 和三类 Visitor。点击“更多配置字段”展开插件、健康检查和传输等选项，或直接填写官方结构化 JSON，例如 `{"transport":{"useEncryption":true,"useCompression":true}}`。插件默认关闭，确有需要时在 frpc 顶层逐项允许，例如 `adminPlugins = ["http2http"]`。文件服务、Socket、插件证书和密钥路径还须在 frpc 顶层 `adminPluginPaths` 列出规范绝对路径，例如 `adminPluginPaths = ["/srv/public"]`。授权目录及其中的符号链接都应可信，限制进程权限。获准插件的其他参数由管理员控制。VirtualNet 仍要求官方运行环境。
- 基础上报默认 15 秒，资源每 30 秒或更长，浏览设备详情时约 5 秒采样，网页每 4 秒获取可见数据。状态变化定期检测，约 2 分钟校准快照。CPU、内核和主机内存扩展数据主要来自 Linux /proc，容器内数据可能属于宿主机。中转统计依赖 frps 内存计数，不涵盖 XTCP 直连。
- 120 复用时支持直连 WSS。独立端口模式的 WSS 可由可信反向代理终止 TLS，再经回环 WebSocket 接入 frps。客户端信任的是该边缘代理，代理到 frps 的链路必须隔离保护。上面的 `transport.tls.force = true` 适用于端到端 TLS 模式，不能直接用于已在外层解密的 WSS 后端。直接连接可选 websocket 配合内部 TLS。
- 受管存储默认为工作目录下的 frp-admin-data。备份时保留完整目录。将其与证书、配置文件及密钥放在非公开位置。不要提交实际运行配置。

## 容器

镜像使用 `ghcr.io/dixtdf/frps:<发行标签>` 与 `ghcr.io/dixtdf/frpc:<发行标签>`，亦提供 latest。建议生产部署固定版本或摘要。Linux 示例使用 host 网络，运行前把配置内的相对路径改为容器内绝对路径，例如 /etc/frp/server.crt、/var/lib/frp/devices、/var/lib/frp/home-nas.device。每台机器单独准备 config 和 data 目录。

```sh
docker run -d --name frps --network host --restart unless-stopped \
  -v "$PWD/config:/etc/frp" -v "$PWD/data:/var/lib/frp" \
  ghcr.io/dixtdf/frps:v0.72.1-admin.9 -c /etc/frp/frps.toml

docker run -d --name frpc --network host --restart unless-stopped \
  -v "$PWD/config:/etc/frp" -v "$PWD/data:/var/lib/frp" \
  ghcr.io/dixtdf/frpc:v0.72.1-admin.9 -c /etc/frp/frpc.toml
```

## 构建和发布

仓库仅维护补丁、自动化、测试和文档。上游采用 Apache-2.0，发行包保留其 LICENSE。所有构建通过 GitHub Actions 完成。

- [Verify](https://github.com/dixtdf/frp-admin/actions/workflows/ci.yml) 在主分支和 PR 上按 upstream.json 检验基线与有序补丁，运行 Go、前端、浏览器和转发测试。
- [Release](https://github.com/dixtdf/frp-admin/actions/workflows/release.yml) 每天 UTC 03:17 或手动检查官方稳定版。记录 tag 解析的 commit，重新验证并使用官方交叉编译矩阵和打包布局，逐一比对官方归档清单、包内文件与 SHA256。candidate 模式仅构建验证。补丁冲突或缺少目标平台阻止新版发布。
- 发行基线 v0.72.1 对齐官方 17 个归档、校验表及两个四架构镜像。当前镜像目标为 Linux amd64、arm64、arm/v7 和 ppc64le。增强版二进制和哈希会与上游不同。手动指定 `revision=9` 可在已有官方基线的基础上发布 `v0.72.1-admin.9`，二进制 `--version` 与包名继续使用官方版本。已有 Release 不会自动覆盖。
