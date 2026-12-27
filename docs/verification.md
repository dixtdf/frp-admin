# v0.72.1-admin.2 验收记录

- 上游 [fatedier/frp v0.72.1](https://github.com/fatedier/frp/commit/e5b06c767f624883bfde83313ff244100d73630b)，增强版 [38ad5af](https://github.com/dixtdf/frp-admin/tree/38ad5afda96401242b2a98db706e758c631dc7ad)，按 [series](../patches/series) 应用 0001–0015。
- [发布前回归](https://github.com/dixtdf/frp-admin/actions/runs/52031126648/job/160877691702) · [全部构建任务](https://github.com/dixtdf/frp-admin/actions/runs/52031126648) · [独立补丁修订](https://github.com/dixtdf/frp-admin/releases/tag/v0.72.1-admin.2) · [公开下载复验](https://github.com/dixtdf/frp-admin/actions/runs/52031824508)
- [操作与限制](operations.md) · [补充的浏览器验收](https://github.com/dixtdf/frp-admin/actions/runs/52031251940/job/160878017661) · [监控截图](monitor.png) · [集成测试](../tests/managed.py) · [互通测试](../tests/compatibility.py)

## 功能验收

| 范围 | Actions 实测 |
|---|---|
| R1–8 | 重新验证注册、隔离、重连、表单登录、会话、代理与 Visitor 增删改、八种代理和三类 Visitor 的配置。TCP、KCP、QUIC、WebSocket、WSS 真实传输。代理实测 TCP、UDP、HTTP、HTTPS、TCPMUX、STCP 和 SUDP，XTCP 核对注册和 Visitor 启动，未进行公网 NAT 穿透测试。 |
| R9 | Chrome 修改分组、上报周期和多个标签，按分组与标签筛选。 |
| R10 | 可视化字段来自注册类型。浏览器检查全部十种插件选项，编辑 static_file 路径和传输加密，另验证压缩字段保存后仍可读。插件未逐一实际启动。 |
| R11–12 | Go 测试转换带嵌套选项和字符串元数据的 TOML / YAML / JSON。浏览器切换三种格式、预览旧版，接口验证真实回滚后转发恢复。 |
| R13–14 | 检查事件与历史桶非空、样例共享密钥未进入监控载荷，Chrome 打开监控并诊断映射。未做 24 小时连续运行测试。 |
| R15 | 实测另一台设备抢占端口、通配域名下的域名被拒绝，另有预留规则单测。 |
| R16–17 | 真实中转后将设备额度设为 1 字节，观察代理撤下、超额告警、调高限额后转发恢复及恢复事件。单元测试覆盖代理额度、重复合并和回环 Webhook 接收。 |
| R18 | 创建只读用户并登录，禁止读取配置、写入设备、查看备份与审计。验证审计内容没有测试密码和令牌。 |
| R19 | 下载两台设备配置，先预览再批量提交，检查版本冲突不留下部分写入，按备份恢复设备名称。完整目录的离线灾备由部署方执行。 |
| R20 | Chrome 切换中英文和主题，验证桌面及 390px 手机视口，检查配置、资源、账号页无横向溢出。 |
| R21 | 使用增强版与官方 Linux amd64 程序，在 wire v1、v2 下双向互通。相同 ID 使用不同凭据时拒绝接管。 |
| R22–24 | KCP 客户端打开低资源模式并成功转发。放入损坏记录后重启，验证隔离数和其他客户端继续转发。管理界面由 frps 提供，无外部前端或数据库进程。 |
| R25 | 发布流程重新验证上游提交、按序应用补丁、检查冲突和空白错误，执行核心 Go 测试、前端单测与类型检查、双端编译、互通及浏览器回归。 |
| C1–3 | Chrome 双端向导同时配置代理和 Visitor，经 STCP 读取预期正文。验证批量预览无写入、确认后生效，未知诊断目标返回 404。 |
| C4–6 | TOTP 标准向量与重复码拒绝，测试 HTTPS OIDC 提供方签发 ID Token，校验 PKCE、账号映射和重复回调拒绝。签发、使用、撤销只读 API 令牌。未接入生产 IdP。 |
| C7 | 写入服务端三个限额，检查重启前配置未变，重启后当前值与期望一致。 |

## 发行物

公开下载比对官方资产名称、归档结构及本版 SHA256，17 个归档和 1 份校验表。镜像标签 `v0.72.1-admin.2` 和发布当时的 `latest` 均匿名读取。保留旧版 `v0.72.1`。下载复验逐一拉取 linux/amd64、linux/arm64、linux/arm/v7 和 linux/ppc64le，并将前三者的程序与对应归档逐字节比对。ppc64le 仅有镜像。跨平台编译与文件校验不代表所有平台均完成运行测试。

| 镜像 | 本次发布索引摘要 |
|---|---|
| [frpc](https://github.com/users/dixtdf/packages/container/package/frpc) | `sha256:cd68dfd3451d3ab297634fd1d75c6b406196061916ed908a9673a1afe663e1a2` |
| [frps](https://github.com/users/dixtdf/packages/container/package/frps) | `sha256:816f3bb0201c9d0d8f7a0f0b2a674390fc9ade95b22bf85605635c3d5be98c98` |

---

# v0.72.1 验收记录

- 上游 [fatedier/frp v0.72.1](https://github.com/fatedier/frp/commit/e5b06c767f624883bfde83313ff244100d73630b)
- [补丁和测试修订 db84efa](https://github.com/dixtdf/frp-admin/tree/db84efac04e3349ff08c8a1a2ac54dd25548c776)
- [发布任务](https://github.com/dixtdf/frp-admin/actions/runs/51999576887) · [测试日志](https://github.com/dixtdf/frp-admin/actions/runs/51999576887/job/160776471488)

## 运行验证

| 需求 | 证据和覆盖范围 |
|---|---|
| R1 | [集成测试](https://github.com/dixtdf/frp-admin/blob/46b8d45/tests/managed.py) 启动两台无映射的 frpc。创建独立 HTTP 测试服务，通过两个 TCP 入口读回相同的预期正文。测试修改端口、停用、回滚、删除、并发版本冲突、非法配置、离线变更和重启恢复，随后扩展到六台设备。 |
| R2、R4 | [准备脚本](../scripts/prepare.sh) 在 GitHub 托管环境校验官方标签对应的 commit，逐项检查并应用 [五组补丁](https://github.com/dixtdf/frp-admin/blob/db84efa/patches/series)。Go 核心包、管理模块、前端单测、类型检查和两个内嵌网页的构建均通过。仓库历史不含上游源码树。 |
| R5 | TCP、KCP、QUIC、WebSocket、WSS 五种底层传输都在回环环境中承载过 HTTP 测试流量。wire v1、v2 分别验证。WSS 在边缘终止 TLS。代理实测 TCP、UDP、HTTP、HTTPS SNI、TCPMUX CONNECT、STCP 和 SUDP。已测试 XTCP 代理注册及 Visitor 运行状态，未实测跨公网 NAT 打洞。全部 8 种代理、3 种 Visitor 和 10 种插件有结构化配置测试，插件未逐个运行。 |
| R6 | [桌面截图](https://github.com/dixtdf/frp-admin/blob/46b8d45/docs/devices.png) 和 [移动端截图](https://github.com/dixtdf/frp-admin/blob/46b8d45/docs/mobile.png) 来自发布任务的 Chrome 测试。展示上报的主机、连接和运行时信息，frps 统计单列。测试数据均为 GitHub 托管机上的临时设备。非 Linux 平台系统指标依赖可用数据。 |
| R7 | 检查 [客户端补丁](../patches/0002-client.patch) 的低频常规报告、状态差异与周期快照，以及 [服务端补丁](../patches/0003-server.patch) 的按需采样、连接归属、单调序号和版本判断。集成测试观察重连、同步和逐项状态。消息单元测试覆盖跨 v1 帧的 70 KB 内容、超限和乱序拒绝。未进行大规模设备负载测试。 |
| R8 | [独立登录页面](https://github.com/dixtdf/frp-admin/blob/46b8d45/docs/login.png) 已在 Chrome 中验证登录失败、正确登录、网页添加可用代理、手机布局、退出和无原生登录弹窗。单元测试还验证过期、失败限频、Cookie 属性、监控及调试路径的认证边界。 |

## 已发布程序互通测试

[下载后独立验收](https://github.com/dixtdf/frp-admin/actions/runs/52000315705) 在干净的托管机上通过公开链接重新下载全部 17 个归档，并验证 SHA256。Linux amd64 使用官方原版与增强版程序交叉测试。wire v1、v2 下，官方 frps 与增强 frpc、增强 frps 与官方 frpc、增强 frps 与增强 frpc 共 6 种组合均可转发。原版客户端只读展示。相同 clientID 更换设备密钥后被拒绝接管原配置。监控和调试路径也通过启动后实测。

[发布包浏览器复验](https://github.com/dixtdf/frp-admin/actions/runs/52000486048/job/160779334939) 直接运行下载的增强版程序，并在 Chrome 中增删改查代理和 Visitor、停用及重新启用、编辑上报周期和分组、按组搜索。代理变更后读取了真实 HTTP 正文，重新打开编辑器确认高级压缩字段仍存在。该轮也重新执行了上面的传输和互通测试。

工作流逐一拉取两组各 4 种平台镜像，检查可执行文件架构。其中 amd64、arm64 和 arm/v7 与对应归档的二进制逐字节相同。ppc64le 仅有镜像。跨平台构建与文件检查不代表已在所有目标设备运行。

## 发行验证

R3 的 [发布记录](https://github.com/dixtdf/frp-admin/actions/runs/51999576887/job/160777847275) 与 [GitHub Release](https://github.com/dixtdf/frp-admin/releases/tag/v0.72.1) 指向同一补丁修订。归档和镜像全部由 GitHub Actions 构建。17 个归档的名称、压缩格式、内部程序、LICENSE 和示例配置均按上游布局检查，另含一份本版 SHA256 清单。

两个 GHCR 镜像的 `v0.72.1` 与 `latest` 已匿名读取，发布时对应相同的索引摘要。两个索引都包含 linux/amd64、linux/arm64、linux/arm/v7、linux/ppc64le。

| 镜像 | 发布时的索引摘要 |
|---|---|
| [ghcr.io/dixtdf/frpc](https://github.com/users/dixtdf/packages/container/package/frpc) | `sha256:b4eeeca12966a009cb005d9f844e66d6a014168c758e8fede09106d9095c845e` |
| [ghcr.io/dixtdf/frps](https://github.com/users/dixtdf/packages/container/package/frps) | `sha256:63a5998e45189e0f8729a2d586441fbe9530d63ef18d0c27d81c1b69dcdc2ecd` |
