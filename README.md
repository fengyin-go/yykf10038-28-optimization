# 生态巡护协同台

保护站、巡护员和管理局协同记录巡护路线、上报动植物观测、跟踪违法线索、评估栖息地变化并进行年度统计归档。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 巡护路线 | `patrol_route` | 路线 | 路线名称、覆盖区域、路线长度 |
| 物种观测 | `observation` | 观测记录 | 观测物种、观测数量、发现位置 |
| 违法线索 | `illegal_clue` | 线索 | 线索编号、违法类型、发现地点 |
| 栖息地评估 | `habitat` | 评估记录 | 评估区域、植被覆盖率、水源情况 |
| 红外相机 | `camera_trap` | 相机 | 相机编号、安装位置、安装日期 |
| 样本采集 | `sample` | 样本 | 样本编号、样本类型、采集地点 |
| 突发事件 | `incident` | 事件 | 事件类型、发生地点、发生时间 |
| 社区共管 | `community` | 共管记录 | 社区名称、共管区域、共管事项 |
| 装备管理 | `equipment` | 装备 | 装备名称、型号规格、配备人员 |
| 培训管理 | `training` | 培训记录 | 培训主题、培训对象、培训日期 |
| 气象记录 | `meteorology` | 气象数据 | 记录站点、气温、降水量 |
| 防火监测 | `fire_prevention` | 监测记录 | 监测区域、监测方式、火险等级 |
| 访客管理 | `tourism` | 访客 | 访客姓名、到访日期、到访区域 |
| 科研合作 | `research` | 合作项目 | 项目名称、合作单位、研究方向 |
| 种质保存 | `seed_bank` | 保存记录 | 物种名称、采集地点、采集数量 |
| 资金使用 | `funding` | 资金单 | 资金编号、资金来源、拨付金额 |
| 年度报告 | `report` | 报告 | 报告年份、报告类型、报告内容 |
| 志愿者管理 | `volunteer` | 志愿者 | 姓名、专业背景、服务领域 |
| 疫病监测 | `disease` | 监测记录 | 监测物种、疑似症状、样本送检 |
| 植被恢复 | `restoration` | 恢复记录 | 恢复区域、恢复面积、种植物种 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个业务模块的领域逻辑位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 违法线索弱网补充取证

针对弱网现场材料只能分片、重试补交的场景，违法线索在原有「补充取证」
（转回草稿）之上新增在线取证流程，领域逻辑在 `app/services/forensics.py`，
路由前缀 `/api/forensics`，前端入口为违法线索清单中的「弱网补证」
（`/illegal_clue/forensics`）。

核心规则：

- 所有补交都挂在**原线索**的 `evidence` 进度上，断线重试不另开线索，
  回查即可看到已接收的位置说明/照片与仍缺照片清单。
- 位置说明可先于照片单独送达，使现场请求具备可办理条件；照片逐张补传，
  每件材料出具一份接收回执（`JZ-...`），同一照片或同一份位置说明重复
  提交只记一次、沿用原回执。
- 照片未传齐时，由**突发事件值班组**凭「临时处置受理联」（`LS-...`）
  续办临时处置，并可登记待命/出车/到场等现场响应。
- 同一现场同一时刻只允许一份**有效处置承诺**：材料齐备后**正式接收组**
  到场办理正式移交接防（`ZS-...`，关联全部逐件回执），临时受理联标记
  「已接防」并保留处理结果，历史长期可查。
- 材料尚缺（缺位置说明或缺照片）时正式移交与线索「审核移交」均被拒绝。

接口一览：

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/api/forensics/clues/{clue_id}` | 回查实际响应、未办（缺失）证据与唯一负责方 |
| POST | `/api/forensics/clues/{clue_id}/manifest` | 登记/合并应补照片清单 |
| POST | `/api/forensics/clues/{clue_id}/location` | 补交位置说明并出具回执 |
| POST | `/api/forensics/clues/{clue_id}/photos` | 照片逐张补传并出具回执（幂等） |
| POST | `/api/forensics/clues/{clue_id}/temp-acceptance` | 缺图建立临时处置受理联 |
| POST | `/api/forensics/clues/{clue_id}/incident-response` | 记录突发事件现场响应 |
| POST | `/api/forensics/clues/{clue_id}/formal-handover` | 材料齐备后正式接防 |

对应测试见 `backend/tests/test_forensics.py`。
