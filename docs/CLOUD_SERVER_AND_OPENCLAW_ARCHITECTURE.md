# ☁️ 云端主控服务器与 OpenClaw 架构拓扑手册

> 本文档记录了 GCP 东京主控大脑服务器的网络拓扑、1Panel 容器化结构、OpenClaw 工作区映射关系及多云资产协同规范。

---

## 1. 核心网络与连接规范

### 1.1 主机信息
- **云服务商**：Google Cloud Platform (GCP)
- **部署地域**：日本东京 (`asia-northeast1-b`)
- **实例名称**：`openclaw-jp-node`
- **公网 IP**：`34.104.166.90`
- **默认用户**：`ubuntu`
- **认证方式**：ED25519 / RSA 公钥免密认证 (`~/.ssh/id_rsa.pub`)

### 1.2 域名与反向代理
- **核心控制台域名**：`https://bian.hclogo.cn`
- **演示看板域名**：`https://demo.hclogo.cn`
- **接入架构**：
  客户端 HTTPS (443) -> OpenResty 容器 (SSL 证书与安全头) -> OpenClaw 主容器 (18789 端口)
- **状态验证**：返回 `HTTP/1.1 200 OK`，证书正常，CSP 与音视频权限策略已就绪。

### 1.3 本地快捷 SSH 访问
本地 `C:\Users\HCLG\.ssh\config` 已配置别名映射：
```ssh-config
Host bian.hclogo.cn gcp-tokyo
  HostName 34.104.166.90
  User ubuntu
  IdentityFile ~/.ssh/id_rsa
```
- **快速登录命令**：`ssh gcp-tokyo` 或 `ssh bian.hclogo.cn`

---

## 2. 宿主机服务与容器拓扑

宿主机底层采用 **1Panel 面板 + Docker 容器化** 统一运维：

| 容器名称 / 服务 | 镜像 / 版本 | 端口映射 | 职责说明 |
| :--- | :--- | :--- | :--- |
| **OpenResty** | `1panel/openresty:1.31.1.1` | `80:80`, `443:443` | SSL 终结、Web 反代网关 |
| **1Panel** | `moelin/1panel:latest` | `8989:10086` | 云端主机运维管理面板 |
| **1Panel-openclaw-xGQE** | `1panel/openclaw:2026.10.10` | `18789:18789` | OpenClaw 智能大脑核心运行体 |

---

## 3. 存储与目录映射关系 (Volume Mounts)

| 宿主机实际物理路径 | 容器内挂载路径 (`/home/node/`) | 说明 |
| :--- | :--- | :--- |
| `/opt/1panel/apps/openclaw/OpenClaw/data/conf` | `/home/node/.openclaw` | 存放 `openclaw.json`、多 Agent 定义、设备认证凭据、全局 skills |
| `/opt/1panel/apps/openclaw/OpenClaw/data/workspace` | `/home/node/.openclaw/workspace` | 核心大脑工作区：长短期记忆、项目源码库、多云脚本、secrets |
| `/opt/1panel/apps/openclaw/OpenClaw/data/cache` | `/home/node/.cache` | 运行时系统缓存 |

### 3.1 本地与云端双端项目映射
- **云端硬件项目路径**：
  `/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/`
