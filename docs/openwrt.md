# OpenWrt 双端开发和验收

本期覆盖 frpc 与 frps，兼容原有合并式管理。继续以有序补丁修改上游，安装包和 LuCI 单独维护，构建、测试与发布仅使用 GitHub Actions。

| 编号 | 交付与验收 |
|---|---|
| W1 | OpenWrt 24.10 IPK、25.12 APK，独立 frpc-admin、frps-admin，可共存。附 Debian DEB。架构按实际包管理器识别，区分大小端、浮点 ABI、不同版本的架构名。 |
| W2 | LuCI 按双端独立展示开关、进程、连接、注册、同步、资源、错误、日志与版本。支持保存、校验、应用、重启、默认模板、历史、差异、导入导出和手机端中英文。 |
| W3 | procd 托管、异常恢复、身份持久化、sysupgrade 保留、原版配置迁移。默认停用，启动前填写凭据。低资源和临时状态不频繁写 Flash。 |
| W4 | frpc 本地、合并、完全托管模式。frps 控制台支持完整受管配置、历史、批量与差异预览。保留本地身份、信任、路径与插件权限，受保护迁移、凭据轮换。 |
| W5 | 版本与本地变更冲突保护、临时文件原子替换、应用前校验、确认和超时回退。失败版本不得循环重启。 |
| W6 | 系统与软件包信息、脱敏诊断、注册模板和升级提醒。支持签名源及手动下载安装。 |
| W7 | Actions 验证双端安装、升级、服务控制、转发、配置替换与回滚、LuCI、跨架构运行和原版兼容，记录实测范围。 |

## 第五期 LuCI

[W8–W22](phase5.md) 从 admin.9 起提供按安装角色显示的本机面板。双端切换时每个角色各自保留草稿，刷新页面会丢失草稿。点击“编辑原文”才加载随包分发的 CodeMirror 编辑器，支持 Tab / Shift+Tab、Ctrl+F、Ctrl+S、Esc、换行和全屏。编辑器、比较组件与许可证均打包在 LuCI 中，无需外网加载。脱敏预览只放行常用字段，原文和导出文件含敏感信息。

- “保存”只写入配置。“保存并应用”在服务已启用时可用，重启后按进程与状态文件确认，托管客户端还要观察注册状态。服务处于停用状态时先校验、保存，再启用。
- 历史最多展示三份。恢复到草稿后可比较差异，再手动保存。远端或其他本机写入改变文件摘要时，未编辑的内容会重新载入。有草稿时暂停覆盖，选择“保留草稿继续编辑”后，下次保存会以最新磁盘文件为基准。
- “运行信息与升级”显示程序、LuCI、运行版本和包管理器。点击“检查更新”才从浏览器直接请求 GitHub 的最新发行元数据，离线时可手动核对。软件包管理仍由 opkg / apk 负责。
- frps 的在线托管数量仅包含在线并已验证的设备。没有启用面板统计时无法获取映射和连接指标。面板只监听回环地址时应在授权的本地访问环境打开。

## 选择安装包

