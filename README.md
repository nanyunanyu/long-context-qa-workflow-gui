# 长上下文 QA 生产控制台

新版由 Docker Compose 启动，在浏览器中管理采集、出题、独立评测和交付。关闭页面不影响后台生产。新版使用独立工作区，不读取旧版密钥或任务。旧版桌面端源码和 [使用说明](README.desktop.md) 保留在仓库中。

## 首次启动

在仓库根目录执行以下命令。需要 Docker Compose v2。首次构建会安装依赖并缓存两个分词器。

```sh
docker compose up -d --build --wait
docker compose ps
```

打开 [本机控制台](http://127.0.0.1:18767/)。第一次先选 **离线试跑 → 核对配置 → 启动批次**。默认目标为四条。回放使用合成材料和固定判断，默认应得到四条合格成品，另有一条临界、一条争议、一条淘汰。回放与正式库分开，可在成品库点击「查看离线回放」。运行中可关掉页面再打开。

在批次详情选择一条样本。点 E1、E2 跳到正文中的两处证据，再切到「8 次作答」和「消融复核」。从批次详情下载全批，或在成品库勾选跨批样本。

## 正式生产前的设置

1. **服务商**　填写兼容 OpenAI 的 API 根地址，例如以 /v1 结尾的地址。选择 Chat Completions 或 Responses，填写密钥和共享并发上限。密钥保存后不回显，地址不变时留空保留。容器内 localhost 指向容器自身，Docker Desktop 上的宿主机服务可用 host.docker.internal。
2. **模型目录**　拉取目录或手动添加模型。按服务商配置填写窗口、最大输出预留、分词器、工具调用和推理能力。价格单位为人民币元每百万输入或输出 tokens。计费估算使用接口返回的用量。视觉能力只作登记，当前链路处理文本。
3. **角色绑定**　分别选择需求解析、联网检索、材料审核、出题、独立评测、作答判分和复验模型。可统一绑定再逐项调整。检索、出题需要工具调用。独立评测锁定本批模型和参数，其他角色可配备用模型。测试按钮会保存设置并调用真实接口。
4. **联网搜索**　支持 Brave Search 和开启 JSON 输出的 SearXNG。填写完整搜索端点并测试。未配置搜索时可以从材料库导入本地文件，创建批次时选择本地材料。使用表单时可跳过需求解析模型。

**材料会发送到所绑定的模型服务商。** 请只使用有权处理和交付的文档，核对授权范围。AI 对许可的判断仅供筛选。网页下载仅接受公开 HTTP/HTTPS 地址，重定向重新检查来源。筛选日期时会跳过无法确认发布时间的结果。本地支持带文本层的 PDF、HTML、UTF-8 Markdown 和 TXT，每份最多 25 MiB，PDF 最多 500 页，无 OCR。正文按去除空白后的摘要去重，同一批不重复抽取。多份本地材料按所选顺序组包，建议同主题一起提交。

## 批次与质检

点「新建批次」，用自然语言解析、手填或套用模板。右侧表单自动保存草稿，最终按核对后的表单执行。默认完整生产，正文下限为 16,000 tokens，与模型窗口分别设置。可在来源规则设置域名、时间和文件类型。材料审核以强制条件筛选，按优先条件的满足比例评分，忽略项不计分。超过模型窗口的材料不截断用于正式评测。

| 模式 | 停止条件 |
| --- | --- |
| 按成品数量 | 达到合格目标。临界、隔离、淘汰、失败不占合格名额，自动补产 |
| 按材料包数量 | 处理完指定数量，保留实际合格产量 |
| 持续生产 | 持续寻找新材料，直到暂停、停止或触发限制 |

高级设置可选择仅采集、仅出题、运行至判分、完整生产。提前停止时按该阶段结果计数。阶段完成后选择仅续跑已有候选，或勾选自动补产并填写目标。暂停可恢复，停止保留已交付成果并结束调度。已发出的请求可能仍会计费。人工打回会影响后续导出，不会重新启动已结束批次。

每道题检查答案格式和证据原文，允许修订一次。独立作答不含金标、出题历史和工具。0/8 复验题目与判分，1–3/8 进入消融，4/8 临界归档，5–8/8 淘汰。零分复验通过且无改判时同样进入消融。分别用空材料、前约三分之一字符和全文测试。异常组各追加两次，复核后入库、淘汰或隔离。

## 消耗与故障

- 材料包、模型调用次数、金额和运行时长默认不限。设置预算时要补全价格。每次模型调用先按预计输入与预留输出占用额度。缺失用量或请求结果未知时按预留额度控制后续请求。没有包含搜索费、缓存折扣或阶梯价格，最终以服务商账单为准。
- 按批次优先级分配后续任务，共享服务商并发上限。用量页展示最近 500 次调用，支持按批次查看、识别重试和备用模型。总览统计正式批次，独立配置测试和需求解析另记在用量页。
- 未知结果默认额外重试三次，原请求可能已成功计费。重启时等待租约过期（约 45 秒），按请求指纹复用已成功的回复。限流时降低并发，持续失败时冷却或暂停。联网连续三轮未获得合格材料后暂停，可在续跑时修改来源。后台异常可用 `docker compose logs --tail 100 api worker agent` 检查。
- 正式生产前建议用少量目标和调用上限验证所选模型、价格、许可与搜索接口。不要在运行中改动模型绑定或密钥。

## 导出格式 v1

JSONL 为 UTF-8，每行一条已通过的样本。以 id 关联 ZIP 清单，batch 表示所属批次，demo 标记离线回放。context 为合并正文，question、options、answer、reason 为题目与答案。evidence 和 spans 一一对应，偏移按 Unicode 码点从零开始，左闭右开。sources 包含文档标识、名称、来源、许可与时间。correct_count 为复验后的正确次数。

ZIP 根目录含 manifest.json，各样本目录含 sample.json、context.md、inspection.json（逐轮作答、判分、消融与复核）、quality.md、source/ 原文件及 converted/ 转换文本。打回或隔离的样本不会导出。两次导出之间若有新成品或打回，批次清单可能变化。

## 部署和备份

默认只绑定 127.0.0.1。按需将 .env.example 复制为 .env。远程部署设置 LCQA_BIND 和 LCQA_PASSWORD，未设置密码时非本机绑定会拒绝启动。建议置于 HTTPS 反向代理后，代理对 /api/events 关闭缓冲。即使反向代理访问本机端口也要配置访问密码。更换配置后执行 `docker compose up -d --wait`。

PostgreSQL 命名卷保存任务、材料正文、配置与用量。LCQA_DATA 默认为仓库下的 .studio/data，保存原文件及自动生成的 .vault。若设置 LCQA_SECRET，须另行安全保管，不能仅凭数据库恢复密钥。例行停机用 `docker compose stop`。不要删除数据库卷。

默认目录下可这样备份，备份文件包含敏感数据，请妥善保管。

```sh
mkdir -p .studio/backups
stamp=$(date +%Y%m%d-%H%M%S)
docker compose stop api worker
docker compose exec -T db pg_dump -U lcqa -Fc lcqa > ".studio/backups/$stamp.dump"
tar -C .studio/data -czf ".studio/backups/$stamp.files.tar.gz" .
docker compose up -d --wait
```

在一个**全新、空白**的部署中恢复。先配置原来的密钥环境，设置 stamp 为备份前缀，并把备份放在 .studio/backups 下。

```sh
mkdir -p .studio/data
tar -C .studio/data -xzf ".studio/backups/$stamp.files.tar.gz"
docker compose up -d db --wait
docker compose exec -T db pg_restore -U lcqa -d lcqa --exit-on-error < ".studio/backups/$stamp.dump"
docker compose up -d --build --wait
```

恢复后未结束的任务会继续生产。自定义 LCQA_DATA 时同步修改上述路径。

## 开发

- [Vue 控制台](studio/web/src/) 使用 Vue 3、TypeScript、Tailwind CSS 和 SSE。运行 `cd studio/web && npm ci && npm run build` 可执行类型检查与生产打包。Vite 开发服务器代理到 127.0.0.1 的 19502 端口。
- [FastAPI 与工作进程](studio/api/lcqa/) 分离接口、调度、材料、模型网关、质检、导出。PostgreSQL 事务保护名额和调用计费。[Pi SDK 服务](studio/agent/) 仅通过内部 WebSocket 管理单次会话，检索与出题独立运行，模型凭据保留在 Python 服务。
- 在 Python 3.12 虚拟环境安装 `python -m pip install -r studio/api/requirements.txt pytest`。运行 `PYTHONPATH=studio/api python -m pytest studio/api/tests -q`。集成测试需显式提供 LCQA_TEST_DATABASE_URL，使用独立测试数据库和临时 schema。运行 `cd studio/agent && npm ci && LCQA_AGENT_HOST=127.0.0.1 npm start` 并设置测试环境 AGENT_URL 为 `ws://127.0.0.1:8091` 可包含 Pi 工具链测试。外部模型、搜索与网页响应由测试替身提供。