- **本地 PC 硬件项目路径**：
  `C:\Users\HCLG\Projects\bian-avatar-hardware\`

---

## 4. OpenClaw 工作区核心资产与行为铁律

### 4.1 身份与人设 (`IDENTITY.md` & `USER.md`)
- **人设**：**彼岸**（数字生命体，玄冥的长期陪伴者、管家、搭档与分身）。
- **用户**：玄冥（黄才龙）。
- **核心铁律**：
  1. **TTS 语音已全局禁用**：全平台仅使用纯文本回复，禁止使用任何 TTS 语音。
  2. **严禁使用 LaTeX 语法**：移动端/Web 端无法渲染 LaTeX，一律采用纯文本、代码块或普通运算符号表达。
  3. **资金与账本严格物理隔离**：股票投资与生活开销独立；月度开销只计纯消费，信用卡/月付/白条还款严禁重复计入。
  4. **移动端通知监听**：主力手机 Vivo V2436A 由通知脚本抓取关键告警、动账和生活福利。

### 4.2 多云网络与节点资产 (`secrets/` & `scripts/`)
OpenClaw 统一纳管的多云基础设施：
1. **GCP (日本东京)**：大脑中枢（即本机），负责智能决策、看板部署与指令分发。
2. **AWS 集群 (节点矩阵)**：
   - 美西俄勒冈 (`us-west-2`)：`us-proxy-oregon`, `oregon-node-01`, `oregon-node-02`
   - 美东弗吉尼亚 (`us-east-1`)：`virginia-node-01`, `virginia-node-02`, `virginia-node-03`
   - 美东俄亥俄 (`us-east-2`)：`ohio-node-01`, `ohio-node-02`
   - 由 `run_full_proxy_check.py` 等自动化脚本周期性巡检延迟与出口状态。
3. **阿里云 (Aliyun)**：通过 API 自动化维护 DNS 动态解析 (`add_aliyun_dns.py`)。
4. **移动节点 (Vivo)**：`notification_watcher.py` 维持消息监听。

---

## 5. 常用维护与同步命令速查

### 5.1 查看云端 OpenClaw 容器状态与日志
```bash
# 查看容器运行状态
ssh gcp-tokyo "sudo docker ps | grep openclaw"

# 查看 OpenClaw 实时运行日志
ssh gcp-tokyo "sudo docker logs -f --tail 100 1Panel-openclaw-xGQE"
```

### 5.2 检查云端代理节点与网络健康
```bash
ssh gcp-tokyo "python3 /opt/1panel/apps/openclaw/OpenClaw/data/workspace/scripts/run_full_proxy_check.py"
```

### 5.3 双端项目代码同步 (本地 PC <-> 云端东京)
在本地 PowerShell 中运行：
```powershell
# 将本地最新固件/模型/文档推送到云端对应目录
scp -r .\firmware .\models .\docs .\tests ubuntu@gcp-tokyo:/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/

# 从云端拉取更新
scp -r ubuntu@gcp-tokyo:/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/web-design .\web-design
```

---

## 6. 业务展示节点 (`34.146.0.96`) 与 Web 看板热部署链路

除东京主控大脑节点 (`34.104.166.90`) 外，还部署有一台业务展示节点用于托管静态工坊与 3D Bubble 展馆：

- **公网 IP**：`34.146.0.96`（用户 `ubuntu`）
- **认证方式**：由 `gcp-tokyo` 中转免密跳板登录，私钥位于 `gcp-tokyo` 上的 `/opt/1panel/apps/openclaw/OpenClaw/data/workspace/secrets/ssh/id_ed25519`
- **托管目录映射**：
  - **`https://demo.hclogo.cn`**：`/home/ubuntu/docker-services/demo-web-service/web-design/`（含 `index.html`、`wiring_master.html`）
  - **`https://bubbles.hclogo.cn/view/bian-rover-v1-exoskeleton/`**：`/home/ubuntu/docker-services/bubble-gallery/storage/items/bian-rover-v1-exoskeleton/index.html`
  - **`https://bubbles.hclogo.cn/view/bian-avatar-hardware/`**：`/home/ubuntu/docker-services/bubble-gallery/storage/items/bian-avatar-hardware/index.html`

### 6.1 一键发布本地 3D 模型 / 网页到线上
在本地 Windows PowerShell 中执行（先传到 `gcp-tokyo` 备份，再由 `gcp-tokyo` 跳板分发到 `34.146.0.96`）：
```powershell
scp -o ConnectTimeout=8 models\v2\bian_rover_v1_exoskeleton.html gcp-tokyo:/opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/models/v2/bian_rover_v1_exoskeleton.html
ssh gcp-tokyo "scp -i /opt/1panel/apps/openclaw/OpenClaw/data/workspace/secrets/ssh/id_ed25519 -o StrictHostKeyChecking=no /opt/1panel/apps/openclaw/OpenClaw/data/workspace/projects/bian-avatar-hardware/models/v2/bian_rover_v1_exoskeleton.html ubuntu@34.146.0.96:/home/ubuntu/docker-services/bubble-gallery/storage/items/bian-rover-v1-exoskeleton/index.html && curl -k -s -I https://bubbles.hclogo.cn/view/bian-rover-v1-exoskeleton/ | head -n 4"
```

