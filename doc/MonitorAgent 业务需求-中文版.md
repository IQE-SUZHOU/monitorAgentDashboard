# MonitorAgent 业务需求（中文版）

> 翻译说明：本文件为上游团队（LAI-A / IQE）《MonitorAgent Business Requirements》V1.0 草案的中文翻译备份，原文见 `doc/MonitorAgent Business Requirements.md`。翻译日期：2026-12-22。技术名词（Trigger、Branch、BUILD_ID、Known Issue、Blocking 等）保留英文原词以便与上游文档对照。

|文档属性|内容|
|---|---|
|项目名称|MonitorAgent|
|归属团队|LAI-A / IQE|
|文档版本|V1.0 草案|
|编写日期|2026-12-16|
|文档状态|内部评审草案 · 含 MVP 需求与验收标准|
|主要业务|RSL 每日 CI|
|配合团队|LAI-C|
|目标用户|IQE 测试工程师|

**评审重点** · 确认首期监控范围、重跑与缺失运行的计数规则、A 团队与 C 团队的数据交付方式，以及验收样本。第 4 章列出各版本范围，第 5 章对比首期与长期流程，第 10 章说明如何核对历史样本并验证 Agent 准确率。

## 1. 项目背景

### 1.1 业务背景

IQE 团队负责检查与分析 RSL 每日 CI 测试结果、跟踪问题、支持测试报告。

每天，不同 Branch（分支）产生不同的 Jenkins Trigger。每个 Trigger 可以拉起大量下游 Jenkins Job，覆盖不同的 GPU、OS、内核、测试计划与运行环境。

目前 IQE 工程师必须手工完成以下工作：

1. 检查每个 Branch 的测试执行状态。
2. 确认预期的 Jenkins Job 是否正常触发。
3. 检查 Job 与 Testcase（用例）的实际结果。
4. 阅读失败日志，判断失败原因。
5. 在 Azure DevOps 中查询历史 Bug 与 Known Issue（已知问题）。
6. 判断某个失败是否属于新的 Regression（回归）。
7. 调整 Blocking（阻塞）/ Non-blocking（非阻塞）等业务裁定。
8. 核对最终测试统计，支持测试报告生成。

随着测试量增长，人工分析的成本与重复工作量持续上升。

### 1.2 现有业务参考

