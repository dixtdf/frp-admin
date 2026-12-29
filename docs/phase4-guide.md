# 第四期客户端管理指南

适用于 v0.72.1-admin.8。已有 admin.5 和 admin.7 客户端可直接使用新版服务端界面。能力由客户端上报，远程升级需要额外的宿主机授权。参见[需求与验收标准](phase4.md)和[可信接入示例](phase3-guide.md#可信接入与共用-tcp-120)。

## 从设备找到映射

1. 登录后打开「客户端管理」`#/clients`。按在线、离线、异常、未受管筛选，可搜索名称、ID、地址、分组、系统和标签。没有权限的入口会隐藏。读取失败时页面提示错误，保留上次结果。
2. 进入受管客户端的概览。地址为 `#/clients/<固定设备ID>/overview`。改显示名称不修改登录身份。更新 ClientID 会影响下一次登录，请在配置中心预览，并检查同名冲突。旧任务没有历史名称时显示当前名称。新任务、事件与新产生的告警记录当时的名称。
3. 分别核对**连接、托管方式、配置状态和映射**。客户端在线时也可能尚未应用目标版本，或仅有部分映射正常。最后上报时间、已应用修订、运行和磁盘摘要可以区分上报延迟与本地配置漂移。离线时显示最后一次数据，重启服务后部分指标需重新上报。
4. 从「代理映射」添加、复制、迁移或编辑条目。支持 TCP、UDP、HTTP、HTTPS、TCPMUX、STCP、SUDP、XTCP。插件需要客户端本地授权。自动端口填 0，分配后查看实际端口。端口提示包含运行中的普通连接、自动分配、离线设备的目标配置、配额和服务端保留端口。实际绑定以 frps 监听结果为准。迁移独占端口建议先停用来源并等待释放。
5. STCP、SUDP、XTCP 可用「配置中心 → 双端向导」。从映射或 Visitor 的「诊断与日志」查看注册状态和关联事件。远程探测仅支持已配置的目标，HTTP 使用 HEAD。注册成功、后端探测成功都不能证明外网可达。

![客户端目录](clients.png)

## 保存、下发与撤销

- 「设置」内编辑名称、分组、标签、上报周期和资源配额。「配置中心」内切换基础配置、网络与传输、认证与安全、高级配置或源码，支持 JSON、TOML 与 YAML 的受管文档，具体结构参见[配置与回退](phase3-guide.md#配置任务与回退)。
- 仅保存草稿不会下发。预览后核对设备、修订、差异和 Visitor 依赖。目标或编辑内容改变后重新生成预览。完整托管的写入会核对文件摘要。普通映射编辑保存前同样经过服务端预检。
- 「任务中心」`#/tasks` 按设备和状态追踪修订。「日志与告警」`#/events` 可筛选、导出并返回设备。保存成功后仍需核对客户端上报。离线时可以排队，只有尚未发送的配置发布可以取消。重试失败任务前先排除漂移。升级失败后需重新核对版本。
- 「任务与操作」提供重载、重启、暂停和恢复、断开、禁止、绑定、解绑和密钥轮换。断开后客户端可能自动重连。要永久删除记录，先停用本机 frpc，解除禁止和绑定，清理配额预留与其他设备的 Visitor 引用，再输入 ClientID。删除涉及管理记录和历史，不会删除宿主机文件或已存在的外部备份。

## 接入与批量操作

「添加客户端」`#/enroll` 可按 Linux、OpenWrt、Debian、Docker、Windows 或 macOS 生成接入示例。地址必须从客户端可达，端口取自当前 frps。核对独立渠道取得的指纹或证书信任，填写令牌并持久化设备密钥。接管已有客户端时合并连接字段，保留本地业务配置。新设备请重新生成身份。

从已有设备复制时先注册目标设备。副本移除公共身份，清空密钥占位，停用映射，清除 Visitor 监听端口，重置 TCP 和 UDP 远程端口。核对域名和端口、补齐凭据后再预览。

「批量管理」`#/batch` 只写入明确选择的目标。可仅修改名称、标签、分组和上报周期，或逐台预览模板替换。预设和自定义模板会替换目标映射，默认沿用各自的公共连接配置。多机一次提交，各自异步应用。保存到「配置模板」`#/templates` 的内容会脱敏，导出前仍应检查自定义字符串是否包含敏感信息。

## 版本与升级

在设备「任务与操作 → 版本与升级」检查稳定发行版，核对上游版本、增强修订、架构、包管理器和 SHA-256。备份原程序、配置、设备密钥和证书。

| 安装类型 | 更新和恢复 |
| --- | --- |
| OpenWrt、Debian | 使用[对应的签名源或 DEB](openwrt.md)，保留旧版本及配置。失败时用原包恢复 |
| Docker | 在宿主机换用对应发行标签，保留挂载，失败时恢复旧镜像与配置 |
| 旧版、其他平台或未授权的独立安装 | 在宿主机替换匹配架构的已验证程序，重启核对注册，失败恢复原文件 |
| 已启用升级服务的 Linux 独立安装 | 管理员检查新版本并输入 ClientID 确认。升级会短暂中断该机的所有映射。任务在新客户端重连、确认运行版本和原配置后完成 |

### 可选的 Linux 升级服务

以下示例仅用于单实例 Linux 独立安装。使用 systemd、Python 3.9 或更新版本，frpc.service 以 root 运行，程序为普通文件 `/usr/local/bin/frpc`，配置为 `/etc/frp/frpc.toml` 且处于 full 模式。升级目录仅供 root 使用。系统需能通过 HTTPS 访问 GitHub API 及发布资产。先在宿主机安装支持该能力的版本。从对应发行标签的项目目录运行以下命令。

```sh
install -d -m 0700 /var/lib/frpc-upgrade
install -d -m 0755 /usr/local/lib/frpc-upgrade /etc/systemd/system/frpc.service.d
install -m 0644 packaging/upgrade/supervisor.py /usr/local/lib/frpc-upgrade/
install -m 0644 packaging/upgrade/frpc-upgrade.path packaging/upgrade/frpc-upgrade.service /etc/systemd/system/
install -m 0644 packaging/upgrade/upgrade.conf /etc/systemd/system/frpc.service.d/
systemctl daemon-reload
systemctl enable --now frpc-upgrade.path
systemctl restart frpc.service
```

升级请求只接受更高的正式版本和已核对的摘要。宿主机独立查询 dixtdf/frp-admin 发布信息、复核架构和摘要，验证版本与配置后原子替换。90 秒内检查原身份、服务端、注册状态及运行条目数。收到错误版本、无法注册或条目减少时恢复旧程序并重启。成功后保留 `/usr/local/bin/frpc.previous`。磁盘损坏、宿主机不可用或 systemd 无法重启时需要本机恢复。排查时查看 `journalctl -u frpc-upgrade.service` 和 `/var/lib/frpc-upgrade/result.json`。撤销授权前等任务结束，停用并禁用 frpc-upgrade.path，移除上述 upgrade.conf，重新加载 systemd 并重启 frpc。