在路由器上执行 `grep DISTRIB_ARCH /etc/openwrt_release`，从 [Releases](https://github.com/dixtdf/frp-admin/releases) 下载同名的 `openwrt-架构.tar` 和 `router-sha256.txt`。以包管理器识别的架构为准。建议在电脑校验并解包，仅将目标格式和所需角色复制到设备，避免占满 /tmp。以下以 x86_64 为例。

```sh
grep '  openwrt-x86_64.tar$' router-sha256.txt | sha256sum -c -
tar xf openwrt-x86_64.tar
```

每个归档含独立签名的 APK、IPK 软件源和本次构建公钥。APK 和 Hayate 共用固定签名密钥，IPK 的 usign 另行生成。首次从旧版迁移时须核对新公钥。可将解包目录发布到自己的 HTTPS 静态站点。不要向系统导入未经核验的公钥。下面从已核验的目录安装双端，单端安装时去掉另一端的文件参数。LuCI 依赖 luci-base 和 rpcd，无界面设备可省略插件。

```sh
# OpenWrt 24.10
usign -V -p keys/usign.pub -m ipk/x86_64/Packages
opkg install ipk/x86_64/frpc-admin*.ipk ipk/x86_64/frps-admin*.ipk ipk/x86_64/luci-app*.ipk

# OpenWrt 25.12
apk --keys-dir "$PWD/keys" add apk/x86_64/frpc-admin*.apk apk/x86_64/frps-admin*.apk apk/x86_64/luci-app*.apk
```

Debian 使用 `dpkg --print-architecture` 选包，核对摘要后用 `apt install ./包名.deb` 安装。编辑配置后使用 `systemctl enable --now frpc-admin` 或 `systemctl enable --now frps-admin`。

## 首次连接

在 LuCI 的“服务 → FRP Admin”中先配置 frps，再启用 frpc。两端默认停用。服务端填写独立的面板密码和连接令牌。r5 模板自动持久化证书。服务端独立模式控制端口默认 121，面板默认仅监听 127.0.0.1:120。客户端模板使用 120，独立模式请将 serverPort 改为 121。共用 120、指纹配对、升级和回退见 [第三期指南](phase3-guide.md)。自签 CA 需在本地指定 trustedCaFile。仅放行实际使用的端口。

配置保存在 `/etc/frp-admin/frpc.toml` 和 `/etc/frp-admin/frps.toml`。迁移时先停止旧服务，通过编辑器载入 `/etc/frp/角色.toml`，核对路径与端口后校验、保存并启用。导出文件含明文凭据，请妥善保管。不要克隆设备的 device.key。

客户端模板采用 `adminMode = "full"`。完整托管使用独立 TOML，远程变更会重写受管字段，原有排版和注释可能变化。管理员可替换凭据和受信指纹，文件位置受本机授权限制。迁移前在设备端预设 `adminDestinations` 和 `adminTokens.next`，控制台通过别名选择凭据。出现本地冲突时先重新载入快照并比较差异。连接参数变更后等待重新注册确认，确认失败则回退。服务端配置可在可写目录下使用 Dashboard 管理，LuCI 依然可以本地编辑。

## 保留配置升级

从对应版本的 GitHub Release 核对新旧两个架构包的归档摘要。已安装的程序与 LuCI 应有匹配回退包。确认临时空间充足，备份配置、设备密钥和 UCI 开关。将两个归档和本仓库的 [upgrade.sh](../packaging/openwrt/upgrade.sh) 放到路由器上，使用绝对路径运行。示例变量分别为核对过的 64 位十六进制摘要。

```sh
sh /tmp/upgrade.sh frpc /tmp/new.tar "$NEW_SHA256" /tmp/old.tar "$OLD_SHA256"
```

脚本同时验证新包与回退包，按已安装情况升级 LuCI，用签名索引解除本地 APK 文件的摘要锁定。它不会导入系统公钥。手动安装 APK 时，LuCI 使用系统信任目录，遇到 UNTRUSTED signature 请先核对构建公钥。按上方命令使用本次发行目录的 keys，避免关闭验签。新 APK 公钥 SPKI DER 的 SHA-256 为 `4ef2852cf0c7993d1c07e92ebfa46f5cdc2d9d748e49b7bf17e270a55a387a14`。Actions 读取仓库 Secret `OPENWRT_APK_PRIVATE_KEY`，本地构建用 `OPENWRT_APK_KEY_FILE` 指定仓库外私钥。缺失或不匹配将停止构建。保留原钥以便验证历史包。

## 实测范围

- [第五期验收记录与截图](phase5-acceptance.md) 覆盖 admin.9 的双版本 OpenWrt 虚拟机测试、两台 iStoreOS x86_64 和两台 OpenWrt mipsel_24kc 的实机升级。

- [OpenWrt 24.10.0 与 25.12.0](https://github.com/dixtdf/frp-admin/actions/runs/52089771643) 使用 x86_64 QEMU，浏览器登录 LuCI，分别读取、校验、保存和启动服务，确认注册并通过映射访问 HTTP。opkg、apk 都将三个包从测试版本 0.0.1-r1 升级到 0.72.1-r4，核对开机状态、设备密钥和两份配置。测试低版本和目标版本使用同一套程序，只验证包升级行为。
- [兼容性与托管测试](https://github.com/dixtdf/frp-admin/actions/runs/52089765221) 在 Linux 上验证原版互通、热更新、凭据别名、重连确认、断线回退、本地修改冲突与真实转发。
- DEB 在 amd64 Ubuntu 运行器上检查安装、版本和卸载。跨架构用户态模拟只验证程序能启动并输出版本。尚未覆盖刷机保留、长期负载和所有衍生固件。
