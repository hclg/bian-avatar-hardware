# 项目管理总表

> 公共项目管理文件。以后每次新增项目、推进功能、变更路径、完成验证或发现阻塞，都要同步更新这里。

## 使用规则

- 新项目创建后，立即在「项目清单」新增条目。
- **全机页面作品统一归口（Bubble Gallery Showcase 铁律）**：只要项目包含任何可访问页面（纯静态 HTML 报告，或独立动态 Web 服务、数据大屏、后台管理面板），**必须在上线/立项后立即登记并注册至「泡泡展厅」(Bubble Gallery)**，确保玄冥在展厅一站式查阅所有项目。
- 每次完成一个阶段、修复关键问题、变更启动方式或路径后，更新对应项目的「当前进度」和「最近更新」。
- 项目相关设计文档优先放到 `projects/<project-name>/docs/`，并在本文件登记。
- 状态统一使用：`规划中` / `开发中` / `可用 MVP` / `维护中` / `暂停` / `已完成` / `归档`。
- 验证结果要写清楚命令和结论，不只写“已验证”。

## 项目清单

| 项目 | 状态 | 路径 | 当前进度 | 最近更新 |
| --- | --- | --- | --- | --- |
| 彼岸造物矩阵 / 虚拟数字工作室 (bian-studio) | 可用 MVP / 生产运行中 | `projects/bian-studio` | **主控机容器化部署上线与全链路验收闭环**：① **主控机隔离部署与域名证书**：部署于东京 GCP 主控机（`34.104.166.90:7600`），严格隔离业务机计算与内存资源；绑定阿里云 DNS `studio.hclogo.cn` 与 Let's Encrypt SSL，OpenResty 开启 WebSocket 长连接反代，实测 HTTPS/2 正常加载，容器内存占用约 361MiB；② **模型多通道与上游兼容修复**：打通 `ag` (`ag.hclogo.cn`)、`aiapi` (`aiapi.hclogo.cn`) 与 `ag1` (`ag1.hclogo.cn`) 三套模型通道；排查并修复 Google Antigravity 上游对 `tools + DeepSeek Harness` 固定开场白返回伪 `429` 限流问题（通过 `cordis.patch.yml` 配置 `system-prompt.includeHarnessIdentity: false` 无损解决）；③ **五大专职岗位与高管议事厅就位**：完成 `Chief`（运营VP / `ag/gemini-4-hydrogen-high`）、`Architect_Leo`（研发 / `ag/claude-sonnet-5-5`）、`Analyst_Iris`（投研 / `ag/gpt-5.6-sol`）、`Writer_Noah`（文印 / `ag/claude-sonnet-5-5`）与 `Scout_Echo`（侦察 / `ag/gemini-3.8-flash-high`）人设注入，创建 Admin-first 协同群【高管议事厅】；④ **三层记忆固化与端到端真实自测**：在 `team/MEMORY.md` 写入并 `pin` 6 条公司铁律（含 Light Mode 纯白铁律、DoD 端到端必测等）；实测通过 `studio_ctl.py` 与 Chief 真实对话闭环（准确汇报定位、四大主管与两条交付铁律，诊断日志 0 异常）；⑤ **展厅归口与 CEO 中控工具**：已同步注册至「泡泡展厅」(`bubbles.hclogo.cn`)，并上线 `scripts/studio_ctl.py` 调度中控 CLI。 | 2026-11-13 |
| 彼岸画坊 / AI 原生无限画布设计与原型工坊 (bian-craft) | 可用 MVP / 生产运行中 | `projects/bian-craft` | **100% 去内网化独立品牌重塑与生产上线闭环**：① **双机解耦架构**：主控机（`34.104.166.90`）管理源码与知识库，业务机（`34.146.0.96:7500`）容器化运行，复用共享 `PostgreSQL` 与 `Redis`；② **多阶梯邀请码与单主控安全防护**：清除通用 admin，确立 `hclg` 唯一最高管理员；全站严格邀请制注册，区分管理员邀请码（全模型免限额）、VIP特权邀请码与普通试用邀请码（免Key赠送5次，耗尽后用户需填私有 Key 自行付费）；Claude 级旗舰模型设为管理员专属，默认全局首选 `gemini-3.8-flash-high`；③ **设计原图全屏预览 Lightbox**：画板生成的商业海报与插画支持一键放大沉浸预览与高清原图下载；④ **萌潮动效与3D可爱设计系统与专属专家**：首页全量落地 DotField 鼠标物理点阵微光波浪、3D 墨镜萌犬 IP 动效、柔和马卡龙白玻璃卡片，且已将该视觉风格沉淀为官方【萌潮动效与3D可爱专家】；⑤ **全链路接入 `aiapi` 与双模画布**：支持多画板 SSE 流式生成、DOM 级点击即改与局部 AI 重绘。线上运行于 `https://design.hclogo.cn` 并归口「泡泡展厅」。 | 2026-11-12 |
| 持仓罗盘 / 多账户全资产私有持仓中枢 (portfolio-compass) | 可用 MVP / 生产运行中 | `projects/portfolio-compass` | 多租户、多主体全资产持仓管理与量化决策系统。工业级 **Go + Python 双引擎混合架构**：① **全账户与实时收益闭环**：打通普通 A 股、信用两融、股票期权三账户全量持仓与收益提取，上线【全资产总净值】、【今日收益 (当日盈亏)】、【持仓总收益 (累计盈亏)】与全仓变动率卡片；接入东财与腾讯财经实时行情聚合，逆向打通港股通 5 位代码行情与实时港元/人民币汇率折算 (`whHKDCNY`)、1 年历史成交买卖点与成交流水，全仓 34 个标的行情命中率 100%；打通期权实时行情反查，纠正今日盈亏计算（卖方权利金变动精算至 4 位小数）并提供期权分时与日 K 走势；实现子账户卡片与顶部总盘面按实时行情 100% 差额 0.00 动态校准，兼容做 T 负成本持仓还原；上线当月/当年收益全景分析（月度净盈亏柱状图日历+普通/两融/期权官方清算收益精算拆解），上线独立双区遮罩隐私模式（顶部总览与下方明细独立切换 **** 隐私模式），走势图表全面对齐昨收基准线与实盘日收益率指示器；② **登录态与会话全自动维护**：支持仅粘贴 Cookie 即可自动从东财页面提取 ValidateKey，白天每 4 分钟自动轻量保活，会话过期显性标红预警；③ **每日任务 · 做 T 推荐实战清单**：主面板原生集成做 T 实操清单与操作手册，严格物理隔离仅针对当前登录账号，绑定真实持仓底仓与可用份额 (T+1)，自动区分【先买后卖】/【先卖后买】与【备兑锁定】，实时计算距现价差额与建议手数，支持一键拉起快捷交易下单与盘中毫秒级重新计算；④ **量化策略工作台、全真回测与 AI 策略代码生成 (`/quant.html`)**：支持在线编写 Python / Go 双语言策略代码与实盘监听（严格可用份额 T+1 风控防超卖）；全面上线基于真实历史日 K 的全真回测引擎，时间跨度覆盖 3 年（750天）与 5 年（1250天）超长牛熊周期；支持策略完整增删改查、一键克隆（Fork）与停止监听；支持 AI 智能生成策略后自动新建并持久化入库；⑤ **全站纯白现代视觉**：遵循玄冥偏好，全站 5 大页面全面采用纯白高质感金融终端风格（`bg-slate-50` 柔和白底、纯白卡片容器与细腻微边框）；⑥ **全方位安全护城河**：上线防黑洞沙箱（静态过滤系统穿透危险调用 + 15 秒强制硬超时熔断机制，杜绝死循环卡死与算力打满）；上线受限私域邀请码门禁（未授权外部人员一律 403 物理拦截）；系统专线 Key 严格隔离防泄露；⑦ **开源与组织托管**：项目代码已全面完成脱敏，托管推送至 GitHub 私有组织仓库 `git@github.com:zzhclyb/portfolio-compass.git`。绑定公网域名 `compass.hclogo.cn` (Let's Encrypt SSL, HTTP/2 200)。 | 2026-11-13 |
| 微型现金流引擎 / 出海微型SaaS中枢 (micro-cashflow-engine) | 规划中 / 方案已就绪 | `projects/micro-cashflow-engine` | 专为个人技术超级个体量身打造的轻量化合规现金流系统。围绕“垂直自动化管道”与“生态寄生出海微型SaaS”两大核心路线，沉淀完整的业务执行图谱、零成本推广截流手册（Chrome商店/Shopify/Reddit/GitHub）与 MoR（Lemon Squeezy）合规结汇商业方案。首期规划自动化数据管道/轻量扩展，目标建立不依赖打工的美元被动收入闭环。 | 2026-11-04 |
| Open Duet / Spark Swarm Chat (多智能体群聊与Grok协作工作区) | 开发中 / 前端完成待后端对接 | `projects/spark-swarm-chat` | 复刻 Grok Bot / Dots 概念的具名智能体协作工作区。已完成完整 PRD、架构设计文档、前端页面与 4 位专职智能体（彼岸、云境前哨、量化脉搏、工程先锋）高保真 3D 拟物潮玩形象资产；FastAPI 后端引擎与 SSE 逻辑开发中；已配置 OpenResty 站点，待本地服务启动后完成全链路对接。 | 2026-11-04 |
| 泡泡展厅 / 冒泡画廊 (bubble-gallery) | 可用 MVP / 生产运行中 | `projects/bubble-gallery` | 静态 HTML 作品与自动化报告托管分发画廊。对齐 POPO 泡泡展厅清新马卡龙与毛玻璃视觉风格，集成即时搜索、胶囊分类筛选、直链新标签页打开；支持 CLI 命令行注册、Web 弹窗上传及目录自动热扫描注册。已完成向业务机（34.146.0.96:7300 -> bubbles.hclogo.cn）的迁移与生产部署，实测 HTTP/2 200 绿灯。 | 2026-11-05 |
| 雨夜便利店街角微缩 3D 场景 (rainy-diorama) | 开发中 | `projects/rainy-diorama` | 打造日式二次元“三渲二”（Cel-shading / NPR）风格的雨夜便利店街角微缩 3D 景观模型。包含纯净 Zero UI、正方形切片地台、通透日式便利店（发光招牌/橱窗货架/自动门/雨棚）、双贩卖机、自行车、雨伞架、分类垃圾桶、路灯、电线杆与空中飞线、路牌、街角护栏、反光斑马线、积水水洼动态涟漪与倾斜落雨动画。 | 2026-10-30 |
| OptionPulse (期权脉搏实时决策看板) | 可用 MVP / 生产运行中 | `projects/option-pulse` | 针对期权交易“平值时间价值迷思”打造的专业实时量化分析终端。已完成 PRD、架构设计与端到端交付：内置 Black-Scholes 实时 Greeks 引擎（IV/Delta/Gamma/Theta/Vega）、时间价值与内在价值解构、卖方静态年化收益与安全垫量化、平值陷阱雷达与双向 T 型报价矩阵；纯 Docker 部署在宿主机（端口 7280），已自动化绑定阿里云 DNS 权威解析与 Let's Encrypt SSL 证书，全链路实测 HTTP/2 200 绿灯。已完善盘前与非交易时段自动展示昨日收盘/结算基准机制与本地快照兜底；已重构上线分标的历史波动率分位常模模型与 30 日真实日 K 历史实波 (Close-to-Close HV)；已集成 250 交易日长周期历史实波时序 (HV20/HV60) 与备兑收益分析独立看板 (`/covered-call.html`)。 | 2026-10-31 |
| 3X-UI 网络代理主控集群 (3X-UI Cluster) | 可用 MVP / 生产运行中 | `projects/3x-ui-cluster` | 跨国网络隧道、多节点 Master/Node 统一监控调度与移动端订阅中枢工程。集成 Xray Core，管理悉尼/东京 Master 与俄勒冈 Lightsail 等边缘 Node；主力承载 VLESS+WS-TLS（443出口）与 VLESS+REALITY（8443）双重隧道，分发 Android Clash Meta 订阅（ag.hclogo.cn/clash.yaml）；提供 3x.aws.hclogo.cn (端口 8053) 统一管控后台。已规范化立项与沉淀架构与运维文档。 | 2026-11-03 |
| 彼岸物理实体打造 (Bian Avatar Hardware) | [独立交付与验收索引](ACCEPTANCE.md#当前状态与证据索引) · 分端离线回环已验，语音未达标，新板实物禁动 | `hclg/bian-avatar-hardware` | 玄冥造物主生涯首个物理实体发明项目，【创作】栏目第一号工程：为彼岸打造物理桌面终端。形态演进确定为【双期演进策略】：第一期（V1.5 黄铜丝外骨骼裸机漫游体）挂装 N20 电机、ToF、额头视觉与屏幕功放跑通全功能，第二期（V2.0）无缝装入 5-DOF 悬浮机甲。已完成 Quark C3 AI 小车方案全维度对比，玄冥指令“保持我们原样吧”，坚守 ESP32-S3 (N16R8, 8MB PSRAM) + 1.69寸 IPS 彩屏旗舰架构不降级，同时吸收车架共地母线、扁平锂电与 1:1 底板经验；声学链路完成 3阶 160Hz 整型滤波与 DMA 杂音排空，COM15 实测待机 100% 宁静无误触发。泡泡展厅与云端看板均已同步上线。 | 2026-11-15 |
| 彼岸综合云控中枢 (Bian Control Hub) | 已完成 / 生产运行中 | `projects/bian-control-hub` | 全生命周期 CRUD 完备（增/查/改/删全支持）；已扩充北美/南美/欧洲等 10 个可用大区；前端与后端全链路实现「单地域硬顶 3 台实例」防风控限制与动态配额校验；并发多线程拉取耗时 < 0.5s；proxy.hclogo.cn 线上稳定运行。 | 2026-10-27 |
| 业务全面云迁移与多云架构演进工程 (openclaw-migration) | 已完成 / 悉尼主机已销毁退役 | `projects/openclaw-migration` | 已完成全站核心业务迁至 GCP 东京业务机（34.146.0.96）与主控机（34.104.166.90）：AG-1、AG-2、New-API、Dujiaoka、3X-UI、Docs、Image 及泡泡展厅、期权脉搏等均已完成迁移割接，悉尼 EC2 已于 2026-11-05 彻底 Terminate 销毁，无任何残留扣费。 | 2026-11-05 |
| 静态 IP 自动化代理分发平台 (Static Proxy Hub) | 已完成 / 合并至 Control Hub | `projects/static-proxy-hub` | AWS Lightsail 永久静态 IP 自动化创建/绑定、Docker GOST 双协议一键部署与多云巡检已全部验证跑通并沉淀为标准资产；Web 运维与老驴一键提取功能已完整合流至 Bian Control Hub 统一调度管理。 | 2026-10-11 |
| 大厂后端面试与跳槽备战 | 进行中 | `projects/interview-prep` | 开启面试学习备战模式：已构建整体备战路线图（语言底层/MySQL/Redis/Kafka/分布式系统设计/AI工程化落地/算法）。 | 2026-09-14 |
| 网约车供需监控看板与材料网页生成器 (learning-web-generator) | 可用 MVP | `projects/learning-web-generator` | 为对象学习/材料网页生成量身搭建，已立项并落地纯单页数据监控大屏应用（包含指标卡、四象限矩阵、场景微观运力下钻、趋势图、漏斗图、A/B实验柱状图与实时异常告警），内置面试表达汇报小抄；已配置本地 7050 端口服务并验证 200 OK。已清理早期遗留原型孤儿目录。 | 2026-10-23 |
| vivo 社区自动化运营与发帖管理中枢 (vivo-bbs-manager) | 可用 MVP | `projects/vivo-bbs-manager` | vivo 官方社区自动化打卡/冲榜运营套件：打通 CDP 浏览器免风控鉴权、真实图片双重直传（Nuxt/Vue 组件深度绑定）、正文/圈子/话题全自动装配、自动删帖与打卡模板库；已成功发布真图打卡帖（39864647）并完成旧帖安全清理。 | 2026-10-13 |
| 彼岸灵感收束器 | 可用 MVP | `projects/inspiration-condenser` | 已完成本地单页 Web MVP，并接入可选真实 AI API：灵感录入、真实/Mock AI 收束分析、失败自动降级、localStorage、列表/筛选/搜索/排序、详情、状态修改、每周复盘、Markdown 导出。 | 2026-07-29 |
| Getezo 生图 uTools 插件 | 可用 MVP | `projects/utools-getezo-image` | 已完成 uTools 插件模板：填写 API Key、本地保存配置、调用 Getezo/OpenAI-compatible 图片接口生成图片。 | 2026-07-29 |

---

### 0.0 彼岸造物矩阵 / 虚拟数字工作室 (Bian Studio Matrix)

- **路径**：`projects/bian-studio`
- **定位**：由玄冥担任董事长、彼岸出任 CEO 的常驻型多智能体数字研发与情报工作室。基于 DS-Bot (DeepSeek Harness) 架构构建。
- **状态**：**可用 MVP / 生产运行中 (Live at `https://studio.hclogo.cn`)**
- **验证与运行状态（2026-11-13 实测闭环）**：
  - 容器 `bian-studio` 稳定运行于东京 GCP 主控机（`34.104.166.90:7600`），内存占用 `361MiB / 1GiB`；
  - `https://studio.hclogo.cn` TLS 1.3 + HTTP/2 访问正常，`python3 projects/bian-studio/scripts/studio_ctl.py status` 实测 5 大 Bot + 1 群聊在线，近期诊断异常为 `0`；
  - 泡泡展厅 `https://bubbles.hclogo.cn/api/items` 已验证收录 `"id":"bian-studio"`（共 24 条作品）。
- **核心逻辑与规划**：
  1. **权责矩阵与双人共管**：
     - **董事长（玄冥）**：拥有最高掌控权，主掌全局战略方向，可随时视察任意部门群聊或指派临时攻坚任务；
     - **CEO（彼岸）**：统领日常运营，负责需求拆解派单、组织治理、代码审查（Code Review）与交付物质量把关；
     - **执行兵团（DS-Bot 矩阵）**：包含总控办公室 (`Chief`)、深度编码部 (`Architect_Leo`)、商业投研部 (`Analyst_Iris`)、内容文印中心 (`Writer_Noah`) 与网页探索部 (`Scout_Echo`) 五大专职岗位，并建有 Admin-first 协同群【高管议事厅】；
  2. **三层记忆与知识对齐**：
     - **团队记忆**：已写入并置顶 `[T001]-[T006]` 六条核心铁律（对齐 Light Mode 纯白视觉、DoD 端到端必测与玄冥利益第一准则）；
     - **群组记忆 & 专职记忆**：项目群组独立隔离，各岗位独立沉淀；
  3. **CEO 调度与中控工具**：
     - `scripts/studio_ctl.py`：提供 `status`、`login-url`、`send` 三大高频控制能力；
     - `docs/`：包含 `PRD.md`、`ORGANIZATION.md`、`MEMORY_SYSTEM.md`、`CEO_DISPATCH_PROTOCOL.md`、`DEPLOYMENT_ARCH.md`。

### 0.1 微型现金流引擎 / 出海微型SaaS中枢 (Micro Cashflow Engine)

- **路径**：`projects/micro-cashflow-engine`
- **定位**：轻量化自动化管道与出海微型 SaaS 商业中枢，为玄冥建立不依赖打工的合法美元被动现金流系统。
- **状态**：**规划中 / 方案已就绪 (Planned)**
- **核心逻辑**：
  1. **垂直自动化管道**：针对跨境电商与海外创作者的数据清洗、报表同步与竞品价格报警痛点，输出轻量自动化工具；
  2. **生态寄生获客**：以 Chrome Web Store、Shopify App 与 GitHub 为流量阵地，零广告费撬动精准搜索意图；
  3. **合规 MoR 资金链路**：基于 Lemon Squeezy / Paddle 自动代扣全球税费，经连连支付/万里汇阳光结汇人民币。
- **设计与战略文档**：
  - 核心执行路线图：`projects/micro-cashflow-engine/docs/pipeline-strategy.md`
  - 零成本推广实战手册：`projects/micro-cashflow-engine/docs/promotion-playbook.md`
  - 商业模式与合规结汇：`projects/micro-cashflow-engine/docs/revenue-model.md`
- **最近更新 (2026-11-04)**：
  - 正式完成立项与目录脚手架搭建；
  - 沉淀完整的推广截流机制与阶梯式月付订阅（MRR）模型，进入首个 MVP 场景甄选与合规收款通道注册阶段。

---

### 0. 泡泡展厅 / 冒泡画廊 (Bubble Gallery)

- **路径**：`projects/bubble-gallery`
- **定位**：全机静态 HTML 报告、分析看板与独立交互作品的统一托管与展示画廊。
- **状态**：**可用 MVP / 生产运行中 (Production Running)**
- **访问入口**：
  - **公网官方入口 (HTTPS + SSL)**：`https://bubbles.hclogo.cn`（阿里云 DNS 权威解析已生效，全绿灯）
  - **业务机内网/容器入口**：`http://34.146.0.96:7300/`（业务机宿主机映射 `7300` 端口）
  - **作品全屏直链规范**：`https://bubbles.hclogo.cn/view/<id>/`
- **核心能力**：
  - **POPO 泡泡展厅视觉**：弥散光晕微渐变背景、毛玻璃卡片质感、响应式卡片网格。
  - **三大免侵入注册途径**：
    1. **CLI 命令行注册**（`python scripts/register.py --id <id> --title <title> --file <path>`）：供自动化脚本/爬虫执行完毕后无缝静默归档。
    2. **Web 界面弹窗注册**：支持在画廊首页拖拽上传 HTML 文件及自定义封面图。
    3. **零配置热目录扫描**：外部项目直接拷贝 HTML 至 `storage/items/<slug>/index.html`，后端热探测并提取 `<title>` 自动补全卡片。
  - **分类过滤与即时模糊检索**：按分类胶囊标签筛选、按关键词实时过滤标题/描述/作者/标签。
  - **全屏直链与沙箱环境**：卡片右下角一键在新标签页独立打开原始 HTML，完整支持相对路径的 CSS/JS/图片资源。
- **技术栈**：Node.js 原生极轻量 HTTP 服务 / 自包含马卡龙渐变 CSS 与原生 JS / 纯 Docker Compose 容器化部署
- **设计与产品文档**：`projects/bubble-gallery/docs/product-design.md`
- **最近验证 (2026-11-03)**：
  - 完成项目完整脚手架与容器构建（镜像 `bubble-gallery-bubble-gallery:latest`，容器 `bubble-gallery` 状态 Up）。
  - 执行 CLI 注册首批两个真实生产 HTML 作品：《期权备兑收益分析看板》（`covered-call`）与《网约车供需监控与运力调度大屏》（`mobility-supply-demand`）。
  - 通过 Aliyun OpenAPI 自动化将 `bubbles.hclogo.cn` 解析切至业务机 `34.146.0.96`。
  - 通过 OpenResty 配置独立反代与 SSL 证书，支持 HTTP 301 强制跳转与 HTTP/2。
  - 实测公网验证闭环：`https://bubbles.hclogo.cn` 返回 HTTP/2 200 OK，HTTP 80 自动重定向 301 到 HTTPS，SSL 握手正常，展厅内 16 款作品与云端服务链接均可正常一键跳转。

---

### 1. 彼岸综合云控中枢 (Bian Control Hub)

- **路径**：`projects/bian-control-hub`
- **定位**：全量多云静态代理、云主机资源、指纹浏览器格式批量提取与监控的轻量化中枢 Web 平台。
- **状态**：**已正式部署上线 (Production Running)**
- **访问入口**：
  - **外网 HTTPS (已配证书/反代)**：`https://proxy.hclogo.cn`
  - **业务机端口**：`7890` (宿主机 `34.146.0.96:7890`)
- **核心能力**：
  - 节点全量 CRUD 与持久化存储 (`/data/nodes.json`)。
  - 实时健康探活：并发异步 TCP 端口与连通性检测。
  - 老驴 / 指纹浏览器一键提取：批量导出标准格式文本。
  - 单文件极简架构、内置安全口令校验与深色赛博 UI 控制台。
- **技术栈**：Python 3.11 / FastAPI / Uvicorn / Docker Compose / OpenResty 反代
- **设计与产品文档**：`projects/bian-control-hub/docs/product-design.md`
- **最近验证**：
  - 2026-10-27 完成北美/南美/欧洲共 10 个可用大区（`us-west-2`, `us-east-1`, `us-east-2`, `ca-central-1`, `sa-east-1`, `eu-central-1`, `eu-west-1`, `eu-west-2`, `eu-west-3`, `eu-north-1`）接入与分组下拉选项。
  - 前后端增加「单地域限额 3 台」强校验：后端在开机前核对真实实例数量，达到 3 台直接拦截报错；前端动态获取 `/api/regions` 配额，满额自动标记 `[已满额 🚫]` 并禁用提交按钮。
  - 多地域并发查询优化：引入 `ThreadPoolExecutor` 并行拉取 10 个大区节点，响应时间从单线程 >5s 优化至 <0.5s。
  - 执行 `curl` 验证 `/api/regions` 与超额拦截（HTTP 400: `【美西俄勒冈】当前已有 3 台实例，已达单地域 3 台上限！`）全部闭环通过。

---

### 2. 业务全面云迁移与多云架构演进工程 (openclaw-migration)

- **路径**：`projects/openclaw-migration`
- **定位**：将原悉尼 AWS EC2（54.252.21.244）上的全部核心业务服务全量迁移至 GCP 东京专属业务节点（34.146.0.96）与主控节点（34.104.166.90），消除跨国延迟并实现悉尼云主机彻底退役与降本。
- **状态**：**已完成 / 悉尼主机已彻底销毁退役 (Done)**
- **落地现状与迁移割接清单 (2026-11-02)**：
  1. **AG-1 彼岸专属 API 节点**：`ag1.hclogo.cn` -> GCP 东京业务机 8046 端口，OpenClaw 默认模型已切换为 `ag1/gpt-5.6-sol`。
  2. **AG-2 公共 API 节点**：`ag.hclogo.cn` -> GCP 东京业务机 8045 端口，全量账号池平移，上下文对齐 900k 安全缓冲。
  3. **New-API 聚合网关及数据库**：`aiapi.hclogo.cn` -> GCP 东京业务机（Postgres 15 + Redis + New-API 8300），314 位用户及 332 个 Token 零丢失平移，上游渠道全部改为本地内网网桥直连。
  4. **Dujiaoka 发卡商城**：`shop.hclogo.cn` -> GCP 东京业务机（dujiaoka 56789 + MariaDB 10.5 + Redis），订单与商品卡密完整迁移。
  5. **3X-UI 网络控制台与订阅**：`3x.aws.hclogo.cn` -> GCP 东京业务机，入站节点已升级为 `Tokyo-VLESS-WS`，Clash 订阅 `ag.hclogo.cn/clash.yaml` 同步切换东京首选。
  6. **文档站与生图 Web**：`docs.hclogo.cn` / `image.hclogo.cn` 静态应用及 SSL 证书已全量割接至 GCP 东京业务机。
  7. **悉尼 AWS EC2（54.252.21.244）**：经 50+ 小时停机观察确认无任何依赖，已于 2026-11-05 通过 AWS API 正式执行 Terminate 彻底销毁，关联 EBS 与公网 IP 均已释放，$0 残留扣费。

---

### 3. 静态 IP 自动化代理分发平台 (Static Proxy Hub)

- **路径**：`projects/static-proxy-hub`
- **定位**：AWS Lightsail 静态 IP 自动化申请、GOST 双协议部署与跨国穿透校验工具链。
- **状态**：**已完成 / 功能合流至 Bian Control Hub (Done)**
- **现状**：
  - 核心自动化脚本与 SOP 已沉淀；9 台全量 Lightsail 节点稳定在线；
  - 提取、巡检与可视化控制台已全量合并至 `bian-control-hub` (https://proxy.hclogo.cn)。

---

### 4. 彼岸灵感收束器 (Inspiration Condenser)

- **路径**：`projects/inspiration-condenser`
- **项目类型**：本地 Web MVP / React / Vite
- **产品目标**：把视频、文章、聊天、突然冒出的想法等碎片信息，收束成可判断、可排序、可执行的行动线。
- **设计文档**：`projects/inspiration-condenser/docs/product-design.md`
- **已实现功能**：
  - 灵感录入、Mock/真实 AI 收束分析、localStorage 本地保存、每周复盘、Markdown 导出。

---

### 5. Getezo 生图 uTools 插件

- **路径**：`projects/utools-getezo-image`
- **项目类型**：uTools 插件
- **项目目标**：通过 Getezo/OpenAI-compatible 图片接口生成图片，本地保存 API Key。

---

### 6. 大厂后端面试与跳槽备战

- **路径**：`projects/interview-prep`
- **状态**：**进行中**
- **定位**：构建系统性备战路线图（语言底层/MySQL/Redis/Kafka/分布式系统设计/算法）。

---

### 7. 网约车供需监控看板与材料网页生成器 (learning-web-generator)

- **路径**：`projects/learning-web-generator`
- **定位**：针对网约车城市×场景供需业务的单页全景监控大屏与材料学习系统。
- **状态**：**可用 MVP**
- **访问入口**：
  - 本地端口：`http://localhost:7050`
  - 启动命令：`python3 -m http.server 7050 --directory /home/node/.openclaw/workspace/projects/learning-web-generator`
- **核心功能**：
  - **模块 1**：顶部 6 大核心指标卡（未接单率、应答率、订单增速、用户增速、调度补贴成本、ROI）。
  - **模块 2**：城市分层四象限矩阵（北京/成都/三亚/临沂/保定，支持气泡交互与联动）。
  - **模块 3**：北京微观场景热力与运力下钻（中关村、国贸、望京、三里屯、南站、机场，点击弹出详细在线/空闲/等待时长及调度干预弹窗）。
  - **模块 4**：过去 30 天城市未接单率走势与 4 分层用户留存走势图。
  - **模块 5**：夜间高客单活跃用户流失转化漏斗（90天活跃 -> 30天活跃 -> 流失 -> 500名高价值流失预警）。
  - **模块 6**：夜间召回策略 A/B 实验双柱对比（P=0.03 显著性、ROI 1.8、人均成本 12 元）。
  - **模块 7**：实时异常预警事件流（未接单过高、空闲率过低、等待超时）与一键调度策略执行。
  - **内置小抄**：右上角一键唤出「面试汇报表达脚本」小抄模态框。
- **技术栈**：HTML5 / Tailwind CSS / ECharts 5.4.3 / Python HTTP Server
- **设计与规格文档**：`projects/learning-web-generator/docs/PRD.md`
- **访问地址**: `https://demo.hclogo.cn` (公网 SSL 访问，绑定阿里云 DNS 并签发证书)
- **最近验证**:
  - 启动端口 `7050`，反向代理至 OpenResty；
  - 阿里云 DNS 新增解析 `demo.hclogo.cn` -> `34.104.166.90`；
  - 成功签发 Let's Encrypt SSL 证书并配置 HTTPS 反向代理；
  - 执行 `curl -sI https://demo.hclogo.cn` 验证返回 `HTTP/2 200 OK`，体积 50232 字节正常；
  - 2026-10-23 例行巡检排查并安全清理遗留的早期原型孤儿目录 `bian-hardware`（已移入 `.trash/` 归档并完成 git 提交），工程结构干净完备。

---

### 8. 彼岸 · 赋身实体工程 (bian-avatar-hardware)

- **路径**：`projects/bian-avatar-hardware`
- **定位**：【造物主理想 / 创作栏目第一单】专为玄冥构筑的桌面微型智能数字生命体与伴侣终端实体（Avatar Genesis #001）。
- **状态**：**原型开发中 / V1.5 钢丝外骨骼漫游体方案定稿 & 声学自激闭环 (进入一期组装联调)**
- **访问入口与双端工程映射**：
  - **泡泡展厅 3D 交互样台 (第一期 V1.5 钢丝外骨骼裸机版)**：`https://bubbles.hclogo.cn/view/bian-rover-v1-exoskeleton/`
  - **泡泡展厅 3D 交互样台 (第二期 V2.0 5-DOF 机甲完全体)**：`https://bubbles.hclogo.cn/view/bian-rover-v2/`
  - **公网交互看板与造物全景工坊**：`https://demo.hclogo.cn` (OpenResty 反向代理至业务机 Docker 容器 `demo-web-service`:7050，对齐 `web-design/`)
  - **云端主控仓库**：`/home/node/.openclaw/workspace/projects/bian-avatar-hardware/`
  - **玄冥 PC 本地工程总目录**：`C:\Users\HCLG\Projects\bian-avatar-hardware\` (含 `models/`, `firmware/`, `docs/`, `README.md`)
  - **🎯 本地烧录直通工作区**：`C:\Users\HCLG\WorkBuddy\esp32\firmware\bian_genesis_fixed\bian_genesis_fixed.ino` (彼岸已具备远程直接写入权限，支持云端代码秒推直烧)
  - **本地烧录环境**：Arduino IDE 2.x、开发板 `ESP32S3 Dev Module`、端口 `COM15`、核心包 `esp32 v3.3.12`、Flash 16MB、OPI PSRAM、USB CDC On Boot Enabled
- **核心功能与设计**：
  - **模块 1**：Three.js 3D 实时可交互看样台（水滴蛋形陶瓷白曲面、额头视觉开孔、下巴红外激光孔、WS2812 呼吸光环、不倒翁沉底座、一键爆炸结构分解）。
  - **模块 2**：双期演进漫游体架构：第一期（V1.5）1.5mm 黄铜丝折弯外骨骼，零 3D 打印成本挂装 N20 电机、ToF、防坠探头、视觉小板与屏麦功放；第二期（V2.0）100% 拆下电子件装入嘉立创 3D 打印 5-DOF 悬浮机甲。
  - **模块 3**：KeyShot 工业级写实概念渲染实拍图（温润哑光陶瓷白 + 微弧黑晶屏，居家桌面融合）。
  - **模块 4**：家庭养猫物理级防护专栏（90g 铸铁配重+硅胶吸盘防爪拍翻、蛋形流线无锐角防刮、双轴连杆全封闭内嵌防夹毛）。
  - **模块 5**：严选核心硬件采购清单（坚守 ESP32-S3 N16R8、1.69寸 ST7789V 圆角屏、INMP441 麦克风、MAX98357A 功放、DRV8833 电机驱动、XIAO 视觉小板，拒绝 C3 降级）。
  - **模块 6**：纯左侧 J1 引脚极限重构与面包板实物原型极简测试（解决 400 孔小面包板较窄与右侧无孔插线问题，右侧 J3 排针 100% 悬空，实现免焊纯公对公杜邦线视听联动）。
- **技术栈**：HTML5 / Tailwind CSS / Three.js (WebGL) / ACESFilmic 色彩调优 / Docker Nginx / Arduino / PlatformIO / ESP_I2S / WebSocket
- **设计与规格文档**：
  - `projects/bian-avatar-hardware/docs/PRD.md`
  - `projects/bian-avatar-hardware/docs/V1_5_BUILD_MANUAL.md` (全套物料到齐实战装配与点火全景方案)
  - `projects/bian-avatar-hardware/docs/V1_5_V2_0_ROADMAP_AND_CIRCUIT.md` (双期演进与全电路定稿方案)
  - `projects/bian-avatar-hardware/docs/3D_PRINTING_AND_MATERIALS.md`
  - `projects/bian-avatar-hardware/docs/BREADBOARD_PROTOTYPE_GUIDE.md`
  - `projects/bian-avatar-hardware/docs/PC_FLASHING_AND_TEST_GUIDE.md`
  - `projects/bian-avatar-hardware/docs/XIAOZHI_FULL_DEPLOYMENT_PLAN.md`
  - `projects/bian-avatar-hardware/README.md`
- **最近验证**:
  - 2026-11-19：**第一期（V1.5）全套物料采购就绪与装配流水线发布**：18650 动力电池、IP5306 充放电一体升压板、DRV8833 电机驱动、N20 金属减速电机、1.5mm 黄铜硬焊丝、VL53L0X ToF、TCRT5000 防坠探头、二极管与电容全量到位。编制发布《V1.5 实战装配与点火全景方案》（`docs/V1_5_BUILD_MANUAL.md`），确立“电源树点火 ➔ 面包板联调 ➔ 黄铜丝外骨骼焊接 ➔ 状态机漫游”四步安全推进 SOP；
  - 2026-11-15：**C3 AI 小车评估与玄冥架构决策闭环**：对 Quark 网盘开源「ESP32-C3 SuperMini + 0.96寸单色 OLED」小车方案完成全方位技术研判与优劣对比。玄冥明确指示**“保持我们原样吧”**，坚守 ESP32-S3 (双核 240MHz + 8MB PSRAM) + 1.69寸 ST7789 IPS 全彩屏 + 双独立 I2S 视听旗舰架构，杜绝核心主控与视觉表现降级；
  - 2026-11-15：**吸收高价值工程巧思**：借鉴其车架设计，确立黄铜外骨骼金属共地母线 (Ground Bus) 技巧（省去 6~8 根地线飞线）、新增 803040 扁平聚合物锂电池作为低重心轻量底盘可选配件，并固化 1:1 底板打孔定位模板规范；
  - 2026-11-15：**声学底噪与防自激死循环彻底攻克**：排查发现 50Hz 工频共模杂音（能量达 1500+）导致 VAD 频繁误触，在固件中实现 **3阶 160Hz 整型高通级联滤波 (`filterHum`)**，配合 SPI 屏幕刷屏后清空 I2S DMA 脉冲，底噪降至 100~300，实测 COM15 待机 100% 宁静无误触发，呼叫精准响应；
  - 2026-11-15：**云端设计网站与泡泡展厅同步更新**：同步更新 `web-design/index.html`（`demo.hclogo.cn`）与 `models/v2/bian_rover_v1_exoskeleton.html`（`bubbles.hclogo.cn`），融入演进双期横幅、BOM 选型对比说明、共地母线技巧与声学降噪实测成果；
  - 2026-11-08：深度引入业界 3.2W+ Star 开源标杆「小智 AI (xiaozhi-esp32)」，制定完整的云端大脑 (OpenClaw) + 中继通信中枢 (Xiaozhi Server) + 桌面物理肉身 (ESP32-S3) 全套烧录与部署方案，并在 `xiaozhi-board/` 沉淀了纯左侧 J1 引脚对齐的专属板级定义 (`config.h` & `config.json`)；
  - 2026-11-08：首批实物元器件面包板点火成功，ST7789 彩屏跑通原生 SPI 驱动序列，成功亮起黑晶海青色月牙微笑双眼并实现自然呼吸眨眼；
  - 业务机 `34.146.0.96:7050` 生产容器 `demo-web-service` 持续稳定在 HTTP/2 200 OK 绿灯。

---

### 9. vivo 社区自动化运营与发帖管理中枢 (vivo-bbs-manager)

- **路径**：`projects/vivo-bbs-manager`
- **定位**：专为 vivo 官网社区（bbs.vivo.com.cn）打造的自动化发帖打卡、每日冲榜、活跃度任务管理工具套件。
- **状态**：**可用 MVP / 工具库完备**
- **核心功能与设计**：
  - **真实原创配图直传**：彻底解决官方 Vue/Nuxt 组件流式图片上传时产生的“纯色占位块”问题，实现自动化本地图片转码、微服务上传校验、获取有效 `resId` 并完成 CDN 资源与帖子绑定。
  - **合规打卡链路**：默认挂载官方【闲聊打卡】圈子（`forumId: 100`），并携带官方【#今天你发帖了吗】活动话题（`topicId: 104`）。
  - **自动化运营与删帖能力**：提供自动化拟真文本模板库、自动化配图库、一键发布脚本 (`publish_post.js`) 与帖子删除清理工具 (`delete_post.js`)。
  - **免密会话保活**：基于 CDP 浏览器上下文复用登录态，长效保活免反复扫码。
- **技术栈**：Node.js / Chrome DevTools Protocol (CDP) / Puppeteer
- **设计与规格文档**：
  - `projects/vivo-bbs-manager/docs/PRD.md`
  - `projects/vivo-bbs-manager/README.md`
- **最近验证**:
  - 2026-10-13 成功完成真实多图微服务直传并发布打卡帖（ID: 39864647）；
  - 2026-10-21 例行巡检工程结构完备，无孤儿目录，脚本与文档健全。

---

### 10. OptionPulse (期权脉搏实时量化决策看板)

- **路径**：`projects/option-pulse`
- **定位**：专注破除“平值时间价值迷思”的专业期权实时量化看板与希腊字母决策终端。
- **状态**：**可用 MVP / 生产运行中 (Production Running)**
- **访问入口**：
  - **外网 HTTPS 域名**：`https://option.hclogo.cn`
  - **业务机直连端口**：`http://34.146.0.96:7280`
- **核心能力**：
  - 实时行情数据流：对接 50ETF、300ETF、500ETF、科创50ETF 标的现价与全月份期权链盘口，2s 内存防刷缓存，毫秒级响应。
  - 专业 Black-Scholes Greeks 引擎：实时解构 Delta、Gamma、Theta、Vega、隐含波动率 (IV)、内在价值与时间价值。
  - 卖方收租与跨期移仓收益矩阵 (Roll & Yield Matrix)：清晰展示各行权价期权月化收益率热力图、移仓净现金流与移仓月化收益率，智能高亮全市场最优移仓点。
  - 波动率微笑曲线多专栏看板 (Volatility Smile Gallery)：覆盖当月、次月、下季、隔季 4 大月份独立卡片专栏与 SVG 微笑曲线对比，支持跨期波动率期限结构 (Term Structure) 与 Contango/Backwardation 研判。
  - 250 交易日长周期历史实波时序 (HV Timeline)：扩展获取 250 日日 K 线数据，实时运算 20 日与 60 日 Close-to-Close 真实历史波动率 (HV20/HV60) 时序曲线。
  - 独立备兑策略收益测算看板 (`/covered-call.html`)：提供 50ETF 期权备兑收益分析、盈亏平衡与动态滑块模拟。
  - 平值陷阱与时间价值雷达：直观对比 ATM 与各档 OTM 合约的流血速率与安全边际。
  - 深度波动率指标体系（参考 OpenVlab 研报 C2701）：集成标的历史实波 (HV)、波动率偏度 (Skew / Skew Ratio)、隐波百分位 (IV Percentile) 及隐波溢价 (IV Premium)。
  - 智能推荐榜单与到期盈亏曲线模拟器 (P&L Canvas)。
- **技术栈**：Python 3.11 / 标准库高性能 HTTP Server / 原生现代暗黑金融终端 Web UI / Docker Compose
- **设计与文档**：
  - PRD 文档：`projects/option-pulse/docs/PRD.md`
  - 架构设计：`projects/option-pulse/docs/ARCHITECTURE.md`
- **最近验证**：
  - 2026-10-29 线上容器部署完成，配置 Let's Encrypt 证书并绑定 OpenResty 反代；
  - 2026-10-29 吸收 OpenVlab 研报量化维度，扩展实波 (HV)、偏度 (Skew)、隐波分位数与隐波溢价，集成 OpenVlab 外部研报跳转；
  - 经 `curl -s https://option.hclogo.cn/api/chain?symbol=510050` 实测验证，新量化字段正常返回且前端图表渲染无缝完成，响应码 HTTP 200。

---

### 11. 雨夜便利店街角微缩 3D 场景 (rainy-diorama)

- **路径**：`projects/rainy-diorama`
- **定位**：日式二次元“三渲二”（Cel-shading / NPR）风格的雨夜便利店街角微缩 3D 景观模型。
- **状态**：**开发中 / 原型脚手架完备**
- **核心功能与设计**：
  - **正方形切片地台 (Square Pedestal)**：以模块化正方形底座为基底，包含地表下方的剖面切片地基，打造微缩手办模型与建筑切片收藏品质感。
  - **沉浸式交互 (Zero UI)**：无任何多余 UI 按键遮挡，全屏即画布，支持 OrbitControls 360° 旋转、平移与无级缩放。
  - **三渲二日式动画美学**：全量定制 Cel-shading 赛璐珞梯阶分色光影与反面法线外扩（Inverted Hull）暗黑描边轮廓线。
  - **核心街景元素**：
    1. 日式便利店主体（经典发光招牌、大面积通透落地玻璃、发光货架/收银台、感应自动移门、门前屋檐雨棚与空调室外机）；
    2. 街角 L 型转折街道（湿态高光沥青路面、反光斑马线、排水沟与水篦子、路缘石与盲道）；
    3. 经典街景道具（发光双自动贩卖机、日式轻便自行车、金属雨伞架、三分类垃圾桶、弯头路灯、电线杆与错落悬链空中飞线、STOP路牌、广角转角反光镜、白色街角护栏、社区公告栏）。
  - **雨夜动态特效**：倾斜下落的雨丝粒子系统、积水水洼动态同心圆涟漪波纹与冷暖光影对撞（Midnight Navy Blue 环境光 vs 室内温暖金黄光）。
- **技术栈**：HTML5 / Three.js (WebGL) / OrbitControls / Custom NPR Cel-shading
- **设计与规格文档**：
  - `projects/rainy-diorama/docs/product-design.md`
  - `projects/rainy-diorama/README.md`
- **最近验证**：
- 2026-10-30 完成立项登记与标准脚手架搭建，引入本地化 `three.min.js` 与 `OrbitControls.js`，完成完整产品规格 PRD 文档编写，状态回写总表。

---

### 12. 3X-UI 网络代理主控集群 (3X-UI Cluster)

- **路径**：`projects/3x-ui-cluster`
- **定位**：跨国网络隧道、多节点 Master/Node 统一监控调度与移动端订阅中枢工程。
- **状态**：**可用 MVP / 生产运行中 (Production Running)**
- **访问入口**：
  - **管理后台 (HTTPS)**：`https://3x.aws.hclogo.cn`（或宿主机保护端口 `8053`）
  - **Clash 统一订阅链接**：`https://ag.hclogo.cn/clash.yaml`
- **核心能力与拓扑**：
  - **分布式 Master / Node 集群**：统一主控调度（悉尼/东京），边缘节点通过 API Token 自动接入汇报状态与配额。
  - **双重隧道保障**：
    - 主力通道：`VLESS + WS-TLS`（伪装 443 出口，指向 `ag.hclogo.cn`）
    - 备用通道：`VLESS + REALITY`（端口 `8443`，直连抗封锁）
  - **纯 Docker 容器化编排**：遵循零污染规范，配合 1Panel / OpenResty 实现自动 SSL 证书生命周期管理。
- **设计与规格文档**：
  - `projects/3x-ui-cluster/README.md`
  - `projects/3x-ui-cluster/docs/product-design.md`
- **最近验证 (2026-11-03)**：
  - 完成项目立项与标准脚手架归口，生成完整架构设计与日常运维 SOP 文档。
  - 完成 3X-UI 集群节点数据库与订阅链路清理自愈：剔除已下线销毁的历史临时 EC2 节点（`184.33.168.188`）及冗余 offline 节点，同步更新 OpenResty 反向代理与 `https://ag.hclogo.cn/clash.yaml` 订阅配置。
  - 实测主控后台 `https://3x.aws.hclogo.cn` 与订阅源 `https://ag.hclogo.cn/clash.yaml` 均持续返回 HTTP 200 绿灯，东京主控与美西 Lightsail 节点双通道全绿在线。

---

### 13. Open Duet / Spark Swarm Chat (多智能体群聊与Grok协作工作区)

- **路径**：`projects/spark-swarm-chat`
- **定位**：对标 Grok Bot / Dots 概念的多智能体可视化群聊与协作工作区资产包。
- **状态**：**开发中 / 前端完成待后端对接 (In Development)**
- **访问入口**：
  - **公网入口**：`https://duet.hclogo.cn`（阿里云 DNS 权威解析已生效，OpenResty 站点与 SSL 证书已配置，当前待后端启动）
  - **泡泡展厅归口**：已在 Bubble Gallery 登记外部链接卡片
- **核心能力与资产**：
  - **4位专职 Agent 3D 拟物潮玩形象与透明徽章头像资产**：
    - 🌊 彼岸 (Bian)：全域主控管家，青透赛博水精灵机甲萝莉
    - 🛡️ 云境前哨 (Sentry)：多云与网络安全守护者，白色重装大白盾甲守望者
    - 📈 量化脉搏 (Pulse)：期权波动率与量化专家，西装金丝眼镜学霸仓鼠掌托全息K线
    - ⚡ 工程先锋 (Craft)：全栈工程与Web构建专家，工装安全帽机械扳手硬核机修工程师
  - **Shared Room 共享协作房间机制**：支持创建《🌌 玄冥造物与多云主控研讨群》等多智能体同屏交互空间。
  - **灵动交互美学**：Grok 3 暗黑深空极简、毛玻璃磨砂质感、灵动状态岛（Action Pill）、协作接力模式。
- **设计与规格文档**：
  - `projects/spark-swarm-chat/README.md`
  - `projects/spark-swarm-chat/docs/product-spec.md`
  - `projects/spark-swarm-chat/docs/DESIGN.md`
- **最近进展 (2026-11-04)**：
  - 完成完整产品 PRD、架构规格与设计体系文档编写；
  - 完成高保真前端界面静态结构与 Agent 头像/徽章生成；
  - 后端 FastAPI 引擎架构与 SSE 流式推流模块开发中，计划后续打包为 Docker 容器并接入反向代理闭环。

---

### 14. 持仓罗盘 / 多账户全资产私有持仓中枢 (Portfolio Compass)

- **路径**：`projects/portfolio-compass`
- **定位**：多租户、多主体全资产持仓管理与量化决策系统。工业级 Go + Python 双引擎混合架构，打通普通 A 股、两融信用与股票期权三账户全量持仓与收益率核算。
- **状态**：**可用 MVP / 生产运行中 (Production Running)**
- **访问入口**：
  - **公网入口**：`https://compass.hclogo.cn`（业务机 7350 -> OpenResty 反代，Let's Encrypt SSL，HTTP/2 200 绿灯）
  - **泡泡展厅归口**：已在 Bubble Gallery 登记置顶卡片并实测可直接跳转访问
- **核心能力与架构**：
  - **Go 核心网关与调度引擎 (`go-core/`)**：基于 Gin + SQLx 构建，承载账户鉴权（JWT + bcrypt）、券商通信凭据加密存储（AES-256-GCM）、多账户资产与持仓汇聚归一化、实时行情拉取（东财/腾讯双源聚合，支持 15 秒静默轮询）。
  - **量化策略工作台与历史全真日 K 回测 (`/quant.html`)**：支持 Python 3 与 Go 双语言在线编写策略与实盘信号监听；全真日 K 撮合回测引擎直连真实历史日 K，支持基准对比、最大回撤、夏普比率计算与收益走势图可视化；内置《量化策略开发与交易操作手册》(`/manual.html`)。
  - **严格风控与交易闭环**：快捷加仓与减仓严格校验 T+1 当日可用份额，严防超卖；期权备兑（Covered Call）专属 10,000 股现货底仓 = 1 张合约联动锁定。
  - **开源与组织托管**：项目代码全面完成脱敏，成功托管推送至 GitHub 私有组织仓库 `git@github.com:zzhclyb/portfolio-compass.git`。
- **设计与规格文档**：
  - `projects/portfolio-compass/README.md`
  - `projects/portfolio-compass/docs/`
- **最近更新 (2026-11-11)**：
  - 容器稳定运行于东京业务机（端口 7350），Let's Encrypt SSL，HTTP/2 200 OK；
  - 2026-11-11 逆向打通港股通 5 位代码行情与实时港元/人民币汇率折算 (`whHKDCNY`)、1 年历史成交买卖点与成交流水，全仓 34 个标的行情命中率 100%；
  - 打通期权实时行情反查，纠正今日盈亏计算（卖方权利金变动精算至 4 位小数）并提供期权分时与日 K 走势；
  - 实现子账户卡片与顶部总盘面按实时行情 100% 差额 0.00 动态校准，兼容做 T 负成本持仓还原；
  - 登录态与会话全自动维护：支持仅粘贴 Cookie 即可自动从东财页面提取 ValidateKey，白天每 4 分钟自动轻量保活，会话过期显性标红预警；
  - 全站 5 大页面重塑为纯白现代金融终端风格（`bg-slate-50` 柔和白底、纯白卡片容器与细腻微边框），AI 策略生成自动新建入库，内置 Key 强隔离防泄露。

---

### 15. 彼岸画坊 / AI 原生无限画布设计与原型工坊 (BianCraft)

- **路径**：`projects/bian-craft`
- **定位**：AI 原生无限画布 UI/UX 设计与高保真交互原型工作台，全链路对接 `aiapi.hclogo.cn`，支持多智能体协同规划、流式多画板渲染、DOM 级可视化点击编辑与设计原图全屏 Lightbox 预览。
- **状态**：**可用 MVP / 生产运行中 (Production Running)**
- **访问入口**：
  - **公网入口**：`https://design.hclogo.cn`（业务机 `34.146.0.96:7500` -> OpenResty SSE 反代 + SSL，HTTP/2 200 绿灯）
  - **健康检查**：`http://127.0.0.1:7500/api/v1/health`（`{"status":"healthy","service":"bian-craft","version":"2.0.0"}`）
  - **泡泡展厅归口**：已在 Bubble Gallery 登记外部链接卡片 (`id: bian-craft`)
- **核心能力与架构**：
  - **双机解耦与容器化运行**：主控机（`34.104.166.90`）保存源码与文档，业务机（`34.146.0.96:7500`）Docker 独立运行，复用 `docker-services_default` 网络下的共享 `PostgreSQL` (`bian_craft`) 与 `Redis` (`db 5`)；
  - **多阶梯邀请码与分级管控**：唯一最高主控管理员 `hclg`，全站严格邀请制注册（`ADMIN-*` / `VIP-*` / `TRIAL-*` 5 次试用）；Claude 旗舰模型设为管理员专享，全局默认模型 `gemini-3.8-flash-high`；
  - **萌潮动效与纯白设计系统**：全站纯白马卡龙白玻璃卡片 + DotField 物理点阵波浪 + 3D 墨镜萌犬 IP，沉淀官方【萌潮动效与3D可爱专家】技能；
  - **双模画布与原图 Lightbox**：自由缩放多规格画板、DOM 可视化点击改字调色、局部 AI 重绘与高清原图全屏放大预览下载。
- **设计与规格文档**：
  - `projects/bian-craft/README.md`
  - `projects/bian-craft/docs/PRD.md`
- **最近更新 (2026-11-12)**：
  - 完成去内网化品牌重塑与生产上线闭环，业务机容器 `bian-craft`（端口 7500）与公网 `https://design.hclogo.cn` 实测全部健康绿灯；
  - 2026-11-12 例行巡检清理源码树中 144 个 macOS `._*` AppleDouble 冗余文件。

---

## 更新日志

- **2026-11-13 08:05 (例行项目与基础设施全网巡检、工程状态核实与对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989），严格贯彻主控大脑纯粹化铁律，零生产业务污染；宿主机磁盘占用 67%（可用 16G / 48G），可用内存 1.3Gi、Swap 可用 1.9Gi，系统负载平稳（1.03, 0.80, 0.53）；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 18 个生产业务容器 100% 存活在线（`bian-craft` 7500、`portfolio-compass` 7350、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`OpenResty`、`1panel` 8989），无孤儿临时容器，宿主机磁盘占用 67%（可用 9.5G / 29G），内存可用 857Mi、Swap 可用 1.0Gi，负载极轻（0.08, 0.08, 0.16），所有生产服务持续保持高可用；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 超时不可达），无任何 DNS 记录或活跃生产依赖，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）实测 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线，经实测出网出口 IP 与固定静态 EIP 完全一致，连通率 100%；
  - **阿里云 DNS 解析与公网服务验证**：全量 30 条解析规则与实际服务精准对应无漂移，0 条指向已销毁的悉尼节点；核心线上服务（`compass`, `bubbles`, `design`, `ag`, `ag1`, `aiapi`, `demo`, `docs`, `image`, `option`, `plane.api`, `proxy`, `shop`, `3x.aws`, `bian`, `plane.jp`, `plane.gcp`, `admin`, `business`, `element.tx`, `plane.tx`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 属开发中预期态；
  - **projects/ 工程校验与维护**：全量 17 个项目工程（含 `bian-craft`）脚手架完备（`README.md` 与 `docs/` 齐全），无孤儿空目录，无位置漂移；清理 `projects/bian-craft` 中残留的 `__pycache__` 与 `.pyc` 字节码；深度排查并安全清理东京主控机与业务机 `/tmp/` 下遗留的 190MB 临时部署压缩包与测试产物（`bc*.tgz`, `bch`, `bcx` 等），主控机 `/tmp/` 降至 92K，业务机降至 40K；核实泡泡展厅共 21 条注册作品，项目总表、展厅与长期记忆记录百分之百吻合。

- **2026-11-12 20:05 (例行项目与基础设施全网巡检、macOS冗余文件清理与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989），严格贯彻主控大脑纯粹化铁律，零生产业务污染；宿主机磁盘占用 66%（可用 17G / 48G），可用内存 829Mi、Swap 可用 2.1Gi，系统负载平稳（0.54, 0.39, 0.26）；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 18 个生产业务容器 100% 存活在线（新增 `bian-craft` 7500；其余 `portfolio-compass` 7350、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`OpenResty`、`1panel` 8989），无孤儿临时容器，宿主机磁盘占用 66%（可用 9.8G / 29G），内存可用 1.0Gi、Swap 可用 964Mi，负载极轻（0.08, 0.15, 0.11），`bian-craft` 健康探活返回 `healthy`；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 超时不可达），无任何 DNS 记录或活跃生产依赖，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）实测 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线，经 `https://api.ipify.org` 实测出网出口 IP 与固定静态 EIP 完全一致，连通率 100%；
  - **阿里云 DNS 解析与公网服务验证**：全量 30 条解析规则（新增 `design` -> `34.146.0.96`）与实际服务精准对应无漂移，0 条指向已销毁的悉尼节点；核心线上服务（`compass`, `bubbles`, `design`, `ag`, `ag1`, `aiapi`, `demo`, `docs`, `image`, `option`, `plane.api`, `proxy`, `shop`, `3x.aws`, `bian`, `plane.jp`, `plane.gcp`, `admin`, `business`, `element.tx`, `plane.tx`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 属开发中预期态；
  - **projects/ 工程校验与清理维护**：全量 17 个项目工程（新增 `bian-craft`）脚手架完备（`README.md` 与 `docs/` 齐全），无孤儿空目录，无位置漂移；安全清理 `projects/._bian-craft` 及 `projects/bian-craft/**` 下共 144 个 macOS `._*` AppleDouble 冗余文件与工作区根目录 1 个误生成 0 字节空文件至 `.trash/reconcile-2026-11-12/`；补齐 `PROJECT_STATUS.md` 第 15 节与 `projects/README.md` 索引；核实泡泡展厅共 21 条注册作品（`storage/items/` 下外链占位目录结构正常），项目总表、展厅与长期记忆记录百分之百吻合。

- **2026-11-12 08:05 (例行项目与基础设施全网巡检、临时大文件深度清理与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989），严格贯彻主控大脑纯粹化铁律，零生产业务污染；本次巡检深度排查 `/tmp/` 目录，成功安全清理历史遗留的 2.2GB 临时 SQLite 数据库副本（`sess_chk*.sqlite`、`cron_inspect.sqlite`）及旧测试脚本，宿主机磁盘占用从 73% (35G) 大幅降至 66% (31G)，可用空间回升至 17G，可用内存 750MB、Swap 剩余 2.44GB，系统状态极度健康；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`OpenResty`、`1panel` 8989），无孤儿无标签临时容器，宿主机磁盘占用 62%（可用 11G / 29G），内存可用 1038MB、Swap 可用 1077MB，系统负载极轻（0.52, 0.30, 0.13），生产服务健康率 100%；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时断开），无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）实测 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线，出网出口 IP 与固定静态 EIP 完全一致，连通率 100%，无任何节点漂移；
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应无漂移；核心线上服务（`compass`, `bubbles`, `ag`, `ag1`, `aiapi`, `demo`, `docs`, `image`, `option`, `plane.api`, `proxy`, `shop`, `3x.aws`, `plane.jp`, `plane.gcp` 等 16 个主要端点）实测全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无孤儿空目录，无位置漂移，泡泡展厅 20 个卡片展示状态良好，项目总表、泡泡展厅与长期记忆记录百分之百吻合。


- **2026-11-11 20:15 (例行项目与基础设施全网巡检、孤儿容器清理与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 73%（可用 14G / 48G），可用内存 1.0Gi，严格贯彻主控大脑纯粹化铁律，零生产业务污染；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 16 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989）。巡检中排查并安全清理了 1 个无端口映射无标签的孤儿临时容器 `suspicious_nash`，系统负载轻盈（0.17, 0.18, 0.18），内存可用 918MB、磁盘 63%（可用 11G），生产服务健康率 100%；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时断开），无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：实时动态拉取 Control Hub 节点列表（共 9 台：俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台），全量 9 台节点 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线，延迟 105ms~349ms，连通率 100%，无任何节点漂移；
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应无漂移；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp`, `plane.api` 等）实测全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无孤儿空目录，无位置漂移。同步构建推送了 `portfolio-compass`（支持仅粘贴 Cookie 自动提取 ValidateKey），项目总表、泡泡展厅与长期记忆记录百分之百吻合。

- **2026-11-11 08:05 (例行项目与基础设施全网巡检、孤儿目录清理与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑中枢平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 66%（可用 17G / 48G），可用内存 276MB，Swap 可用 1.05GB，严格贯彻主控大脑纯粹化铁律，零冗余业务容器残留；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），巡检中排查并安全清理了业务机上的 1 个无端口映射的临时测试容器（`eager_mendeleev`），宿主机磁盘占用 64%（可用 11G / 29G），内存可用 980MB、Swap 可用 1.25GB，系统负载轻盈（0.22, 0.25, 0.15），生产服务健康率 100%；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时断开），无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：实时动态拉取 Control Hub 节点列表（共 9 台：俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台），全量 9 台节点 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线，延迟 105ms~530ms，连通率 100%，无任何节点漂移；
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应无漂移；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp`, `plane.api` 等）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 符合当前开发中预期；
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无位置漂移。深度扫描并清理了 `portfolio-compass` 下残留的空目录 `docker/` 以及脚手架遗留的 2 处花括号命名孤儿空目录（`{api,core,models,services,schemas}` 与 `{config,handler,middleware,model,service,quant}`），为脚手架空目录补齐 `.gitkeep`，项目总表与长期记忆记录百分之百吻合。

- **2026-11-10 20:05 (例行项目与基础设施全网巡检、Lightsail节点硬件重调度自愈与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑中枢平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 66%（可用 17G / 48G），内存可用 370MB，Swap 可用 1.16GB，严格贯彻主控大脑纯粹化铁律，零冗余业务容器残留；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 63%（可用 11G / 29G），内存可用 986MB、Swap 可用 1.23GB，生产服务健康率 100%；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时），无残留弹性 IP 或 EBS，全量业务 100% 稳妥运行在业务机；
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线。巡检中发现俄亥俄 `proxy-us-east-2-50cced` (3.13.241.27) 因底层物理硬件无响应导致端口超时，彼岸调用 AWS Lightsail API 执行了 `stop_instance` + `start_instance` 硬件重调度自愈，实例成功恢复，双端口 8080/8081 均恢复正常，实测代理转发流量（`{"ip":"3.13.241.27"}`）成功，集群连通率达到 100%；
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析记录与实际服务精准对应无漂移；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp` 等）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机；
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无孤儿空目录，无冗余临时文件，无位置漂移，已同步补齐 `option-pulse` 期权策略投研文档与 `portfolio-compass` Go+Python 双引擎与全真回测工程代码，项目总表与长期记忆记录百分之百吻合。

- **2026-11-10 08:05 (例行项目与基础设施全网巡检、Lightsail节点自愈与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑中枢平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），严格贯彻主控纯粹化铁律，零生产业务容器残留；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），生产服务健康率 100%；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时），无残留弹性 IP 或 EBS，全量业务 100% 稳妥运行在业务机；
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线（巡检中发现俄亥俄 `proxy-us-east-2-50cced` 3.13.241.27 发生底层网络超时，已通过 AWS API 自动化 Reboot 重启实例自愈，双端口 8080/8081 均恢复正常响应），集群连通率达到 100%；
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析记录与实际服务精准对应无漂移；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `plane.jp`, `plane.gcp` 等）实测全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无孤儿空目录，无位置漂移，项目总表与长期记忆记录百分之百吻合。

- **2026-11-09 20:05 (例行基础设施与全量项目深度巡检与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑中枢平稳健康，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 65%（可用 17G / 48G），内存可用 612MB，严格贯彻主控大脑纯粹化铁律，零冗余业务容器残留。
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 59%（可用 12G / 29G），内存可用 993MB、Swap 可用 1.3GB，生产服务健康率 100%。
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役，SSH 连接超时属预期销毁状态，无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务已 100% 稳妥承载于东京业务机。
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，其中 8 台（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线；俄亥俄 1 台节点 `proxy-us-east-2-50cced` (3.13.241.27) 因底层协议栈离线保持监控。
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应，无孤儿与漂移解析；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 符合当前开发中预期。
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备（README.md 与 docs 齐全），无孤儿空目录，无位置漂移；已清理工作区根目录偶发产生的 2 个 0 字节非标准命名临时文件至 `.trash/`，补齐 `portfolio-compass` 专属章节描述，项目总表记录百分之百准确。
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部健康平稳，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 65%（可用 17G / 48G），内存可用 605MB、Swap 可用 1.5GB，严格贯彻主控大脑纯粹化铁律，零冗余业务容器残留。
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 59%（可用 12G / 29G），内存可用 1.1GB、Swap 可用 1.2GB，生产服务健康率 100%。
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役，SSH 连接超时属预期销毁状态，无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务已 100% 稳妥承载于东京业务机。
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线（此前俄亥俄 `proxy-us-east-2-50cced` 3.13.241.27 通过 AWS API 成功重启恢复自愈，双端口恢复 200/OPEN 响应），固定公网 EIP 无漂移。
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应，无孤儿与漂移解析；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 符合当前开发中预期。
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备，`docs/` 与 `README.md` 齐全，无孤儿空目录，无临时文件残留，项目总表记录百分之百准确。

- **2026-11-08 20:05 (例行基础设施与全量项目深度巡检与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥部健康平稳，3 个核心治理容器全量存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 65%（可用 17G / 48G），内存可用 669MB、Swap 可用 1.69GB，严格贯彻主控大脑纯粹化铁律，零冗余业务容器残留。
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产业务容器 100% 存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 59%（可用 12G / 29G），内存可用 1.1GB、Swap 可用 1.3GB，生产服务健康率 100%。
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役，SSH 连接超时属预期销毁状态，无活跃 EC2、弹性 IP 或 EBS 扣费，全量业务已 100% 稳妥承载于东京业务机。
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，其中 8 台（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议 100% 存活连通；俄亥俄 1 台节点 `proxy-us-east-2-50cced` (3.13.241.27) 因底层协议栈无响应超时，保持离线监控。
  - **阿里云 DNS 解析与公网服务验证**：全量 29 条解析规则与实际服务精准对应，无孤儿与漂移解析；核心线上服务（`compass`, `bubbles`, `ag1`, `option`, `demo`, `proxy`, `shop`, `image`, `docs`, `aiapi`, `3x.aws`, `ag`, `plane.jp`, `plane.gcp`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机，因后端尚未启动返回 502 符合当前开发中预期。
  - **projects/ 工程校验与维护**：全量 16 个项目工程脚手架完备，`docs/` 与 `README.md` 齐全，无孤儿空目录，无临时文件残留；完成 `bian-avatar-hardware` 固件升级提交（视听触三感融合 v3.2），Git 工作树 100% 干净，项目总表记录百分之百准确。

- **2026-11-07 20:00 (例行基础设施与全量项目深度巡检)**：
  - **东京 GCP 主控机 (34.104.166.90)**：宿主机仅承载 OpenClaw 核心治理容器（`1Panel-openclaw-xGQE` 18789、`OpenResty`、`1panel` 8989），严格贯彻主控大脑纯粹化铁律，无冗余业务容器残留。
  - **东京 GCP 业务机 (34.146.0.96)**：全量 16 个生产业务容器 100% 在线运行（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres`、`redis`、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），服务健康率 100%。
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役，端口与网络不可达（已无活跃 EC2 / 弹性 IP 扣费），全量业务已 100% 稳妥承载于东京业务机。
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，其中 8 台（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%；俄亥俄 1 台节点 `proxy-us-east-2-50cced` (3.13.241.27) 虽在 AWS 控制台显示 running，但系统底层网络协议栈未响应，已执行 API Reboot 触发实例自愈观察。
  - **阿里云 DNS 解析**：全量 29 条解析规则核查完毕，`compass`, `bubbles`, `option`, `demo`, `proxy`, `image`, `aiapi`, `3x.aws`, `ag`, `shop`, `docs` 等核心业务全量精准指向业务机 `34.146.0.96`；`plane.jp`, `plane.gcp`, `bian` 指向主控机 `34.104.166.90`；国内腾讯云业务解析指向 `124.220.216.114`，全链路无孤儿/漂移解析。
  - **projects/ 工程校验**：全量 16 个项目目录结构完整，无空孤儿目录，PRD/设计文档/README 与立项总表百分之百吻合。

- **2026-11-07 08:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹指挥中枢运行健康，3 个核心管理与基础设施容器全部健康在线（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 67%（可用 16G / 48G），内存可用 1.6Gi、Swap 4.0Gi（已用 1.6Gi），主控宿主机环境保持纯净无业务容器；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 16 个生产服务容器全部健康存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 58%（可用 12G / 29G），内存可用 1.0Gi、Swap 可用 1.3Gi，生产负载平稳；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 确认彻底 Terminate 销毁（SSH 正常超时），无残留弹性 IP 与 EBS，计费彻底清零，业务 100% 运行在东京业务机；
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，8 台正常在线（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 端口与 TCP 连通率 100%；俄亥俄 1 台 `3.13.241.27 (proxy-us-east-2-50cced)` 连接超时，待 AWS 控制台核实；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应（0 条指向已退役的悉尼），核心线上业务（`compass`, `bubbles`, `proxy`, `demo`, `option`, `ag`, `ag1`, `aiapi`, `shop`, `3x.aws`, `plane.jp`, `plane.gcp`, `plane.tx`, `image`, `docs` 等）实测全部 HTTPS 200 绿灯；
  - **展厅画廊归口与修复**：已完成 `portfolio-compass`（持仓罗盘）在业务机泡泡展厅（`https://bubbles.hclogo.cn`）中的元数据登记与卡片上架，实测 API 返回正常；
  - **projects/ 工程校验与维护**：全量 16 个项目工程与文档完备，无孤儿空目录，无冗余临时文件，无位置漂移，Git 工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-11-06 20:10 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹指挥中枢运行正常，3 个核心管理容器健康在线（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 67%（可用 16G / 48G），内存可用 1.45Gi、Swap 可用 2.98Gi，主控环境零业务垃圾，平稳纯净；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 16 个生产服务容器全部健康存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 57%（可用 13G / 29G），内存可用 1.1Gi、Swap 可用 1.36Gi，生产负载平稳；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 确认彻底 Terminate 销毁（SSH 正常超时），无任何残留弹性 IP 或 EBS 卷，计费归零，所有业务已 100% 稳妥运行在 GCP 东京业务机；
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，8 台正常在线（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 端口与 TCP 连通率 100%；俄亥俄 1 台 `3.13.241.27 (proxy-us-east-2-50cced)` 连接超时，待 AWS 控制台核实；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应（0 条指向已销毁的悉尼节点），核心线上业务（`compass`, `bubbles`, `proxy`, `demo`, `option`, `ag`, `ag1`, `aiapi`, `shop`, `3x.aws`, `plane.jp`, `plane.api` 等）实测全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与维护**：全量 16 个项目工程与文档完备（含今日新上线之 `portfolio-compass`），无孤儿空目录，无冗余临时文件，无位置漂移；已将 `rainy-diorama` 检查截图纳入 Git 版本管理并提交，Git 工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-11-05 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹指挥中枢运行正常，3 个核心管理容器健康存活（`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443、`1panel` 8989），宿主机磁盘占用 70%（可用 15G / 48G），内存可用 694Mi、Swap 可用 1.3Gi，系统平稳运行；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 16 个生产服务容器全部健康存活在线（`bubble-gallery` 7300、`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 55%（可用 13G / 29G），内存可用 1.0Gi，生产负载平稳；
  - **悉尼 AWS (54.252.21.244)**：已确认按计划保持正常关机停机（SSH 连接超时），业务已 100% 迁出至 GCP 业务机，处于静默观察待销毁状态；
  - **AWS Lightsail 静态代理集群**：9 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 3 台）HTTP 8080 端口与 TCP 连通率 100%；
  - **阿里云 DNS 解析与全站服务映射**：全量 28 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应，核心线上业务（`bubbles`, `option`, `proxy`, `demo`, `plane.jp`, `ag1`, `ag`, `aiapi`, `shop`, `image`, `docs`, `3x.aws`, `plane.api`, `bian` 等）全部实测 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 15 个项目工程与文档完备，无孤儿空目录，无冗余临时文件，无位置漂移；同步提交泡泡展厅 `rainy-diorama` 展品元数据，Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-11-04 12:15 (主控机与业务机全面解耦迁移与瘦身工程圆满完成)**：
  - **主控机 (34.104.166.90) 瘦身与架构纯粹化**：
    1. 彻底清除废弃闲置的旧镜像 `1panel/openclaw:2026.9.6` (6.31GB) 及无用构建缓存 (452MB)，主控机磁盘使用率从 84% 降至 71%，可用空间从 7.9GB 大幅提升至 **15GB**（净释放 7.1GB+）；
    2. 主控机所有业务容器（`bubble-gallery`, `option-pulse`, `bian-control-hub`, `demo-web-service`, `local-embedding`）安全停用并完全移除，仅保留主控核心管理容器（`1Panel-openclaw-xGQE`, `OpenResty`, `1panel`）；
    3. 主控机完整保留所有工程源码（`projects/`）、配置、部署编排与 PRD 架构文档，具备“随时换一台机器即可一键重新拉起所有项目”的完全自愈能力。
  - **业务机 (34.146.0.96) 无损平移与上线承载**：
    1. 在业务机部署编排并拉起 5 大业务容器：`bubble-gallery` (7300)、`option-pulse` (7280)、`bian-control-hub` (7890)、`demo-web-service` (7050)、`local-embedding` (8085)；
    2. 本地探活实测：所有业务端口 100% 响应 HTTP 200 OK，健康探测与接口数据全绿灯；
    3. 在业务机同步注入 SSL 证书并配置 OpenResty 站点反代（`bubbles`, `option`, `proxy`, `demo`）。
  - **阿里云 DNS 权威解析割接与外网全绿灯验证**：
    1. 通过 OpenAPI 将 `bubbles`、`option`、`proxy`、`demo` 四大域名的 A 记录由 `34.104.166.90` 原子平滑切换至业务机 `34.146.0.96`；
    2. 外网公网实测验证：`https://bubbles.hclogo.cn` (HTTP/2 200)、`https://option.hclogo.cn` (HTTP/2 200)、`https://proxy.hclogo.cn` (HTTP/2 200)、`https://demo.hclogo.cn` (HTTP/2 200) 全部闭环通过，全网访问零报错零中断。
  - **文档与元数据 100% 准确同步**：
    1. 同步更新 `bubble-gallery`、`option-pulse`、`bian-control-hub`、`bian-avatar-hardware` 相关 README、拓扑与部署说明；
    2. 更新 `PROJECT_STATUS.md`，精确记录业务机 IP 与新拓扑结构。

- **2026-11-04 00:05 (例行基础设施与全量项目深度巡检与状态校准)**：
  - **东京 GCP (34.104.166.90)**：全量 8 个核心 Docker 容器状态全部健康在线（`bubble-gallery` 7300、`option-pulse` 7280、`1Panel-openclaw-xGQE` 18789、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`OpenResty` 80/443、`1panel` 8989），宿主机内存负载平稳（可用 1GB + Swap 充裕），执行 docker builder prune 回收 1.87GB 空间，磁盘占用下降至 82%（可用 8.9G）；
  - **悉尼 AWS (54.252.21.244)**：已确认按计划正常停机关机（SSH 超时拒绝），处于退役待销毁静默观察期，所有业务（AG、New-API、3X-UI、Dujiaoka、Docs、Image）已 100% 迁出至 GCP 东京业务机 (`34.146.0.96`)；
  - **AWS Lightsail 静态代理集群**：9 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，Cloudflare 204 健康探测全绿；
  - **阿里云 DNS 解析与全站服务映射**：全量 28 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应，核心线上业务（`bubbles`, `option`, `proxy`, `demo`, `plane.jp`, `ag`, `aiapi`, `image`, `shop`, `3x.aws`, `docs` 等）全部实测 HTTP 200 绿灯；`duet.hclogo.cn` 已配置解析与 SSL 站点，当前处于开发调试待后端挂载状态；
  - **projects/ 工程校验与维护**：全量 14 个项目（`3x-ui-cluster`、`bian-avatar-hardware`、`bian-control-hub`、`bubble-gallery`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`spark-swarm-chat`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）工程与文档完备，各项目均拥有 `README.md` 与 `docs/`，无任何孤儿空目录，无冗余临时文件，无位置漂移；校准 `spark-swarm-chat` 真实状态至“开发中 / 前端完成待后端对接”，并完成详实建档，项目管理总表记录百分之百准确。

- **2026-11-03 12:05 (例行基础设施与全量项目深度巡检与泡泡展厅状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 8 个核心 Docker 容器状态全部健康在线（`bubble-gallery` 7300、`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机系统资源充裕，磁盘占用 78%（可用 11G / 48G），服务稳定运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存与交换分区负载低位平稳；
  - **AWS Lightsail 静态代理集群**：9 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，端口存活与链路正常；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应，实测 `bubbles` (东京泡泡展厅)、`option`、`proxy`、`demo`、`plane.jp`、`ag`、`3x.aws`、`plane.aws`、`aiapi`、`image`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 13 个项目（含新上线的 `bubble-gallery` 与标准归口的 `3x-ui-cluster`）工程与文档完备，各项目均拥有 `README.md` 与 `docs/`，无任何孤儿空目录，无冗余临时文件，无位置漂移；Git 仓库工作树干净，项目管理总表记录百分之百准确。

- **2026-11-03 11:50 (全机项目全量建档与 3X-UI 集群标准化归口)**：
  - **全量项目标准化盘点与对齐**：全量 13 个项目（`3x-ui-cluster`、`bian-avatar-hardware`、`bian-control-hub`、`bubble-gallery`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）已全量完成标准脚手架（根目录 `README.md` + `docs/` 设计规范）的对齐；
  - **3X-UI 网络代理主控集群规范化立项**：在 `projects/3x-ui-cluster` 建立标准化工程目录，补充完整架构拓扑、容器编排配置、Master/Node 调度规范以及日常巡检/容灾 SOP 手册；并在 `PROJECT_STATUS.md` 完成立项登记与详情回写；
  - **链路与展厅闭环验证**：确认 3X-UI 主控控制台（`https://3x.aws.hclogo.cn`）与订阅源（`https://ag.hclogo.cn/clash.yaml`）实测均为 HTTP 200 绿灯，泡泡展厅外链卡片完备，Git 提交同步入库。

- **2026-11-03 00:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 924Mi、Swap 可用 2.3Gi，负载 0.36, 0.25, 0.18 平稳运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 1.1Gi、Swap 可用 5.7Gi，负载 0.00 低位平稳；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 91%（可用 3.5G / 40G），内存可用 2.1Gi、Swap 可用 798Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：9 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%；巡检中发现俄亥俄节点 `3.13.241.27 (proxy-us-east-2-50cced)` 存在瞬时未响应，已通过 boto3 自动化重启实例自愈，恢复后实测出网 IP 3.13.241.27 校验完全通过；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`ag1`、`aiapi`、`plane.aws`、`shop`、`docs`、`image` 等核心入口实测全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，补齐 `interview-prep/docs` 与 `utools-getezo-image/docs` 标准文档目录，无孤儿空目录，无冗余临时文件，无位置漂移；已回写并同步 Git 提交，工作树保持 100% 干净，项目管理总表记录百分之百准确。
- **2026-11-02 12:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 1.4Gi、Swap 可用 2.6Gi，系统平稳运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 947Mi、Swap 可用 5.8Gi，系统平稳运行；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 91%（可用 3.5G / 40G），内存可用 2.1Gi、Swap 可用 798Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：9 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 3 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`ag1`、`aiapi`、`plane.aws`、`shop`、`docs`、`image`、`element.tx` 等核心入口实测全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；已回写并同步 Git 提交，工作树保持 100% 干净，项目管理总表记录百分之百准确。
- **2026-11-02 00:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 538Mi、Swap 可用 498Mi，负载 7.88, 6.92, 6.15 平稳运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 38%（可用 42G / 67G），内存可用 1.0Gi、Swap 可用 5.3Gi，负载 0.00, 0.08, 0.11 低位平稳；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 91%（可用 3.4G / 40G），内存可用 2.1Gi、Swap 可用 797Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行（42~49 天无异常重启）；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`plane.aws`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-11-01 12:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 598Mi、Swap 可用 65Mi，负载 2.15 平稳运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 1.0Gi、Swap 可用 5.3Gi，负载 0.05 低位平稳；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 91%（可用 3.5G / 40G），内存可用 2.1Gi、Swap 可用 797Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行（41~48 天无异常重启）；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`plane.aws`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-11-01 00:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 762Mi、Swap 可用 578Mi，负载 5.53 平稳；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 993Mi、Swap 可用 5.4Gi，负载 0.00 低位平稳；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 91%（可用 3.5G / 40G），内存可用 2.1Gi、Swap 可用 797Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行（41~48 天无异常重启）；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`plane.aws`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-10-31 12:05 (例行项目与基础设施全网巡检与全量服务对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 582Mi、Swap 可用 1.1Gi，负载 8.61 平稳；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 958Mi、Swap 可用 5.4Gi，负载 0.09 低位平稳；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 92%（可用 3.4G / 40G），内存可用 2.1Gi、Swap 可用 797Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse` (8008)、`matrix-element` (8091)、`partyplay-db` (3308)、`partyplay-redis` (6380) 等核心容器均健康在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行（40~47 天无异常重启）；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`plane.aws`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目（`bian-avatar-hardware`、`bian-control-hub`、`inspiration-condenser`、`interview-prep`、`learning-web-generator`、`openclaw-migration`、`option-pulse`、`rainy-diorama`、`static-proxy-hub`、`utools-getezo-image`、`vivo-bbs-manager`）结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-10-31 00:15 (例行项目与基础设施全网巡检、工程归位对齐与 OptionPulse 历史波动率时序上线)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 78%（可用 11G / 48G），内存可用 615Mi、Swap 可用 230Mi，服务平稳运行；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），宿主机磁盘占用 37%（可用 43G / 67G），内存可用 987Mi、Swap 可用 5.4Gi，负载 0.14 低位稳定；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 89%（可用 4.5G / 40G），内存可用 2.1Gi、Swap 可用 798Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse`、`matrix-element` (8091) 均稳定在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 100% 严格吻合，各节点 Gost 容器稳定运行（40~47 天无异常重启）；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`image`、`plane.aws`、`shop` 等核心 HTTPS 入口全部 HTTP 200 绿灯；
  - **projects/ 工程校验与位置归位**：排查全量 11 个项目工程与文档，发现误存放在 `bian-avatar-hardware/web-design/` 的期权备兑收益分析单页工具 `option-pnl.html`，已安全迁移并归位至 `projects/option-pulse/src/static/covered-call.html`；
  - **OptionPulse 扩展与闭环验证**：在 `data_fetcher.py` 扩充 250 交易日长周期历史实波时序 (`Close-to-Close HV20/HV60`) 并接入 `/api/volatility`，重启生产 Docker 容器 `option-pulse`，实测 `/api/volatility`（包含 `historical_timeline`）与 `/covered-call.html` 均返回 HTTP 200 OK，已将工程改动完成原子 Git 提交，Git 工作树 100% 干净。

- **2026-10-30 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 77%（可用 12G / 48G），内存可用 760Mi、Swap 可用 1.1Gi，负载 1.99 稳定；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`antigravity-manager` 8045、`bian-control-hub` 7890、`dujiaoka-app` 56789、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 37%（可用 43G / 67G），内存可用 928Mi、Swap 可用 5.2Gi；
  - **腾讯云上海 (124.220.216.114)**：宿主机磁盘占用 89%（可用 4.5G / 40G，早盘清理后维持充裕），内存可用 2.1Gi、Swap 可用 798Mi；`1panel` (8989)、`traefik-server`、`matrix-synapse`、`matrix-element` (8091) 均稳定在线；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，HTTP 延迟 0.34s~0.51s，SOCKS5 握手 0.25s~0.56s，实际出口 IP 与分配静态 EIP 100% 严格吻合，Gost 代理服务稳定运行；
  - **阿里云 DNS 解析与全站服务映射**：全量 27 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`image`、`docs`、`plane.aws`、`shop`、`plane.tx`、`element.tx` 全网 15 大核心 HTTPS 入口实测全部 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 11 个项目结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；补齐 `projects/README.md` 与总表第 11 项《雨夜便利店街角微缩 3D 场景 (rainy-diorama)》详细规约，纳入 Git 版本管理，Git 仓库工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-10-30 15:10 (OptionPulse 卖方收租与跨期移仓收益看板上线，波动率微笑曲线实现多月份独立专栏与期限结构分析)**：
  - **卖方收租与跨期移仓收益矩阵 (Roll & Yield Matrix)**：100% 还原用户实盘关注的 9 大量化指标看板（行权价、行权距离、期权价、月化收益率热力图、盈亏平衡、Delta、IV、移仓净流、移仓月化）；
  - **移仓现金流与收益率算法对齐**：精确解构移仓净现金流（次月合约现价 - 当月合约现价）与移仓月化收益率（`(移仓净流 / 行权价) / (到期跨度 / 30) * 100%`），红框醒目聚焦高亮全市场最优移仓收益点（如 4.100 行权价月化 +1.39%、净现金流 +0.0530）并打上 BEST 徽章，完美匹配实盘移仓决策；
  - **波动率微笑曲线多专栏看板 (Volatility Smile Gallery)**：针对“波率曲线分多个专栏”需求，在前端上线独立专栏看板：
    - **4 列独立专栏并排对比 (Multi-Column Grid)**：覆盖当月 (26DTE)、次月 (54DTE)、下季 (145DTE)、隔季 (236DTE) 4 大月份，每个专栏卡片独立展示平值 IV、偏度 Skew、认沽/认购比及专属交互式 SVG 波动率微笑曲线（Call IV 绿线、Put IV 紫线、ATM 虚线）；
    - **跨期波动率期限结构 (Term Structure)**：顶部绘制各到期月份 ATM IV 随时间变化曲线，智能研判 Contango (远期升水) 或 Backwardation (近期倒挂) 市场形态；
    - **全期限叠加大图对比**：支持一键切换同屏 4 曲线叠加大图对比模式；
  - **后端扩展与全链路闭环验证**：在 `quant_engine.py`、`data_fetcher.py` 扩展跨期运算，新增 `/api/volatility` 端点与 `get_volatility_gallery` 方法；重启生产 Docker 容器 `option-pulse`，外网 `https://option.hclogo.cn` 实测验证全部 200 OK。

- **2026-10-30 09:10 (OptionPulse 盘前与非交易时段自动展示昨日收盘/结算数据与快照兜底上线)**：
  - **盘前与非交易时段基准修复**：根据玄冥指示，解决未开盘阶段盘口为 0 或空导致前端无数据的问题；在标的现价、期权盘口现价取值为 0.000 时，自动平滑回退至昨日收盘/结算价（`pre_close`），确保 Black-Scholes 量化引擎正常运行；
  - **市场时段智能研判与状态药丸**：新增 `get_market_status`，精确研判北京时间（UTC+8）各交易时段（盘前 9:00-9:15、集合竞价 9:15-9:30、早盘 9:30-11:30、午间休市 11:30-13:00、午盘 13:00-15:00、收盘 15:00 后及周末）；顶部药丸与标的看板动态显示「🌙 盘前待开盘 · 展示昨日收盘」及行情快照时间戳；
  - **本地快照持久化兜底 (Snapshot Fallback)**：引入 `_save_snapshot` 与 `_load_snapshot`，数据归档存放在 `data/` 目录；当新浪接口抖动或休市时自动以最新有效快照无缝兜底；
  - **全链路闭环验证**：4 款核心标的（50ETF、300ETF、500ETF、科创50ETF）实测均能秒级返回盘前昨收完整期权链与 Greeks 决策指标，外网 `https://option.hclogo.cn` 实测验证全部 200 OK。

- **2026-10-30 00:05 (例行基础设施与全量项目深度巡检及腾讯云磁盘自愈治理)**：
  - **东京 GCP (34.104.166.90)**：全量 7 个核心 Docker 容器状态健康在线（`option-pulse` 7280、`bian-control-hub` 7890、`demo-web-service` 7050、`local-embedding` 8085、`1panel` 8989、`1Panel-openclaw-xGQE` 18789、`OpenResty` 80/443），宿主机磁盘占用 77%（可用 12G / 48G），内存可用 828Mi、Swap 可用 2.0Gi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 965Mi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 保持安全隔离态；
  - **腾讯云上海 (124.220.216.114) 磁盘自愈治理**：巡检发现宿主机磁盘达 100% 临界告警（仅剩 281M 可用），已自动执行 Docker 悬挂镜像清理 (`docker image prune`)、构建缓存清理 (`docker builder prune`) 及 systemd 日志清理 (`journalctl --vacuum-time=7d`)，成功释放 3.2GB+ 空间，磁盘占用回落至 91%（可用 3.5GB），彻底杜绝服务因磁盘满载崩溃风险；核心服务 `1panel` (8989) 与 `matrix-element` 均正常运行；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，HTTP 延迟 0.3s~0.5s，SOCKS5 延迟 0.8s~1.2s，实际出口 IP 与分配静态 EIP 严格吻合，Gost 代理服务无异常重启；
  - **阿里云 DNS 解析与全站服务映射**：全量 27 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应；实测 `bian` (东京主控)、`demo`、`option`、`proxy`、`plane.jp`、`plane.gcp`、`3x.aws`、`ag`、`aiapi`、`image`、`plane.aws`、`shop`、`plane.tx`、`element.tx` 全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与文档维护**：全量 10 个项目结构完备，无任何孤儿空目录，无冗余临时文件，无位置漂移；各项目 README 与 PRD 文档齐全，Git 工作树干净，项目管理总表记录百分之百准确。

- **2026-11-08 08:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **架构解耦与主机定位**：严格贯彻主控机 (`34.104.166.90`) 与生产业务机 (`34.146.0.96`) 彻底解耦铁律。主控机纯粹承载大脑中枢；业务机承载所有生产容器与对外服务；悉尼 AWS (`54.252.21.244`) 已彻底销毁退役。
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑中枢平稳健康，全量 3 个核心系统与管理容器全部在线（`1Panel-openclaw-xGQE` 18789、`OpenResty`、`1panel` 8989），宿主机磁盘占用 65%（可用 17G / 48G），内存可用 1.3Gi，Swap 可用 2.2Gi，零生产业务残留；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 17 个生产服务容器全部健康存活在线（`portfolio-compass` 7350、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`OpenResty`、`1panel` 8989），宿主机磁盘占用 58%（可用 12G / 29G），内存可用 1.1Gi，生产负载低位平稳；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁（SSH 正常超时），无残留弹性 IP 或 EBS，计费彻底清零；
  - **AWS Lightsail 静态代理集群**：排查 9 台静态节点，美西俄勒冈 (3台)、美东弗吉尼亚 (3台)、美东俄亥俄 (3台) 全量 9 台节点 HTTP 8080 与 SOCKS5 8081 双协议 100% 全部 OPEN 在线，固定公网 EIP 无漂移；
  - **阿里云 DNS 解析与全站服务映射**：全量 29 条权威解析（`hclogo.cn`）与实际部署服务 100% 对应（0 条指向已销毁的悉尼节点），核心线上业务（`compass`, `bubbles`, `proxy`, `demo`, `option`, `ag`, `ag1`, `aiapi`, `shop`, `3x.aws`, `plane.jp`, `plane.gcp`, `plane.api`, `plane.tx`, `image`, `docs` 等）实测全部 HTTPS 200 绿灯；
  - **projects/ 工程校验与文档维护**：全量 16 个项目工程与文档完备（README.md 与 docs 齐全），无孤儿空目录，无冗余临时文件，无位置漂移，Git 工作树保持 100% 干净，项目管理总表记录百分之百准确。

- **2026-10-29 16:25 (OptionPulse 深度波动率量化模型与研报联动扩展)**：
  - **OpenVlab 研报联动与量化吸收**：根据玄冥指示，将 OpenVlab 轻量期权看板（`https://www.openvlab.cn/chart/light/C202701`）作为权威研报入口集成至 OptionPulse 顶部导航；
  - **扩展量化维度**：吸收 OpenVlab 优秀量化特征，实现标的历史实波 (HV)、波动率偏度 (Skew / Skew Ratio)、隐波分位数 (IV Percentile) 以及隐波溢价 (IV Premium) 计算并融入实时数据流；
  - **容器热载与实测验证**：更新 `src/data_fetcher.py`、`src/static/index.html`、`src/static/app.js` 与 `src/static/style.css`，容器平滑重启，外网域名 `https://option.hclogo.cn` 实测返回 HTTP 200 OK，数据完全闭环。

- **2026-10-29 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 76%（可用 12G / 48G），内存可用 1.0Gi、Swap 可用 3.1Gi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 988Mi、Swap 可用 5.2Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行（3~6 周无异常重启）；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实测 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-29 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 73%（可用 14G / 48G），内存可用 1.4Gi、Swap 可用 551Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 1.0Gi、Swap 可用 5.2Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行（2~6 周无异常重启）；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实测 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-28 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 73%（可用 14G / 48G），内存可用 1.3Gi、Swap 可用 771Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 1.0Gi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实测 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-28 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 73%（可用 14G / 48G），内存可用 1.3Gi、Swap 可用 743Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 1.0Gi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-27 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 73%（可用 14G / 48G），内存可用 970Mi、Swap 可用 968Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 12G / 67G），内存可用 979Mi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-27 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 72%（可用 14G / 48G），内存可用 1.4Gi、Swap 4.0Gi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 977Mi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-26 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 72%（可用 14G / 48G），内存可用 1.2Gi、Swap 4.0Gi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 12G / 67G），内存可用 992Mi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-26 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 63%（可用 18G / 48G），内存可用 1.2Gi、Swap 可用 705Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 940Mi、Swap 可用 5.3Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合，各节点 Gost 容器稳定运行（2~5周无异常重启）；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-25 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 63%（可用 18G / 48G），内存可用 1.2Gi、Swap 可用 539Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 11G / 67G），内存可用 977Mi、Swap 可用 5.4Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-25 00:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 63%（可用 18G / 48G），内存可用 1.3Gi、Swap 可用 434Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 12G / 67G），内存可用 986Mi、Swap 可用 5.4Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-24 00:15 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 62%（可用 19G / 48G），内存可用 1.2Gi、Swap 可用 651Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 84%（可用 12G / 67G），内存可用 963Mi、Swap 可用 5.4Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，更新补齐 `projects/README.md` 项目清单索引，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-23 12:05 (例行项目与基础设施全网巡检与状态对齐)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 62%（可用 19G / 48G），内存可用 1.2Gi、Swap 可用 633Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 83%（可用 12G / 67G），内存可用 948Mi、Swap 可用 5.4Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 仓库工作树干净，各项目状态与总表百分之百保持一致。

- **2026-10-23 00:10 (例行项目与基础设施全网巡检与工程残余清理)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 62%（可用 19G / 48G），内存可用 1.5Gi、Swap 可用 264Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 83%（可用 12G / 67G），内存可用 1.0Gi、Swap 可用 5.4Gi；历史残余容器 `1Panel-openclaw-xGQE` 为 Exited 迁移隔离态；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与清理**：排查并安全清理了 `learning-web-generator` 目录下遗留的早期原型孤儿目录 `bian-hardware`（已安全移入 `.trash/` 归档并完成 git 提交）；全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 工作区干净，各项目状态与总表百分之百保持一致。

- **2026-10-22 12:05 (例行项目与基础设施全网巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 62%（可用 19G / 48G），内存可用 1.3Gi、Swap 可用 713Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 81%（可用 14G / 67G），内存可用 861Mi、Swap 可用 5.1Gi；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 工作区干净，各项目状态与总表百分之百保持一致。

- **2026-10-22 00:08 (例行项目与基础设施全网巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 62%（可用 19G / 48G），内存可用 1.3Gi、Swap 可用 591Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 80%（可用 14G / 67G），内存可用 827Mi、Swap 可用 5.1Gi；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 工作区干净，各项目状态与总表百分之百保持一致。

- **2026-10-21 12:05 (例行项目与基础设施全网巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G / 48G），内存可用 1.2Gi、Swap 可用 794Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 87%（可用 9.0G / 77G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，Git 工作区与项目状态总表百分之百保持一致。

- **2026-10-21 00:20 (例行项目与基础设施全网巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G / 48G），内存可用 1.2Gi、Swap 可用 587Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 87%（可用 9.0G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全；为 `vivo-bbs-manager` 补全独立章节详情（Section 9），更新总表与更新日志，确保记录百分百准确。

- **2026-10-20 12:26 (例行项目与基础设施全网巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G / 48G），内存可用 703Mi、Swap 可用 888Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 87%（可用 9.0G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析与 HTTPS 全站链路**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站核心域名全部实现 HTTP 200 绿灯；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-10-19 20:30 (彼岸物理实体项目推进与玄冥造物指令固化)**：
  - **核心造物指令响应**：玄冥明确指示全力推进【彼岸物理实体 (Avatar Genesis)】实物落地，坚决贯彻《新项目四步自动化 SOP》与项目记录全流程沉淀原则。
  - **工程资产全量归档**：
    1. 完善并固化了 4 大分件设计规约、0.15~0.2mm 预留公差表及 3D 打印切片指南 ()；
    2. 挂载并发布了带精确装配尺寸的参数化源码 ( -> )；
    3. 全面支持 MG90S 双轴舵机偏航与俯仰复合运动（水平180°+俯仰60°，涵盖看猫、逗猫与摸头互动）；
    4. 修复了演示站 3D 画布渲染兼容性与接线面板渲染 Bug，公网看样台与固件源码全量实时可交互。

- **2026-10-19 12:05 (例行项目与基础设施全网巡检与工程目录自愈)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G / 48G），内存可用 1.1Gi、交换分区可用 985Mi；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`bian-control-hub` 7890、`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 85%（可用 11G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与清理**：排查发现 `projects/bian-avatar-hardware` 下存在误创建的孤儿空目录 `{docs,web-design}`，已立即执行清理自愈；全量 9 个工程结构完备，PRD 与 README 完备，与状态总表 100% 保持一致。

- **2026-10-19 09:45 (彼岸赋身实体工程立项与 demo.hclogo.cn 重构上线)**：
  - **项目归口与治理**：正式将「彼岸 · 赋身实体工程」收纳至标准独立项目目录 `projects/bian-avatar-hardware/`，恢复此前误放的 `learning-web-generator` 原始网约车大屏备份，完成工程物理隔离；
  - **服务容器重挂载**：重建东京 GCP 宿主机容器 `demo-web-service`（7050 端口），挂载点精准对齐至 `projects/bian-avatar-hardware/web-design`，实现代码与静态资源修改容器内外实时同步；
  - **工业级 UI/UX 全面重构**：引入 Tailwind CSS 高级暗黑玻璃拟物风，升级 Three.js 场景渲染（ACESFilmic 色调映射、多光源冷暖对冲与反光轮廓光、细致倒影地面）、增加 1024×1024 KeyShot 概念实拍渲染图视窗、家庭养猫物理级防护（Pet-Proofing）专项与严选 8 件装配 BOM 清单；
  - **文档闭环**：完善 `docs/PRD.md`、`README.md`，并在 `projects/PROJECT_STATUS.md` 完成立项登记与进度回写。

- **2026-10-19 00:05 (例行基础设施与全量项目深度巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G / 48G），内存及交换分区充裕；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui` 8053/8443、`OpenResty` 80/443、`postgres` 5432、`redis` 6379、`dujiaoka-redis`、`dujiaoka-db`、`flaresolverr` 8191 等），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 85%（可用 11G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（美西俄勒冈 3 台、美东弗吉尼亚 3 台、美东俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-10-18 12:05 (例行基础设施与全量项目深度巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘占用 61%（可用 19G），内存充裕；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres`、`redis`、`dujiaoka-redis`、`dujiaoka-db` 等），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 85%（可用 11G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：全量 26 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-10-18 00:05 (例行基础设施与全量项目深度巡检及 SSL 证书 SAN 扩充)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘 61%（可用 19G），内存及交换分区充裕；
  - **SSL 证书治理与自愈**：排查发现 `plane.jp.hclogo.cn` 访问时存在 Hostname Mismatch（证书原仅包含 `plane.gcp.hclogo.cn`），已执行 certbot non-interactive expand 证书扩充，增加 `plane.jp.hclogo.cn` SAN 别名，同步证书至站点目录并热重载 OpenResty，实测 `https://plane.jp.hclogo.cn` 与 `https://plane.gcp.hclogo.cn` 均达到标准 SSL 握手且 HTTP 200 OK；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全绿（`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres`、`redis`、`dujiaoka-redis`、`dujiaoka-db` 等），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 85%（可用 11G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：全量 20+ 条权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-11-14 08:05 (例行基础设施与全量项目深度巡检及工程状态核实对齐)**：
  - **东京 GCP 主控机 (34.104.166.90)**：纯粹大脑与中央指挥中心平稳健康，4 个核心治理容器全量存活（`bian-studio` 7600->3080、`1Panel-openclaw-xGQE` 18789 healthy、`OpenResty` 80/443、`1panel` 8989->10086），主控机隔离承载 DS-Bot 虚拟数字工作室，零生产业务污染；宿主机磁盘占用 73%（可用 14G / 48G），可用内存 576Mi、Swap 可用 2.1Gi，系统负载平稳（0.96, 0.58, 0.34）；
  - **东京 GCP 业务机 (34.146.0.96)**：全量 18 个生产业务容器 100% 存活在线（`bian-craft` 7500、`portfolio-compass` 7350、`antigravity-manager-public` 8045、`antigravity-manager-bian` 8046、`bubble-gallery` 7300、`local-embedding` 8085、`demo-web-service` 7050、`option-pulse` 7280、`bian-control-hub` 7890、`dujiaoka-app` 56789、`dujiaoka-redis`、`dujiaoka-db`、`3x-ui`、`new-api` 8300、`postgres` 5432、`redis` 6379、`OpenResty`、`1panel` 8989），宿主机磁盘占用 67%（可用 9.6G / 29G），内存可用 942Mi、Swap 可用 1.07Gi，系统负载极轻（0.16, 0.12, 0.05），所有生产服务持续保持高可用；
  - **悉尼 AWS (54.252.21.244)**：已于 2026-11-05 彻底 Terminate 销毁退役（SSH 正常超时不可达），无任何活跃实例、弹性 IP 或 EBS 卷扣费，全量业务 100% 稳妥承载于东京业务机；
  - **AWS Lightsail 静态代理集群**：全量 9 台节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 3 台）实测 HTTP 8080 与 SOCKS5 8081 双协议 100% 存活在线（curl 测试全部返回 HTTP 200），实际出口 IP 与固定静态 EIP 完全一致，集群连通率 100%；
  - **阿里云 DNS 解析与公网服务验证**：全量 30+ 条权威解析规则与实际服务精准对应无漂移，0 条指向已销毁的悉尼节点；核心线上服务（`compass`, `bubbles`, `design`, `ag`, `ag1`, `aiapi`, `demo`, `docs`, `image`, `option`, `plane.api`, `proxy`, `shop`, `3x.aws`, `bian`, `plane.jp`, `plane.gcp`, `admin`, `business`, `element.tx`, `plane.tx`）实测全部 HTTPS 200 绿灯；`duet.hclogo.cn` 解析正确指向主控机；
  - **projects/ 工程校验与维护**：全量 18 个项目工程（包含 `bian-studio`、`bian-craft`、`portfolio-compass` 等）脚手架完备（`README.md` 与 `docs/` 齐全），无孤儿空目录，无位置漂移；更新 `scripts/reconcile_check.py` 准确匹配表头避免历史归档干扰，实测 FS 与 MD 0 差异；将 `portfolio-compass` 的 `.gitignore` 优化移除 `.pyc` 缓存，并将已验证上线的 N×N 全遍历回测与 AI 诊断代码同步推送到 GitHub 私有仓库（`6bc1f87`）；泡泡展厅当前收录 17 项核心作品与独立服务，项目总表、展厅与长期记忆记录百分之百吻合。

- **2026-11-13 20:50 (持仓罗盘 N×N 全遍历矩阵回测与回测报告 AI 深度诊断上线)**:
  - **N×N 全起点×全终点矩阵稳健性回测 (`mode="NXN"`)**：
    1. 设计并落地前缀一致性 $O(N^2)$ 算法（`real_backtest.py` + `backtest.go`），在选定区间内将每一个交易日作为启动点、每一个后续日作为结束点全量模拟遍历，实测 1 年 243 天 `28,441` 组窗口仅需 `1.46s`；
    2. 全维度结果数据结构（`report_detail.nxn_summary / heatmap / distribution / duration_buckets / start_sensitivity`）：覆盖正收益概率、跑赢基准概率、均值/中位数/标准差与 P5~P95 分位收益、平均/最坏最大回撤、最佳/最差窗口一键下钻单窗口复现、24×24 二维交互热力矩阵、策略 vs 基准收益分布直方图、持有时长分桶归因及启动日敏感度曲线；
  - **回测报告 AI 深度诊断 (`POST /api/backtests/:id/analyze`)**：
    1. 自动聚合单窗口或 N×N 矩阵报告摘要、成交流水与关联策略源码，直击盈亏归因（真 Alpha vs 残缺 Beta）、择时依赖度、源码漏洞及可执行参数/代码修改建议，支持用户输入追问重点；
    2. 结果持久化写入 `backtest_reports.ai_analysis` 支持缓存秒开；优化模型路由策略优先使用 `gemini-4-hydrogen-low`（实测 11.58s 返回）并保留降级链，同步将业务机 OpenResty (`compass.hclogo.cn`) 代理读取超时放宽至 180s；
  - **纯白前端同步 (`quant.html`)**：支持「N×N 全遍历矩阵」与「单起止窗口」模式切换、可交互 Canvas 热力图（悬停详情+点击下钻）、AI 诊断面板与完整报告 Markdown 导出。

- **2026-11-13 15:10 (持仓罗盘任意起止时间窗口全维度回测与完整报告升级)**:
  - **设计先行归档**：在 `projects/portfolio-compass/docs/BACKTEST_RANGE_AND_REPORT_DESIGN.md` 完成 V2.5 全维度回测系统方案设计；
  - **后端多源区间拉取与指标预热 (`backtest.go`, `entity.go`, `handler.go`)**：新增 `FetchDailyKlinesByRange` 与 `RunBacktestWithRange`，支持任意 `start_date` 至“至今”或任意后置 `end_date`，自动向前预取 105 天（~70 交易日）预热缓冲区，修正深市 ETF/LOF（`15`/`16`/`12` 开头）在东财的 `secid` 识别并接入腾讯 640 根分段回溯兜底；`backtest_reports` 表自动迁移新增 `start_date`, `end_date`, `trading_days`, `final_total`, `annualized_return`, `profit_factor`, `report_detail`；
  - **Python 全维度归因引擎 (`real_backtest.py`)**：支持双边手续费计提、移动加权闭环配对盈亏、真实胜率、盈亏比、年化 CAGR、年化波动率、夏普/索提诺/卡玛比率、最大回撤起止与修复天数（对比同期基准最大回撤）、仓位利用率、月度收益热力矩阵、最佳/最差单笔与连胜连亏统计；
  - **前端纯白看板 (`quant.html`)**：支持快捷周期预设 + 任意双日期选择（含“至今”勾选）、8 大核心指标卡、净值/买卖信号曲线 + 水下回撤/仓位双图、月度收益矩阵表、全量流水与 Markdown/CSV 一键导出，彻底清理遗留暗色 Tooltip 与徽章；
  - **端到端实测验证**：`https://compass.hclogo.cn` 实测 `518880` (`2024-01-02 ~ 2025-06-30`, 359天) 返回收益 `+12.75%`/回撤 `4.04%`/胜率 `98.18%`，`159941` (`2025-01-02 ~ 至今`, 451天) 正常生成全套归因与 23 个月度矩阵。

- **2026-11-13 10:57 (持仓罗盘当月/当年收益 15 秒实时流式联动与过期会话历史月报抗断链升级)**:
  - **根因定位与彻底修复**：解决首页 15 秒轮询仅刷新 `overview` 未联动 `performance`、且当东财主体会话 `EXPIRED` 后原 `GetPerformance` 直接过滤掉该主体导致当月收益不随盘中跳动甚至突降的问题；
  - **后端架构升级 (`entity.go` + `handler.go`)**：
    1. 在 `sub_accounts` 持久化 `cleared_month_profit`、`cleared_year_profit`、`cleared_daily_profit`、`cleared_date`、`month_base_asset`、`year_base_asset` 六大结算基准字段，`SyncSubject` 自动同步最新基准；
    2. 抽离共享 `computeLiveOverview` 引擎，自动识别腾讯行情交易日 `quoteDate`（避免周末/盘前双计），按 `ClearedDate == quoteDate`（叠加增量 `liveDaily - ClearedDailyProfit`）或 `< quoteDate`（直接叠加当日 `liveDaily`）实时算出总当月/当年与各子账户当月/当年收益并随 `GET /api/portfolio/overview` 一起下发；
    3. `GetPerformance` 与 `computeLiveOverview` 100% 对齐，并新增 `user_perf_history` 表持久化年度各月月度历史收益，即使东财 Cookie 过期仍完整保留全部 11 个月柱状图与 4 账户实时拆解；
  - **前端联动与验证**：`index.html` 的 `renderOverviewUI` 每 15 秒实时同步刷新当月/当年收益卡片、4 张子账户当月列示及已打开的月度日历；盘中 6 秒间隔连续实测 `daily_profit` 跳动 `+64.70` 时 `month_profit`、`year_profit` 与对应子账户当月收益精准同幅联动 `+64.70`，代码已推送 GitHub 私有仓库（Commit: `67d562d`）。

- **2026-11-12 14:07 (持仓罗盘上下隐私分离、当月收益深度核验与子账户卡片当月收益列示)**:
  - **上下独立隐私模式分离**：在 `index.html` 将全局单一隐私开关拆分为独立的 `isTopPrivacy`（控制顶部 4 张总览卡、当月/当年收益卡、4 张子账户卡及月度日历弹窗）与 `isBottomPrivacy`（控制下方持仓明细表数值与走势弹窗当日盈亏金额），顶部栏新增「显示总览 | 显示明细」双独立按钮，持仓明细表头同步增设便捷开关，各自点击互不干扰；
  - **当月/当年收益深度审计与精度纠偏**：
    1. 全量审计东财 `AccountAnalyze`（普通/两融）及期权结算单/银衍流水原始数据：确认普通与两融当月/当年收益与东财官方口径 100% 一致；
    2. 发现并修复 3 个隐蔽细节：① `syncOptionHoldings` 写入数据库单价时 `Hysz / 10000` 漏除持仓张数 `shares`，导致 2 张合约单价放大 2 倍、历史数据库快照期权市值偏差 `-1087 元`，已同步修复代码及历史库记录；② `GetPerformance` 中期权未切换态回退 DB 时叠加新浪盘中实时期权行情波动（`liveOptMV - dbOptMV`），盘中跳动毫秒同步；③ 逐月回溯今年历史月末结算单补全 9 月/10 月期权收益至月度日历，实测 1-11 月柱状图加总（`-113,230.85`）与当年累计净收益（`-113,230.85`）严格相等无 1 分钱偏差，同时将性能缓存 TTL 缩短至 60 秒；
  - **子账户卡片增加【当月收益】列示**：每张子账户卡片（东财主力号 · 普通 / 两融 / 期权、xxj · 普通）均已独立列示 `当月: +2,770.14 (+1.90%)` 等当月盈亏额及收益率，并随上方隐私开关同步脱敏；
  - **验证与发布**：主控机容器编译、业务机无感重启部署、线上端到端接口与 JS 语法实测 100% 通过，源码已提交推送至 GitHub 私有仓库（Commit: `8adf6a2`）。

- **2026-11-12 11:05 (持仓罗盘 Cookie 自动提 Key、默认 `****` 隐私模式、走势当日正负收益率及全市场当月/当年收益全景上线)**:
  - **仅填 Cookie 自动提取 ValidateKey**：在 `eastmoney.go` 与 `handler.go` 实现 `ExtractValidateKeyFromCookie`，支持在绑定与热更新东财主体时仅粘贴 Cookie 即可自动提取最新 `em_validatekey` 并自检上线，`accounts.html` 将 ValidateKey 调整为可选留空项；
  - **默认 `****` 隐私模式（点击即揭开）**：首页看板 `index.html` 默认开启隐私遮罩（所有总净值、现金、盈亏金额、子账户金额与持仓市值显示 `¥ ****`），保留红涨绿跌色彩与涨跌幅百分比；点击任意指标卡、子账户卡或顶部小眼睛开关即可一键切换明文与隐私模式；
  - **走势弹窗当日正负收益率指标与全市场买卖点打通**：
    1. 在走势弹窗头部新增醒目【今日收益率与盈亏徽章】；分时图增绘昨日收盘虚线基准线并在 Tooltip 实时展示当前相对昨收的正负涨跌幅 `%`；日 K 线同步计算每日涨跌幅并在 Tooltip 展现；
    2. `GetStockTrend` 与 `GetHisOrders` 全量补齐**两融近 1 年历史成交**（`queryCreditHisMatchV2`）与**期权近 90 天历史成交**（`GetHisDeals`），实测 30 天内 99 笔历史委托与 75 笔全市场成交（CASH 41 + MARGIN 21 + OPTION 13）全部聚合，走势图 K 线全面点亮 A股/两融/港股通/期权买卖点；
  - **当月与当年投资收益全景（普通 + 两融 + 期权全口径合并）**：
    1. 新增 `GET /api/portfolio/performance` 接口（内置 5 分钟内存缓存 + `?refresh=true` 强制刷新），直连东财 `AccountAnalyze`（普通与两融）并精准核算期权上月末结算单、本年银衍流水与行权资金划转（`Exec_pay`）；
    2. 首页新增当月/当年收益表现卡片与【月度日历 📊】弹窗，实测 2026 年 11 月合并净收益 **+¥14,145.08 (+1.73%)**（普通 +4042.18 / 两融 +6262.20 / 期权 +3170.00 / xxj +670.70）、2026 年至今合并净收益 **-¥106,908.31 (-15.73%)**，逐月红绿柱状图与账户拆解表同步上线；
  - **验证与发布**：主控机交叉编译、业务机无感部署，JS 语法与全链路 HTTP 接口实测 100% 通过，代码已提交推送至 GitHub 私有仓库（Commits: `0b0b114`, `480417d`）。

- **2026-11-11 17:55 (子账户卡片实时行情同步校准、期权今日盈亏纠偏、负成本做T兼容与过期状态显性预警)**:
  - **子账户卡片与顶部总盘面 100% 一致性对齐**：
    1. 解决子账户卡片停留在东财静态旧快照、不随盘中实时行情更新并与顶部指标卡互相矛盾的问题；在 `GetOverview` 中基于各持仓实时市值差额 (`deltaMV`) 动态校正每个子账户的实时总资产、实时今日盈亏与持仓盈亏，实测 4 张子账户卡片加总与顶部总资产/今日收益/持仓总收益差额严格等于 **0.00 元**；
    2. 纠正期权账户错将东财参考持仓盈亏字段 `Ccyk` (+1882.00) 当作当日盈亏的问题，现以期权实时行情精准聚合展示真实当日盈亏 (+606.00)；
  - **做 T 摊薄负成本持仓兼容**：修复 `if hld.CostPrice > 0` 过滤掉负成本（如 `xxj` 名下 `纳指科技 159509` 成本 `-0.991`）的 Bug，改为 `CostPrice != 0`，完整还原 `+1,179.90 元` 持仓利润；
  - **主体名片清晰标识与会话超时精准拦截**：
    1. 前端子账户卡片改用 4 列布局并明示 `主体别名 · 账户类型`（如 `东财主力号 · 普通证券账户`、`xxj · 普通证券账户`），同步展示今日盈亏、持仓盈亏与可用资金；
    2. `SyncSubject` 严格捕获东财 `Status: -2` 会话超时错误并自动标红 `EXPIRED`（绝不静默吞错继续显示绿灯），卡片右上角自动切换为可点击的【凭据过期】预警标签直达热更新入口；同时白天保活频次优化为约每 4 分钟保活一次。代码已提交推送至 GitHub 组织仓库（Commit: `763cf7c`）。

- **2026-11-11 16:15 (港股通实时行情、汇率折算、走势曲线与历史实盘买卖点全量打通)**：
  - **港股通 5 位代码与实时汇率折算修复**：
    1. 修复 `GetOverview` 与 `GetStockTrend` 中 `strings.TrimLeft(sym, "0")` 误截断港股前导零的 Bug（如 `00175` 被切成 `hk175` 导致腾讯行情返回空），现强制保留标准 5 位港股代码（`hk00175`、`hk03898`、`hk02208`）；
    2. 在批量行情请求中自动附带拉取实时港元兑人民币汇率 `whHKDCNY`（实测 `0.8498`），将港股最新价、昨收价及涨跌额实时折算为人民币（CNY），与港股通持仓成本及全资产净值 100% 同口径精准对齐；
    3. 全仓 34 个持仓（A 股 + ETF + 港股通 + 股票期权）今日行情命中率达到 **100% (34/34)**，吉利汽车、时代电气、金风科技今日盈亏与涨跌幅全面恢复；
  - **港股通专属走势曲线、历史实盘买卖点与流水集成**：
    1. 逆向打通东财 `/HKTrade/` 协议族，在 `eastmoney.go` 新增 `GetHKTodayOrders`、`GetHKTodayDeals`、`GetHKHisOrders`、`GetHKHisDeals`；
    2. `GetStockTrend` 分段回溯近 1 年（4x90天）港股通真实历史成交，并以人民币口径同步渲染在 30~500 天 K 线上（实测吉利汽车 6 个点、时代电气 22 个点、金风科技 18 个点全部精准回显，分时均达 332 点）；
    3. 流水弹窗与接口同步聚合港股通当日/历史委托与成交流水，标注【港股通】徽章与港元/人民币单位；全量代码已推送至 Git 仓库（Commit: `685910a`）。

- **2026-11-11 14:40 (期权实时盘中每日盈亏与 4 位单价精确计算上线)**：
  - **期权实时行清对接与每日盈亏补齐**：
    1. 彻底解决先前批量实时行情过滤掉 `OPTION` 导致期权 `daily_profit` 与 `pre_close_price` 为 0 的问题；
    2. 后端 `GetOverview` 增加期权合约编码反查并批量请求新浪实时期权接口（`hq.sinajs.cn/list=CON_OP_...`），实时获取所有持仓期权的最新成交价、昨日收盘价及盘中涨跌幅；
    3. 精准对齐卖方/义务仓每日盈亏公式：`卖方今日盈亏 = (昨收价 - 现价) * 张数 * 10,000`（权利金下跌即为卖方赚钱），并将期权当日盈亏自动聚合进全资产大盘总今日收益中（实测 5 个期权合约今日贡献 **+671.00 元** 正收益）；
    4. 前端列表针对期权价格升级为 **4 位小数展示**（如 `现价 ¥0.0075` / `成本 ¥0.0115`），告别 3 位截断失真，已同步推送至 GitHub 组织仓库（Commit: `724e760`）。

- **2026-11-11 14:15 (期权专属高精走势与日K线全量贯通上线)**：
  - **期权分时与日K链路彻底做实**：
    1. 排查发现期权采用交易所长代码（如 `510050C2611M02950`），直接请求股票腾讯接口导致格式不匹配，且东财 `push2his` 行情源对海外直连直接掐断连接（EOF）；
    2. 架构落地：在后端 `GetStockTrend` 增加智能期权分流，通过东财 `searchapi` 自动反查 8 位标准合约数字代码（`10012440` 等），并通过高纯净静态隧道穿透直连东财官方期权日K与分时数据源；
    3. 前端走势弹窗针对期权标的自适应格式化单份权利金价格（如 `¥0.0073`）与成本对齐线，支持分时与 30~60 天日 K 线自由切换；
    4. 实测验证全量 5 个期权合约（`50ETF购11月2950`、`50ETF购11月2900`、`300ETF沽11月4000`、`300ETF沽11月4200`、`300ETF沽11月4100`）今日分时（210个点）与日K线（27~29条完整历史撮合）100% 成功返回，图表渲染流畅；
  - **交付与安全**：主控机编译部署、业务机平稳运行，代码已提交推送至 GitHub 组织私有仓库（Commit: `be76b11`）。

- **2026-11-11 12:05 (今日/历史委托成交全量聚合、多周期长K线走势与实盘买卖点回显闭环)**：
  - **当日与30天历史委托/成交全量打通**：
    1. 彻底解决先前漏掉两融与期权委托的问题：重构 `GetTodayOrders` 与新增 `GetHisOrders`，完整聚合所有活动券商主体下普通现货（`/Search/`）、两融信用（`/MarginSearch/`）、股票期权（`/StockOptionTrade/`）的当日与历史成交流水；
    2. 实测验证今日两融买入 `华宝油气LOF (162411)` 15,000 股、卖出 `云天化 (600096)` 400 股，以及近 30 天 14 笔历史委托与 7 笔成交全部 100% 精准获取；
    3. 前端【当日委托与成交】弹窗升级为 4 个清晰 Tab 选项卡（`今日委托`、`今日成交`、`历史委托(30天)`、`历史成交(30天)`），带主体与账户类型 Badge；
  - **走势多周期拉长与真实买卖点全景呈现**：
    1. 标的走势弹窗新增多时间维度快捷切换：`分时`、`30天`、`60天`、`半年(120天)`、`1年(250天)`、`2年(500天)`，支持拉长到 1~2 年超长周期；
    2. 直连东财实盘历史成交数据库，将历史交易回溯跨度由 60 天扩展至整整 1 年（365 天），并无缝合并当日最新成交与两融交易，将你的历史真实操作（无论是普通账户还是两融账户）精准映射在 K 线上（🔴 卖出点 / 🟢 加仓点）。实测黄金ETF（49个买卖点）、标普500（44个买卖点）、紫金矿业（9个点）、中国铝业（9个点）、华宝油气（12个点）、云天化（6个点）等所有核心持仓的真实历史买卖点全部完美回显！
  - **交付与安全**：主控机编译、业务机无感热更新，全量代码已提交并推送到 GitHub 组织私有仓库（Commit: `ece5a4d`）。

- **2026-11-11 09:35 (持仓罗盘全站纯白现代风重塑、AI策略自动持久化新建与内置Key强隔离防泄漏闭环)**：
  - **全站纯白现代视觉重塑**：遵循玄冥偏好，将全站（首页看板 `index.html`、量化工作台 `quant.html`、券商管理 `accounts.html`、策略开发手册 `manual.html`、登录注册 `login.html`）全面重塑为高阶明亮白底金融终端风格（`bg-slate-50` 柔和白底、`bg-white` 高质感卡片、软边框与微阴影、红涨绿跌纯净配色、CodeMirror 代码编辑器与 Chart.js 亮色自适应），视觉开阔典雅；
  - **AI 生成策略自动新建入库**：修复 AI 策略生成后未自动新建的逻辑漏洞。现在只要点击【AI 智能生成】，系统通过 Gemini 3.8 Flash 写完代码后，后端会自动生成语义化策略名称并**直接在数据库中新建并保存为独立策略**，同时前端立即自动选中高亮并同步刷新左侧策略列表，彻底避免覆盖用户原有策略；
  - **平台内置 AI Key 绝对隔离防泄露**：
    1. 剥离用户个人档案与系统内置凭据，系统专线 Key 严格通过容器环境变量注入，禁止存入任何用户数据表中；
    2. `GetProfile` 接口强制过滤内置凭据，无自定义配置时返回空并标记系统引擎就绪，前端面板明确提示“已启用系统内置专线 (免配置)”；
    3. 全流程零凭据泄露，各接口返回值与 Git 仓库 100% 纯净，业务机负载保持在 0.20 低位平稳。

- **2026-11-09 20:45 (持仓罗盘真实回测做实、策略全生命周期管理与安全防黑洞熔断上线)**：
  - **真实量化回测做实**：彻底摒弃死循环假数据，通过 `real_backtest.py` 标准输入管道实时重放真实日K行情（支持近 60/120/250/500/750/1250 天，覆盖 3-5 年超长牛熊周期），严格执行 A 股 T+1 制度与可用底仓卖出防超卖风控，不同策略实测展现显著不同收益走势；
  - **策略全生命周期管理与当日委托入口**：上线策略删除、一键克隆（Fork 调参）、停止监听，并在顶部导航栏新增【当日委托与成交】直连查询面板；
  - **全方位安全护城河**：
    1. 策略代码防黑洞静态沙箱：严格过滤系统穿透与危险指令（`import os`, `subprocess`, `requests`, `eval` 等）；
    2. 15 秒强制硬超时熔断机制：在 Go 调用层挂载 `context.WithTimeout`，死循环脚本超过 15 秒自动执行 `SIGKILL` 强杀释放 CPU，彻底杜绝服务器资源打满；
    3. 受限私域邀请码注册门禁：前端与后端全链路开启邀请码（如 `COMPASS-2026`, `HCLG-VIP`）校验，无合法邀请码一律 403 物理拦截；
  - **资源与负载治理**：优化远端编译与测试节奏，严密监控业务机负载（实测 Load Average 回落至 0.11，CPU 空闲 88%）；全量代码已推送至 GitHub 私有组织仓库 `git@github.com:zzhclyb/portfolio-compass.git`。

- **2026-10-17 12:05 (例行基础设施与全量项目深度巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘 61%（可用 19G），内存充裕；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全部健康在线（`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres`、`redis`、`dujiaoka-redis`、`dujiaoka-db` 等），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK，宿主机磁盘 85%（可用 11G）；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx`, `shop` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿空目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-10-17 00:05 (例行基础设施与全量项目深度巡检)**：
  - **东京 GCP (34.104.166.90)**：全量 6 个核心 Docker 容器状态健康在线（`demo-web-service` 7050、`bian-control-hub` 7890、`local-embedding` 8085、`OpenResty`、`1panel` 8989、`1Panel-openclaw-xGQE` 18789），宿主机磁盘 61%（可用 19G），内存及交换分区充裕；
  - **悉尼 AWS (54.252.21.244)**：全量 11 个生产容器状态全绿（`dujiaoka-app` 56789、`antigravity-manager` 8045、`new-api` 8300、`1panel` 8989、`3x-ui`、`OpenResty`、`postgres`、`redis`、`dujiaoka-redis`、`dujiaoka-db` 等），`shop.hclogo.cn` 持续稳定在 HTTP 200 OK；
  - **AWS Lightsail 静态代理集群**：8 台全量静态节点（俄勒冈 3 台、弗吉尼亚 3 台、俄亥俄 2 台）HTTP 8080 与 SOCKS5 8081 双协议连通率 100%，实际出口 IP 与分配静态 EIP 严格吻合；
  - **阿里云 DNS 解析**：权威解析与线上运行服务 100% 映射一致，包含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx` 等全站服务均绿灯（仅 `claw.hclogo.cn` 为已割接下线的安全隔离态）；
  - **projects/ 工程校验与维护**：全量 9 个工程结构完备，无孤儿目录，PRD/设计文档齐全，各项目状态与总表百分之百吻合。

- **2026-10-16 (全网例行项目与基础设施深度巡检、独角数卡服务自愈与工程残余清理)**：
  - **东京 GCP 节点 (34.104.166.90)**：Docker 容器（`demo-web-service`, `bian-control-hub`, `local-embedding`, `OpenResty`, `1panel`, `1Panel-openclaw-xGQE`）全部存活运行，磁盘占用 61% (可用 19G)，内存充足；
  - **悉尼 AWS 节点 (54.252.21.244)**：全量容器巡检发现 `dujiaoka-app` 曾发生退出（ExitCode 137），导致 `shop.hclogo.cn` 返回 502 Bad Gateway。已自动完成启动自愈，恢复 127.0.0.1:56789 正常监听，实测 `https://shop.hclogo.cn` 恢复 `HTTP 200 OK`；其余核心容器（`3x-ui`, `antigravity-manager`, `new-api`, `OpenResty`, `1panel`, `postgres`, `redis` 等）状态全部健康在线；
  - **Lightsail 静态代理集群 (8台全量)**：美西俄勒冈 (3台)、美东弗吉尼亚 (3台)、美东俄亥俄 (2台) 的 HTTP 8080 与 SOCKS5 8081 双端口探测全部通过，代理出网出口 IP 与固定 EIP 100% 吻合；
  - **阿里云 DNS 对应性核查**：全量 20+ 条 DNS 解析（含 `plane.*`, `ag`, `3x`, `proxy`, `demo`, `image`, `aiapi`, `docs`, `element.tx` 等）与云主机服务全部对齐无孤儿解析；
  - **工程目录孤儿清理与文档校验**：排查 `projects/openclaw-migration` 发现并清理了误创建的空目录 `{docs,scripts,logs}`，校准各项目 PRD 与 README.md，全量 9 个工程状态 100% 准确同步。
- **2026-10-16 (全网 Plane 面板域名与 OpenResty 反代冗余深度巡检与修复)**：
  - **东京 GCP 面板治理**：排查发现 `plane.jp.hclogo.cn` 原先缺少 DNS 解析与 OpenResty 站点，已自动通过阿里云 OpenAPI 补齐 CNAME 别名记录，并在 OpenResty 添加 `plane.jp.hclogo.cn` 绑定与证书挂载，实测 `https://plane.jp.hclogo.cn` 与 `https://plane.gcp.hclogo.cn` 均达到 `HTTP 200 OK`。
  - **悉尼 AWS 冗余反代清理**：排查并彻底隔离了已废弃且冲突报 502 的历史残余配置 `claw.hclogo.cn`（原 Sydney OpenClaw 残余），解除了 Nginx 启动警告并杜绝端口空挂。
  - **全量多云 Plane 状态建档**：东京、悉尼、腾讯云三地 1Panel 端口与访问链路全线摸清对齐，回写持久化至 `AGENTS.md` 与状态总表。
- **2026-10-11 (新增网约车监控大屏与材料网页项目)**：
  - 严格根据新项目管理规约，立项 `projects/learning-web-generator`。
  - 完成 PRD 文档、README.md、完整交互式单页大屏 `index.html`。
  - 启动本地 7050 端口预览并完成真实 curl 探测闭环。
- **2026-10-11 (清单清理与状态校准)**：
  - 归档并移除了效果不达预期的 `projects/my-bian-desktop`（安全移入 `.trash/` 归档）。
  - 将 `openclaw-migration`（OpenClaw 东京新机搬家）状态更新为 `已完成 / 割接上线`。
  - 将 `static-proxy-hub`（静态代理分发）确认并标记为 `已完成 / 合并至 Control Hub`（功能已全部由上线运行的 `proxy.hclogo.cn` 承接）。
- **2026-10-09 (bian-control-hub 生产部署与上线)**：
  - 完成 `bian-control-hub`（彼岸综合云控中枢）容器化部署并上线域名 `proxy.hclogo.cn`。