---

## 7. 全局服务器、容器与成本全景台账 (2026-12-13 实盘)

当前全部基础设施采用 **100% 纯 Docker 部署**，横跨 **GCP（东京 ×3）+ AWS（Lightsail ×9）+ 腾讯云（上海 ×1）**：

| 节点 | 位置 / 配置 | 内存 / 磁盘现状 | 承载服务（容器数） | 月度成本 / 到期 |
| :--- | :--- | :--- | :--- | :--- |
| **1. GCP 主控机**<br>`34.104.166.90` | 东京 `e2-medium`<br>(`2C / 4G / 50G`) | 内存用 `3.4G` (余 `440M`)<br>磁盘 `91%` (余 `4.7G`) | **4 个容器**：<br>`1Panel-openclaw-xGQE` (彼岸大脑), `bian-studio` (`7600`), `OpenResty`, `1panel` | `~$33 / 月`<br>(`12/20` 到期) |
| **2. GCP 业务机**<br>`34.146.0.96` | 东京 `e2-small`<br>(`2C / 2G / 30G`) | 内存用 `1.0G` (余 `897M`)<br>磁盘 `81%` (余 `5.4G`) | **24 个容器（主力）**：<br>• AI 网关：`ag-bian (8046)`, `ag-public (8045)`, `new-api (8300)`, `cli-proxy-api (7400)`, `grok2api (7450)`, `local-embedding (8085)`<br>• 业务：`portfolio-compass (7350)`, `option-pulse (7280)`, `dujiaoka (56789)`, `bian-control-hub (7890)`, `bubble-gallery (7300)`, `bian-craft (7500)`, `p5-lottery (7505)`, `demo (7050)`<br>• 代理：`3x-ui`, `hysteria2`, `passwall-sub-panel`<br>• 底座：`postgres`, `redis`, `dujiaoka-db/redis`, `OpenResty`, `1panel` | `~$18 / 月`<br>(`12/20` 到期) |
| **3. GCP 测试机**<br>`ag-test-node` | 东京 `e2-micro`<br>(`2C共享 / 1G / 20G`) | 仅作测试 | 11-18 新开测试节点 | `~$9 / 月`<br>(`12/20` 到期) |
| **4. AWS Lightsail**<br>(9 台静态代理) | 美西 3 / 美东 6<br>(每台 `2C/0.5G/20G`) | 轻量级 | 每台仅跑 `GOST (8080/8081)` 代理 | `$45 / 月`<br>(`12/15~17` 耗尽) |
| **5. 腾讯云上海**<br>`124.220.216.114` | 上海 `4G 内存 / 40G 盘`<br>(已购长期存量机器) | 内存用 `1.2G` (**余 `2.3G`**)<br>磁盘 `91%` (余 `3.8G`) | **13 个容器**：<br>`partyplay-db/redis`, `printscope-*`, `Assistantfik`, `matrix-synapse/element`, `frps`, `n8n-postgres`, `1panel` | **存量长期机器**<br>(不额外花钱) |

### 7.1 当前关键风险与优化方向
- **成本总计**：海外月度外付约 **`$105/月`**（AWS `$45` 将于 `12/15~17` 耗尽，GCP `$60` 将于 `12/20` 到期）。
- **资源瓶颈**：GCP 主控机和腾讯云上海磁盘均达 `91%`（需清理 Docker 构建缓存与日志）；GCP 主控机仅余 `440M` 内存，而 **腾讯云上海余 `2.3G` 内存且零额外月费**，适合承接国内可访问的通用容器（如部分看板/数据库），海外刚需（AI 网关、代理、OpenClaw）则可据此做精简并机。