|资源|参考内容|
|---|---|
|[RSL & NOI IQE](https://amd.atlassian.net/wiki/spaces/LNXCQE/pages/1629134434/RSL NOI IQE)|IQE 业务背景|
|[Daily NOI Testing](https://amd.atlassian.net/wiki/spaces/LNXCQE/pages/2102954687/Daily NOI Testing)|每日测试与结果复核流程|
|[Jarvis IQE Report](https://jarvis/linux-iqe-ai-report)|Dashboard、测试分诊与报告业务|
|[Azure RSL and NOI](https://amdgpu.visualstudio.com/Linux/_sprints/taskboard/RSL and NOI/Linux/RSL and NOI sprint/Sprint 2026.11)|历史问题与 Bug 管理|
|[Proposal on LAI A/C Division of Work](https://tcn281zp606c.feishu.cn/wiki/GoP3wKThGigs9KklYJCccjCDnUe)|A 团队与 C 团队的职责与交付方向|

## 2. 当前业务痛点

|编号|业务痛点|影响|MVP 做法|
|---|---|---|---|
|P01|测试结果分散在多个 Branch 与 Trigger 中|人工检查容易漏跑|自动发现各分支的测试批次，集中展示执行进度|
|P02|Trigger 成功但下游 Job 有异常|难以快速掌握真实测试状态|分别呈现 Trigger 状态、下游构建结果与用例统计|
|P03|大量重复失败需要逐条阅读日志|分析耗时过长|Agent 提取关键日志，对每条给出失败摘要、依据与首查建议|
|P04|Known Issue 需要人工查询与匹配|已知问题被重复分析|提供失败证据；IQE 继续人工核对 Ticket|
|P05|硬件、网络、环境问题与产品失败混杂|扭曲测试质量判断|分别记录 Jenkins 执行异常与用例失败，说明可能原因与缺失证据|
|P06|新 Regression 难以快速发现|重要问题可能被掩盖|存储用例历史供 IQE 查询与对比|
|P07|Blocking 裁定需要人工调整|增加 IQE 复核工作量|裁定流程维持现状，Agent 仅提供技术分析|
|P08|原始测试统计与报告业务统计不一致|IQE 必须逐项核对原始结果与复核后统计|交付原始统计；复核调整在现有报告流程中单独记录|
|P09|历史人工分析经验难以复用|同一问题被反复排查|保留每次 Agent 分析及其证据；人工反馈留到后续版本|
|P10|重跑、缺失运行、未完成任务的统计复杂|可能造成重复计数或错误结论|对照测试计划检查覆盖，保留每次运行，按配置计最新结果|
|P11|历史运行与分析结果分散|难以查看同一用例上次运行的环境与结果|将通过、失败、跳过记录连同分析与证据一起入库|

## 3. 项目目标

MonitorAgent 旨在提升 IQE 团队监控、分析与复核 RSL CI 测试结果的效率。

核心目标：

- 自动监控多个 Branch 与 Trigger。
- 获取完整、准确、可追溯的 Jenkins 测试结果。
- 自动分析 Jenkins 与 Testcase 异常。
- 聚合错误特征相似的失败。
- 智能匹配 Known Issue。
- 帮助识别潜在 Regression。
- 为 IQE 提供可解释的复核建议。
- 为 C 团队 Dashboard 提供结构化数据。

### 3.1 MVP 交付目标

**首期目标** · A 团队对一批真实 RSL 测试交付完整执行记录与逐条失败分析。C 团队据此呈现测试概览与异常详情，IQE 可直接核对原始证据。A 团队提取真实失败记录并与 IQE 复核结论对比，度量 Agent 的失败分类准确率。

MonitorAgent 第一版应让 IQE 工程师每天打开 Dashboard 即可回答五个问题：

1. 今天哪些 Branch 跑了测试？
2. 每个 Trigger 下跑了哪些 Job，结果如何？
3. 哪些 Job 或 Testcase 出现异常？
4. Agent 识别出的失败原因是什么？
5. 对应的原始日志在哪里，下一步该查什么？

## 4. 产品版本规划

|阶段|交付目标|
|---|---|
|MVP|复现每个测试批次的执行状态，解释每个失败，提供可验证的证据|
|V1.1|利用历史运行与现有 Ticket 减少重复排查，识别疑似回归|
|V2.0|协助 IQE 复核、业务裁定调整与 Promotion（版本晋级）风险评估|

### 功能模块与交付版本

✅ 标记该功能建议首次交付的版本。Known Issue 匹配与相似失败聚合已规划在后续迭代；V1.1 与 V2.0 的详细计划供评审。

|功能模块|MVP|V1.1|V2.0|
|---|---|---|---|
|多 Branch 监控|✅||||
|Trigger 自动发现|✅||||
|下游 Job 关联|✅||||
|构建状态采集|✅||||
|Testcase 结果采集|✅||||
|重跑检测与去重|✅||||
|数据库存储与用例历史查询|✅||||
|Jenkins 异常分析|✅||||
|Testcase 失败分析|✅||||
|Agent 失败分类|✅||||
|原始证据与排查建议|✅||||
|基础失败统计|✅||||
|C 团队数据接口|✅||||
|验证 Agent 准确率|✅||||
|智能相似失败聚合||✅||
|Azure Known Issue 匹配||✅||
|与历史测试结果对比||✅||
|初步 Regression 识别||✅||
|智能 IQE 复核建议|||✅|
|自动 Blocking 裁定|||✅|
|人工反馈与持续改进|||✅|
|Promotion 决策支持|||✅|

首个版本支持查询同一用例的全部历史运行。V1.1 中 Agent 选择可比版本并分析是否发生回归。首个版本中，IQE 仍按现有流程确认 Known Issue、Blocking 裁定与报告数字。

## 5. 端到端业务流程

### 5.1 MVP 业务流程

采集结果先入库，Dashboard 即可展示进度。Agent 逐条分析异常，完成一条即填写一条的分类与证据。若模型暂时不可用，IQE 仍可查看哪些测试通过、哪些失败、哪些仍在运行。

### 5.2 完整业务流程（长期规划）

后续版本将逐条分析与历史结果、Azure 工作项打通。IQE 复核后，报告既可追溯原始结果，也可追溯业务调整。

## 6. 功能模块与需求

各模块的交付版本遵循第 4 章。监控需求沿用原 PRD 编号；P0、P1、P2 表示版本内的核心、优先与增强需求。

### 6.1 Jenkins 自动监控与 Job 关联（MVP）

|需求编号|功能|需求描述|优先级|
|---|---|---|---|
|FR-001|多 Branch 监控|支持同时监控多个业务分支|P0|
|FR-002|Trigger 发现|自动发现新 Trigger|P0|
|FR-003|下游 Job 关联|获取与某 Trigger 关联的全部范围内 Job|P0|
|FR-004|单 Job 监控|支持直接分析指定的 Job Build|P0|
|FR-005|状态跟踪|持续更新运行中任务的真实状态|P0|
|FR-006|重跑检测|识别同一测试配置的多次运行|P0|
|FR-007|完整性检查|识别未触发、缺失、超时与未完成的任务|P0|
|FR-008|人工重扫|支持重新采集指定的历史 Trigger 或 Build|P1|

首期建议覆盖以下业务领域。

|业务|监控范围|
|---|---|
|Branch|dev/dkms-7.2、dev/dkms-7.3|
|Graphics|bare-metal-pro-gfx|
|ROCm|bare-metal-rocm|
|Frameworks|bare-metal-rocm-frameworks|
|后续扩展|DRM-next、FWCI、SR-IOV、NOI、NPI|

#### Job 发现与复查规则

|能力|处理方式|输出|
|---|---|---|
|多分支监控|周期性检查配置范围内的 Trigger，从实际构建参数识别 Branch|当日各分支批次、业务 BUILD_ID、commit、触发时间|
|下游关联|从 Jenkins 上游记录匹配完整 Trigger 路径与构建号；关联不明的 job 单独列出|每个 Trigger 的 Job 与 Build 列表|
|完整性检查|对照本次运行的测试计划与调度记录，持续跟踪排队、运行、超时、中止项|已执行、未完成、缺失的配置，附采集范围与更新时间|
|重跑检测|在批次内按 Job 路径与 TEST_JOB_ID 识别配置，按 Build 号区分运行|每个配置的最新状态、全部运行与原始链接|
|单点复查|接受指定的 Trigger 或 Build 链接，重新采集对应结果|指定批次或构建的最新详情|

只有在可核实预期配置且调度窗口已关闭后，才将配置标记为缺失。计划不可得时，覆盖情况显示为未知。

### 6.2 测试结果采集（MVP）

MonitorAgent 应采集以下业务信息。

|数据层级|主要内容|
|---|---|
|Branch|分支名、commit、业务 BUILD_ID|
|Trigger|Trigger 名称、编号、执行时间、状态、链接|
|Pipeline|Pipeline 名称、测试类型、测试配置 ID|
|Build|Jenkins 构建号、执行状态、耗时、重跑历史|
|Environment|ASIC、GPU、SUT、OS、Kernel、Driver|
|Test Plan|测试计划、suite、测试范围|
|Testcase|用例名、状态、耗时、失败信息|
|Evidence|控制台日志、JUnit、artifact 与错误日志链接|

测试结果必须能区分以下状态：

- Passed（通过）
- Failed（失败）
- Skipped（跳过）
- Missing（缺失）
- Running（运行中）
- Aborted（中止）
- Not Built（未构建）
- Unknown（未知）

Trigger、Build、Testcase 各自记录原始状态。成功的构建也会采集测试报告。报告明确写零的项显示 0；报告不可读时说明原因与未知项。仅聚合数据保留来源计数，并注明哪些明细缺失。

保留 Jenkins 原始状态如 SUCCESS 与 UNSTABLE。一个 Build 可能 UNSTABLE 且同时包含通过与失败的用例。Build 状态与用例结果分开计数。

### 6.3 重跑检测与结果管理（MVP）

在同一 Trigger 内按测试配置跟踪最新状态，同时保留每次实际运行。重跑期间该配置显示为运行中，同时保留上一次已完成的结果。

|动作|配置计数|执行计数|明细变化|
|---|---|---|---|
|重复采集同一 Build|不变|不变|更新状态，补全报告与证据|
|Jenkins 中重跑同一配置|不变|加一|新旧 Build 均可查；当前统计用最新运行|
|对同一失败重跑 Agent|不变|不变|新增分析版本，保留原始测试结果|

### 6.4 Jenkins 执行异常分析（MVP）

系统应识别测试执行过程中的异常，包括：

|异常类型|典型场景|
|---|---|
|Trigger 问题|未触发、触发失败|
|调度问题|排队时间过长、资源锁超时|
|基础设施问题|Jenkins 节点故障|
|硬件问题|GPU、SUT 或 IPKVM 故障|
|网络问题|网络连通或文件下载失败|
|环境问题|OS、Kernel 或环境部署失败|
|Pipeline 问题|Pipeline 脚本报错|
|安装问题|驱动或测试包安装失败|

对于从未到达 Testcase 阶段的 Job，仍必须产出 Job 级异常分析。

Agent 从 Trigger 调度记录、Build 控制台与阶段日志中定位最后成功步骤与首个异常，引用原始日志并给出待查项。例如资源锁等待超时，应识别等待的资源与超时发生位置，建议先查资源占用与节点状态。

### 6.5 Testcase 失败分析（MVP）

利用当前运行的 JUnit 结果、用例日志与归档 artifact，Agent 分析每个失败。每条结果必须说明失败阶段、现象、候选分类、可能原因、依据、下一步排查与仍缺失的证据。

|字段|说明|首次交付|
|---|---|---|
|Failure Summary|失败现象摘要|MVP|
|Failure Stage|失败发生阶段|MVP|
|Issue Category|问题分类|MVP|
|Possible Cause|可能原因|MVP|
|Evidence|依据与原始证据|MVP|
|Known Issue|关联的现有问题|V1.1|
|Regression Status|历史对比结果|V1.1|
|Next Action|建议的下一步排查|MVP|
|Uncertainty|缺失信息与不确定性|MVP|

Known Issue 与 Regression Status 依赖现有问题与可比历史信息。首个版本不输出这两项判断；从未尝试过的匹配不得标为 Unmatched（未匹配）。

例如，IQE 打开 `bare-metal-rocm #7940` 下的 `hip-test` 时，显示如下。

|项目|示例|
|---|---|
|原始 Jenkins 报错|`hip-test failed in one or more phases (rc=1)`|
|当前可确认|至少一个 hip-test 执行阶段返回错误码 1|
|仍缺证据|具体失败的子用例、断言内容与对应日志|
|首查建议|打开用例详情定位失败阶段与子用例，再在归档日志中找首条失败断言|
|原始证据|[查看 Jenkins hip-test 用例](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/testReport/junit/mi100-verify/rock/hip_test/)|

该示例基于历史错误，说明期望的分析深度。仅有返回码不能确认是 Driver 问题。证据不足时，Agent 应说明缺什么、去哪查。若模型超时或返回无效输出，页面单独显示分析失败，IQE 仍可查看测试事实与其他用例的分析。

### 6.6 Agent 失败分类与排查建议（MVP）

每条分析关联到具体的 Build 或用例执行。Agent 先引用日志描述观察到的现象，再给出分类、可能原因与下一步检查。证据不足时归为 Unknown 并列出还需要的证据。模型调用失败时，分析记为失败，已采集的测试事实保留。

分类方案基于原 RSL Triage 业务经验；具体分类路径将通过内部评审确认。

```Plain Text
Failure
├── CI / Infrastructure
│   ├── Jenkins
│   ├── Pipeline
│   ├── Network
│   └── Environment
├── Hardware
├── Software
└── Unknown
```

### 6.7 基础测试统计（MVP）

|指标|计数规则|
|---|---|
|测试配置|按配置取最新关联 Build 的状态；按 Job、ASIC、OS 展示分布|
|Build 执行|每次实际执行计一次；保留中止与重跑记录|
|Testcase|当前批次按每配置最新运行的报告计通过、失败、跳过；无报告的配置单独列出|
|异常分类|Job 级异常与用例级失败分开计数；分析中、缺证据、分析失败的项单独列出|

若 10 个用例全部超时，MVP 显示 10 个失败用例，IQE 可按 Job、平台或分类筛选并逐条查看证据。V1.1 再用日志签名与运行环境判断其中哪些可能共享同一根因，同时保留每个受影响用例。

### 6.8 智能相似失败聚合（V1.1）

系统应基于错误信息、日志签名、失败阶段、测试用例与运行环境识别相似问题。

例如一个 Driver 问题导致多个 GPU 与 OS 上同样失败时，Dashboard 可显示一条聚合问题记录。

聚合结果应包含：

- 问题摘要。
- 受影响 Branch。
- 受影响 Job 与 Build。
- 受影响 ASIC 与 OS。
- 失败 Testcase 数量。
- 代表性证据。
- 全部关联失败明细。
- 建议处理方向。

IQE 可拆分与合并失败分组，避免不同问题被错误合并。

### 6.9 Known Issue 管理与智能匹配（V1.1）

#### 6.9.1 Known Issue 数据来源

- Azure DevOps 保存的查询。
- 可配置的业务过滤。
- IQE 手动添加的 Ticket。
- 历史确认的问题记录。

#### 6.9.2 管理需求

- 支持为不同 Branch、业务领域、测试范围配置多个查询。
- 支持手动添加、排除、恢复 Ticket。
- 支持更新 Ticket 状态与相关信息。
- 支持为每批分析保存 Known Issue 快照。
- 支持区分已关闭、处理中、已解决、已废弃的问题。

#### 6.9.3 Agent 匹配需求

Agent 基于以下维度做综合判断：

- 测试用例与子用例。
- 错误信息。
- 调用栈。
- ASIC 与 OS。
- Driver、Kernel、Firmware 版本。
- 历史 Ticket 的失败现象。
- Ticket 的修复版本与影响范围。

输出以下匹配结果。

|匹配结果|说明|
|---|---|
|Matched（已匹配）|证据支持与现有问题一致|
|Possible Match（疑似匹配）|存在相似特征，需人工确认|
|Unmatched（未匹配）|未找到符合条件的现有问题|
|Insufficient Evidence（证据不足）|当前证据不足|

### 6.10 Regression 识别（V1.1）

系统应将当前失败与可比历史运行分析对比。

|类型|含义|
|---|---|
|New Failure（新失败）|当前运行首次观察到的失败|
|Recurring Failure（重复失败）|历史已出现的同一失败|
|Suspected Regression（疑似回归）|可比历史版本通过、当前版本失败|
|Intermittent Failure（偶发失败）|相同条件下随机通过与失败|
|Reappeared Issue（复发问题）|已修复问题似又出现|
|Unknown（未知）|无有效基线|

Agent 应输出基线版本、当前版本、历史证据、影响范围与建议验证步骤。

对首次出现的失败，是否为产品回归必须结合版本、环境与历史运行共同判断。

### 6.11 智能 IQE 复核（V2.0）

**本模块是本项目重点建设的 Agent 能力。**

Agent 汇总失败分析、Known Issue 匹配与 Regression 判断，给 IQE 业务处理建议。

|场景|Agent 建议|
|---|---|
|已确认且可豁免的 Known Issue|Non-blocking（非阻塞）|
|疑似新 Driver 回归|Blocking（阻塞）|
|硬件异常|环境问题，建议重测|
|网络异常|基础设施问题，建议重测|
|测试脚本误报|应修正有效测试结果|
|偶发失败|建议重测并做历史对比|
|已关闭 Bug 复发|疑似回归，需复核|
|证据不足|Needs Review（待审查）|

智能复核早期阶段应保留人工确认。自动 Blocking 裁定、豁免权限与 Promotion 决策权限的条件待 IQE 评审。

IQE 工程师可以：

- 接受 Agent 建议。
- 拒绝 Agent 建议。
- 修改问题分类。
- 修改 Blocking 裁定。
- 批量处理相似失败。
- 关联或移除 Known Issue。
- 添加人工分析备注。
- 查看并回退历史变更。

### 6.12 测试统计与报告数据（按阶段）

系统需支持三类业务数据。

|数据类型|定义|
|---|---|
|Raw Results（原始结果）|Jenkins 原始运行结果|
|Reviewed Results（复核后结果）|IQE 复核后的有效结果|
|Report Data（报告数据）|最终报告使用的数据与统计|

MVP 中 A 团队交付 Raw Results。IQE 继续按现有流程复核，原始 Jenkins 结果与人工确认统计分别保留。后续增加复核功能时，每次调整的依据均保留。

以用户提供的业务场景为例：

|指标|原始数据|IQE 复核后（示例）|
|---|---|---|
|Failed|169|169|
|Blocking|137|17|
|Non-blocking|32|142|
|Needs Review|0|10|

上表复核后数字为示意数据。

对 Known Issue，业务裁定可改为 Non-blocking，同时保留 Fail 结果。

对确认的测试误报，IQE 可修正有效的 Pass / Fail 结果。

报告层保留独立调整统计的能力，记录原因、原始计算值、调整后值、修改人与修改时间。

示例中 17 Blocking、142 Non-blocking、10 Needs Review 合计仍为 169 Failed。业务裁定变化不影响 Jenkins 原始失败计数。

## 7. 数据存储与历史管理

### 7.1 业务数据库存储范围（MVP）

**用例定义描述"测了什么"；执行记录描述"某次运行产出什么结果"。** 同一用例在多个 Build 上运行时，每个结果都应保留供 IQE 复核。

|存储数据|主要内容|业务用途|
|---|---|---|
|批次与构建|Jenkins 实例、Trigger、Branch、业务 BUILD_ID、Job、Build 号、测试配置与环境|复现某版本实际运行的测试范围|
|用例定义|测试工程、suite、用例名、参数、来源标识|区分同名但参数组合不同的用例|
|每次执行|关联 Build、来源执行标识、状态、时间、耗时、错误、原始链接|查询全部可得的通过、失败、跳过记录|
|Agent 分析与证据|关联 build 或用例执行、分析状态、时间、模型与分析版本、结论、日志摘录、位置信息|复核当时的判断，跟踪重新分析后的变化|
|采集进度|最近采集时间、未完成任务、缺失明细、失败原因|服务重启后续传与补采|

### 7.2 用例历史查询与恢复（MVP）

支持按时间范围、Branch、业务 BUILD_ID、用例查询。例如 `rocgdb` 在同一配置下先通过、下一版本失败、重跑后又通过，数据库保留全部三次运行。重复采集同一 Build 只更新现有记录。对该失败重新分析时保留每个分析版本，执行计数仍为三。

采集中断后，系统从已保存的批次与进度续传未完成任务。Jenkins 暂时不可用时，现有记录仍可查询并带最近更新时间。仅分析失败时，分析可单独重试。

### 7.3 分阶段数据使用

|阶段|新增能力|需保留的证据|
|---|---|---|
|MVP|执行历史查询、重跑追溯、采集恢复|批次、构建、用例、分析版本、证据与进度|
|V1.1|历史对比、失败聚合、工作项匹配|对比基线、关联执行、分组明细、Ticket 快照|
|V2.0|人工复核、反馈、报告调整|原始值、调整值、原因、操作人、时间|

## 8. Dashboard 数据交付需求

A 团队负责数据采集、日志解析、分类规则与分析质量。C 团队负责 Dashboard 呈现、筛选与证据导航。

### 8.1 MVP 交付物

|Dashboard 模块|A 团队提供的数据|
|---|---|
|每日概览|日期、Branch、业务版本、Trigger 列表、运行进度|
|Trigger 概览|预期与实际配置、下游 Job 状态、重跑、覆盖缺口|
|测试矩阵|ASIC、OS、测试计划、Build、用例状态、执行历史明细|
|失败汇总|异常配置、异常执行、失败用例的计数与分类分布|
|失败详情|失败摘要、Agent 判断、关键日志、证据链接、建议排查步骤|

联调时提供字段说明与带版本的样例。双方必须确认试点清单、刷新节奏、调度结束条件、版本过滤、跳过统计、数据传输方式与证据访问权限。

### 8.2 后续扩展

|Dashboard 模块|A 团队提供的数据|建议版本|
|---|---|---|
|失败汇总|聚合后的失败问题|V1.1|
|Known Issues|现有问题及其匹配关系|V1.1|
|Regression|新失败与历史对比|V1.1|
|IQE Review|待复核记录与 Agent 建议|V2.0|
|Review History|人工变更记录|V2.0|
|Report Summary|复核后统计|V2.0|

### 8.3 数据追溯路径

Dashboard 应支持按以下层级钻取。

```Plain Text
Branch
  └── BUILD_ID / Commit
       └── Trigger
            └── Pipeline
                 └── Build
                      └── Testcase
                           ├── Agent Analysis
                           ├── Known Issue
                           ├── Review Decision
                           └── Jenkins Evidence
```

首个版本中，IQE 可从 Branch 钻取到 Agent Analysis 与 Jenkins Evidence。测试开始前即中止的任务可从 Job 或 Build 直接打开执行日志。Known Issue 与 Review Decision 随对应版本加入。

## 9. 非功能需求

|编号|需求|说明|
|---|---|---|
|NFR-01|准确性|测试事实与 Jenkins 原始数据一致|
|NFR-02|完整性|缺失数据与采集范围明确披露|
|NFR-03|可追溯|每条分析结果可追溯到原始证据|
|NFR-04|可解释|Agent 提供分类与裁定变化的依据|
|NFR-05|可恢复|采集或模型失败后支持独立重试|
|NFR-06|幂等|重复采集同一 Build 避免重复计数|
|NFR-07|可扩展|支持新 Branch、Job 与业务类型|
|NFR-08|可审计|人工变更与历史裁定保留|
|NFR-09|可用性|模型不可用时测试事实仍可用|
|NFR-10|数据访问控制|遵循 Jenkins、Azure 与模型服务的授权范围|

这些需求随相关能力一起验收。首个版本检查采集、分析、查询与 Dashboard 数据交付；Azure 集成后增加工作项访问检查；人工复核启用后增加变更审计检查。

## 10. 验收场景与标准

### 10.1 现有真实业务样本

|验收样本|验证内容|
|---|---|
|[Trigger #2116](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2116/)|91 个配置、93 次执行、重跑检测|
|[Trigger #2112](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2112/)|历史快照：59 成功、27 UNSTABLE、5 运行中|
|[Job #7940](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/)|8 个用例，5 通过 3 失败|
|Azure #41742|内核失败分类与证据|
|Azure #41472|构建未触发场景|
|Azure #41656|环境更新异常|
|Azure #41249|随机测试挂起|
|Jarvis Run #69|缺失、Blocking 与 Known Issue 统计|

这些记录作为历史验证基线；新项目实现后必须重复验收。

历史工作项可帮助 IQE 验证失败原因。Jarvis 的 Blocking 与 Known Issue 统计是后续版本的参考材料。

### 10.2 MVP 多分支与重跑统计

以 [Trigger #2116](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/trigger/2116/) 为例，IQE 在 Dashboard 选择 `dev/dkms-7.3` 与业务版本 `11037` 并展开下游 job。截至 2026-12-15 排查快照，按每配置最新运行对账应得到下表。

|Job|测试配置数|实际执行数|SUCCESS|UNSTABLE|ABORTED|
|---|---|---|---|---|---|
|bare-metal-pro-gfx|81|81|68|13|0|
|bare-metal-rocm|3|4|0|2|1|
|bare-metal-rocm-frameworks|7|8|3|4|0|
|**合计**|**91**|**93**|**71**|**19**|**1**|

两个配置各重跑一次，因此 91 个配置对应 93 次执行。展开 ROCm 下的 `mi100-rocm-rhel810` 应同时显示 #7934 与 #7940，而配置计数只计一次。

打开 [Build #7940](http://10.67.69.71:8080/job/amd-staging-dkms-sustaining-dGPU/job/daily-test/job/bare-metal-rocm/7940/) 应显示 8 个用例、5 通过 3 失败。IQE 可逐条打开 `rocrtst`、`rocgdb`、`hip-test` 的失败详情，核对原始报错文本、分析依据与首查步骤。

**对账规则** · 状态列按配置对账：71 + 19 + 1 = 91。执行计数按 Build 对账：81 + 4 + 8 = 93。对账使用同一时点快照；后续重跑另行记录。

### 10.3 验证 Agent 准确率

MVP 重点验证 Agent 对 Jenkins 执行异常与 Testcase 失败的分类是否准确。从真实 RSL 测试批次中分别抽样两类异常并分开度量，避免大量用例失败掩盖 Job 级异常的误判。

**建议验证方法** · A 团队保留每条异常的首次分析结果与原始证据。IQE 独立从同一批日志判断失败类别，再与 Agent 分类逐条对比。重复采集或重新分析同一记录只计一次。

**失败分类准确率 = Agent 与 IQE 一致的条数 ÷ IQE 能明确分类的条数 × 100%。**

当 IQE 能明确分类某条时，Agent 结果为 Unknown、无输出或分析失败均计为未命中。IQE 也无法确认的记录单独列为待验证，注明缺失证据。若无可确认记录，显示"尚不可评估"。

例如抽样 20 条用例失败，IQE 可确认 18 条。若 Agent 一致 15 条、误判 2 条、1 条无输出，准确率为 15 ÷ 18 ≈ 83.3%，另 2 条列为待验证。此例仅说明计算方法。

评审时还应列出抽样范围、样本量、误判明细与证据链接。其他质量指标按阶段评估如下。

|指标|评估目标|阶段|
|---|---|---|
|数据采集准确性|对照 Jenkins 验证|MVP|
|下游配置覆盖|对照实际调度与测试计划验证|MVP|
|失败分类准确性|与人工复核结果对比|MVP|
|证据有效性|IQE 能从引用导航到对应 build 与原始报错文本|MVP|
|排查建议有用性|IQE 能按建议执行下一步检查|MVP|
|相似失败聚合质量|与人工分组对比错误合并与遗漏|V1.1|
|Known Issue 匹配准确率|与已确认 Ticket 对比|V1.1|
|Regression 识别准确率|与历史版本及人工结论对比|V1.1|
|错误豁免数量|重点关注真实阻塞问题被错误降级|V2.0|
|Agent 建议采纳率|IQE 接受建议的比例|V2.0|
|人工复核耗时|对比采用 Agent 前后的工作量|MVP 建立基线，之后持续对比|

样本量、分类粒度与准确率验收阈值待 IQE 与 A 团队评审确认。

> （注：原文部分内容由豆包工作 AI 生成）