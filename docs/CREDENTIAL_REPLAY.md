# 联网凭据启动检查与换码保护

**云网关不运行模型时用[原码逐页授权流程](MODEL_FREE.md)。** 下文保留旧版 AG 凭据测试。新模式分别挂载专用凭据，保留文件检查，不为授权重新签发软件码。

从 `8f749b73409af99747cd71426897ff20c0dfc87b` 增量修复。凭据读取固定在 `7125000dc034a55608dc38cd0c08d0e49414aca5`，复验请取含探针和浏览器用例的 `32e4e5469e8fb4bfdc0df9eb0e8911633d3e0a7e`。只变更服务端凭据读取，未改变身份、授权、工具、预算、数据库或前端格式。**检查启动不需要签发软件码。计划换码先读下节。**

## 换码前先保护本页数据

- 部署补丁或检查凭据不会换码。[签发逻辑](../server/bian_owner.py#L71-L115)按同一库的单个软件身份提交事务。每次成功 `grant --software` 都替换旧码并重建本次明确选择的权限，`revoke --software` 删除授权。单加 `--online-chat` 不继承个人接续，旧码不能自动升权。持有联网码仍须网关启用、额度充足且用户主动选择，页面默认本地 Qwen。
- 旧页面下次核验会收到 401 并退出，前台通常每 4 秒刷新，实际时间受断线和页面状态影响。[退出会清空本页内存和提醒](../runtime/companion/app.js#L1175-L1185)。保存失败的改动也会丢失。[加密存储](../runtime/companion/app.js#L730-L748)用访问码和网页来源派生槽位及密钥，副本留在原浏览器配置中。换码后旧密文可能还在，新码看不到也无法在页面恢复。仅复制密文、回退程序、再签普通码都不能恢复它。
- 计划性换码、撤销、到期或改变来源前，请本人按[换码备份与恢复](BOOK_BACKUP.md)逐一保护原浏览器的列表、未保存项和草稿。先保护旧页面未保存内容再加载新版。原码有效时导出独立口令加密的文件，重新打开逐项核对后取消，确认可用再换码。新码下本人可主动预览、追加并核对刷新恢复。原浏览器密文与可携带的文件是两份不同的副本。
- 没有完成留存或未获明确同意，暂停计划性换码，保持本地配置。紧急泄密优先撤权并告知可能丢失。没有自动迁移或双码过渡。不要回灌旧授权库、延长旧码或复用密钥。

## 为什么拒绝普通 0440

旧版仅检查组和其他权限位，在合成样本中 `0400`、`0600`、`0700` 可通过，`0440` 统一报 `missing or invalid dedicated relay credential`。旧判断无法识别 ACL 的组类掩码。[systemd v255 的写入逻辑](https://github.com/systemd/systemd/blob/v255/src/core/exec-credential.c#L176-L192)先设只读，再为服务 UID 增加读权限。[Linux ACL](https://man7.org/linux/man-pages/man5/acl.5.html)存在掩码时，组权限位体现掩码，不能由它推断实际读者。

[读取实现](../server/bian_providers.py#L174-L253)只用 `CREDENTIALS_DIRECTORY` 定位。绝对目录逐级禁止跟随链接，末级目录须属 root 或服务 UID，组及其他人不可写。用固定父目录打开单链接普通文件，在同一描述符上检查元数据、权限和 ACL，限长读取后复查。只接受以下两类。

|文件|附加条件|
|---|---|
|进程有效 UID 自有 `0400` 或 `0600`|Linux 必须明确无访问 ACL（读取返回 ENODATA）。其他读取错误拒绝。|
|仅 Linux，root:root `0440`|非 root 有效 UID，`system.posix_acl_access` 必须精确为 `user::r--,user:<有效UID>:r--,group::---,mask::r--,other::---`。|

按 [Linux v2 扩展属性结构](https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/posix_acl_xattr.h#L21-L35)和[条目类型](https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/posix_acl.h#L25-L36)核对全部字节。普通组读、额外用户或组（含被掩码屏蔽的条目）、错误所有者、写入或执行权限异常、异常长度、链接、读取中变化、缺失或不可验证的 ACL 均不能通过例外。文件系统或沙箱无法提供所需证据时保持禁用。正文仍要求 16 至 4096 个无空格可打印 ASCII 字符，可有一个行尾。不要改组权限、复制正式凭据、放入环境变量或打印内容。

## 仅在一次性 Ubuntu 24.04 隔离副本复验

由运维使用空白测试机的 systemd 255 系统管理器，事先离线准备只读代码和有网关依赖的 Python 3.12 环境。目录须允许临时服务用户进入及读取，不要放在个人主目录或临时目录。下方路径按测试机调整。不要使用真实服务、身份库、地址或凭据。先以普通用户运行对照。

```sh
cd /opt/bian-test/checkout
PY=/opt/bian-test/venv/bin/python
"$PY" -s -B tests/check_loadcredential.py --private-control
"$PY" -s -B -m unittest discover -s tests -p 'test_bian_credentials.py'
```

在该空白测试机上以管理员运行以下一次性探针。临时单元名须未占用。[systemd-run](https://manpages.ubuntu.com/manpages/noble/man1/systemd-run.1.html)只运行启动检查，使用[系统单元凭据路径](https://manpages.ubuntu.com/manpages/noble/man5/systemd.exec.5.html)。配置仅含回环地址，禁止 IP 套接字，不启动监听或调用模型。源文件中的固定字符串是公开测试值。

```sh
(
  set -eu
  umask 077
  REPO=/opt/bian-test/checkout
  PY=/opt/bian-test/venv/bin/python
  work=$(mktemp -d /run/bian-probe.XXXXXX)
  trap 'rm -f "$work/input"; rmdir "$work"' EXIT
  printf '%s\n' 'bian-disposable-probe-only-00000001' > "$work/input"
  systemd-run --system --wait --collect --pipe \
    --unit=bian-credential-synthetic.service \
    --property=DynamicUser=yes --property=UMask=0077 \
    --property=PrivateNetwork=yes --property=PrivateTmp=yes \
    --property=RestrictAddressFamilies=AF_UNIX \
    --property=ProtectSystem=strict --property=NoNewPrivileges=yes \
    --property="LoadCredential=BIAN_AG_KEY:$work/input" \
    "$PY" -s -B "$REPO/tests/check_loadcredential.py" --systemd
)
```

仅当退出码为 0 且出现 `PASS synthetic startup check native service-UID ACL`，才计为原生 ACL 通过。探针要求非 root、指定临时单元、root:root `0440`、读取值匹配和独立 `bian_runtime.py --check` 成功。私有文件回退不算通过。只回报版本、退出码与固定结果。失败保留本地模式，排查挂载、UID、ACL 能力和沙箱限制，勿输出凭据或改宽权限。临时单元随退出回收，源文件随子 shell 退出删除。

## 开发机证据与回退

- macOS arm64 通过私有文件子进程对照。原生探针在非 Linux 上按预期拒绝。8 个凭据用例在真实临时文件和描述符上模拟 Linux 所有者、UID、权限和 ACL 字节，覆盖错误、变更、换路径与读取顺序。启动单测禁止 DNS 和网络，另用真实进程验证普通组读拒绝且无凭据输出。没有运行 Linux 内核 ACL、systemd 原生挂载、真实 AG 或目标机。
- `python -m unittest discover -s tests -p 'test_bian_*.py'` 通过 484 项。启动后把私有文件改成普通组读，请求失败且上游零调用，显式本地仍可用。授权、撤销、限额、去重、取消和迟到隔离均回归。
- [浏览器复跑方法](RELAY.md#不使用真实-ag-的回归)和[脱敏结果](evidence/models/relay.jsonl)覆盖桌面与手机视口。两端旧码保存和恢复便签、待办成功，模拟保存失败后换码，旧会话与旧码登录均为 401，未保存项被清空。新码默认本地、恢复不可用，新保存另占槽且旧密文未变。两端各调真实本机 Qwen 两次，回环替身分别 12 和 13 次，预算一一对应，页面错误与合成标记泄漏均为零。
- 重新离线制作、验证和空目录安装 gateway 与 hub 测试包。`tests/software_offline.py --mixed` 的 15 组检查通过，含 C# 客户端、本地加密保存、显式接续和独立撤销。仅用合成身份和回环服务，未连接设备或测试 Windows 图形界面。
- 回退先关闭 `[ag]` 的 `enabled`，保留原本地配置、当前授权、用量与去重库。需要代码回退时取 `git worktree add --detach ../pre-credential 8f749b73409af99747cd71426897ff20c0dfc87b`，同版网关与网页以本地模式复验。该版仍拒绝上述原生 `0440`，不能据此重新开启联网。关闭配置不等于永久撤权，重新启用前须核对现有授权并重新取得许可。需要撤权时遵循上方数据保护步骤，不重放结果未知的请求。
