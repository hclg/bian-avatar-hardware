# Projects

这里统一存放工作区内的项目代码和项目文档，避免根目录散落。

## 公共管理文件

- 项目管理总表：`projects/PROJECT_STATUS.md`

每次新增项目、推进功能、变更路径、完成验证或发现阻塞，必须同步更新 `PROJECT_STATUS.md`，保持项目进度、技术栈、架构与详情具备唯一权威入口。

## 项目清单索引

1. **彼岸物理实体打造 (bian-avatar-hardware)**：
   - 路径：`projects/bian-avatar-hardware`
   - 定位：桌面微型数字生命体与伴侣终端实体（Avatar Genesis #001），包含 3D 看样台、硬件选型表、装配公差规约与巡检逗猫联动。
2. **彼岸综合云控中枢 (bian-control-hub)**：
   - 路径：`projects/bian-control-hub`
   - 定位：轻量级多云代理、静态 IP、指纹浏览器格式批量提取与探活的生产管理中枢（生产入口：`https://proxy.hclogo.cn`）。
3. **OpenClaw 搬家方案与全生命周期迁移工程 (openclaw-migration)**：
   - 路径：`projects/openclaw-migration`
   - 定位：OpenClaw 网关迁移至东京独占机工程及割接沉淀资产。
4. **静态 IP 自动化代理分发平台 (static-proxy-hub)**：
   - 路径：`projects/static-proxy-hub`
   - 定位：Lightsail 静态 IP 自动化申请、GOST 双协议部署工具链（已合并至 `bian-control-hub` 统一调度）。
5. **大厂后端面试与跳槽备战 (interview-prep)**：
   - 路径：`projects/interview-prep`
   - 定位：大厂后端面试复习规划、STAR 原则实战经历总结与简历资产。
6. **网约车供需监控看板与材料网页生成器 (learning-web-generator)**：
   - 路径：`projects/learning-web-generator`
   - 定位：网约车供需大屏监控系统与汇报表达小抄单页应用（公网入口：`https://demo.hclogo.cn`）。
7. **vivo 社区自动化运营与发帖管理中枢 (vivo-bbs-manager)**：
   - 路径：`projects/vivo-bbs-manager`
   - 定位：vivo 官方社区发帖打卡、配图直传、自动删帖与打卡模板套件。
8. **彼岸灵感收束器 (inspiration-condenser)**：
   - 路径：`projects/inspiration-condenser`
   - 定位：把碎片灵感收束成可判断、可排序、可执行的行动线（React / Vite）。
9. **Getezo 生图 uTools 插件 (utools-getezo-image)**：
   - 路径：`projects/utools-getezo-image`
   - 定位：通过 Getezo / OpenAI-compatible 接口生成图片的 uTools 插件。
10. **OptionPulse 期权脉搏实时量化决策看板 (option-pulse)**：
   - 路径：`projects/option-pulse`
   - 定位：专注破除“平值时间价值迷思”的专业期权实时量化看板与希腊字母决策终端（生产入口：`https://option.hclogo.cn`）。
11. **雨夜便利店街角微缩 3D 场景 (rainy-diorama)**：
   - 路径：`projects/rainy-diorama`
   - 定位：日式二次元“三渲二”（Cel-shading / NPR）风格的雨夜便利店街角微缩 3D 景观模型（Three.js / OrbitControls / Zero UI）。

12. **BianCraft 彼岸画坊 — AI 原生无限画布设计与原型工坊 (bian-craft)**：
   - 路径：`projects/bian-craft`
   - 定位：与 AI 专家协同的无限画布 UI/UX 设计与高保真交互原型工作台，全链路对接 `aiapi.hclogo.cn`，内置独立自建认证体系、6 套现代纯白设计系统与 8 大行业专家技能（生产入口：`https://design.hclogo.cn`）。
13. **泡泡展厅 / 冒泡画廊 (bubble-gallery)**：
   - 路径：`projects/bubble-gallery`
   - 定位：全机静态 HTML 作品、分析看板与线上服务统一托管展示画廊（生产入口：`https://bubbles.hclogo.cn`）。
14. **3X-UI 网络代理主控集群 (3x-ui-cluster)**：
   - 路径：`projects/3x-ui-cluster`
   - 定位：跨国网络隧道、多节点 Master/Node 统一监控调度与 Clash 订阅中枢（生产入口：`https://3x.aws.hclogo.cn`）。
15. **微型现金流引擎 / 出海微型SaaS中枢 (micro-cashflow-engine)**：
   - 路径：`projects/micro-cashflow-engine`
   - 定位：轻量化自动化管道与出海微型 SaaS 商业规划与合规收款方案中枢。
16. **Open Duet / Spark Swarm Chat (spark-swarm-chat)**：
   - 路径：`projects/spark-swarm-chat`
   - 定位：多智能体可视化群聊与协作工作区（前端完成待后端对接，预留入口：`https://duet.hclogo.cn`）。
17. **持仓罗盘 / 多账户全资产私有持仓中枢 (portfolio-compass)**：
   - 路径：`projects/portfolio-compass`
   - 定位：Go + Python 双引擎多账户实盘持仓管理、实时行情聚合与全真历史回测量化决策系统（生产入口：`https://compass.hclogo.cn`）。

## 规范约定

- 新建项目必须严格执行《新项目四步自动化 SOP》（立项登记 -> 标准脚手架 -> 真实证据闭环 -> 状态与日志回写）。
- 项目设计文档、PRD 与架构设计必须归档于对应项目的 `docs/` 目录。
- 严禁在工作区根目录散落项目文件夹。
