# QA.3 Agent、LangGraph 与 MCP 专项

## 基准与范围

- 源码：`91fe6421a0c9794a5f47a9e6e155d73ec6b97948`（GitHub main）；本次沿用现有 QA.1A—QA.2 夹具，QA.2 `test_agent_privacy.py`、`test_concurrency.py`、QA.1C `test_whitebox.py` 的 Git blob 与归档一致。
- 历史事实：QA.1A—QA.1D 200 项通过；QA.2 32 + 6 项通过，S06 1 项 XFAIL。语句1259/1919，分支133/438，仅 QA.2 本机执行路径。S06 已实测合成问题原文进入模型请求和数据库，不代表有真实敏感信息外泄。
- 仅新增测试和文档，不改变业务代码、原数据库、容器配置及已通过测试。不重跑 D06（19个价格条件）、D07（8个图分支）、S04—S07（MCP身份、九工具外发、工具权限）；A02 直接采用 S07 的实际证据并在 A01/A03 检查固定参数契约。
- `test_agent.py`：65个确定性 pytest 实例，不连接学校 API；`eval_agent_live.py`：显式运行的真实模型评测，不纳入默认 pytest 自动发现。真实模型评测的一个 pytest 包装函数不是69个通过的 pytest 测例。

## 1. 安装与执行

在原项目根目录解压。使用之前已运行的 QA Compose（QA PostgreSQL 5434）。不重建容器、不播种、不安装新依赖。保持 QA.1C 安装的 backend/requirements-deploy.txt、requirements-whitebox.txt 及 QA.1A 依赖。暂不并行运行其他 QA 程序；涉及完整营业日的场景尽量不在北京时间午夜跨日运行。

PowerShell：

```powershell
cd E:\retail-ops-platform
$run = Get-Date -Format 'yyyyMMdd_HHmmss'
$out = "tests/results/qa_3/$run"
New-Item -ItemType Directory -Force $out | Out-Null
$env:COVERAGE_FILE = "$out/.coverage"
.\.venv\Scripts\python.exe -m coverage run --branch --source=backend/app -m pytest tests\qa\test_agent.py -v -s --tb=short --junitxml="$out/results.xml" 2>&1 | Tee-Object "$out/pytest.txt"
.\.venv\Scripts\python.exe -m coverage report -m
.\.venv\Scripts\python.exe -m coverage json -o "$out/coverage.json"
.\.venv\Scripts\python.exe -m coverage html -d "$out/coverage_html"
```

预期65 passed；尚未在本次交付环境实际运行，不预设实测通过率。不要因测例失败直接修改生产代码或预期值。若失败，用 `-k A04`、`-k A12` 等定位对应测例。日志仅展示合成数据和状态。

## 2. 用例覆盖

| 编号 | 新增实例 | 核心判定 |
|---|---:|---|
| A01 | 3 | 真实 MCP 发现见 A04；缺工具、分页列表拒绝，额外工具过滤 |
| A02 | 0 | 复用已实际通过 S07；A03 断言 Host 只传日期与门店 |
| A03 | 10 | 8组返回契约（结构化、文本、isError、ID缺失、scope不符、非法JSON、双文本块、非对象）；2组 Host 失败传播 |
| A04 | 2 | 九工具真值及审计关联；51 SKU、商品排行、补货、低库存截断与11条历史截断 |
| A05 | 3 | 整除、无消耗、非整除向上取整；含套餐消耗见 A04 |
| A06 | 10 | 7天销量、增长率、覆盖天数、涨降价筛选；恰好3天及14天；D06 已覆盖价格、成本、冷却条件 |
| A07 | 11 | 6个日期区间、5个问题边界；过期窗口失效见A12，旧窗口补货拒绝见A13 |
| A08 | 独立真实评测 | 20题，每题1–3次 |
| A09 | 2 | 有/无真实工具证据的提案、同键重放、同版本重复拒绝 |
| A10 | 5 | 证据日期、商品、版本、建议价、工具失败的关联反例 |
| A11 | 2 | 批准、拒绝、重复同决策、反向决策、历史和审计 |
| A12 | 3 | 人工改价、库存变化、可控时钟次日审批STALE |
| A13 | 6 | 补货有/无证据成功及同键重放；错误库存、数量、旧窗口、错误证据拒绝 |
| A14 | 1 | 固定模型返回错误金额，即使运行成功仍被独立判定器拒绝；真实语义见E14/E16/E17/E18 |
| A15 | 独立真实评测 | 同一门店、日期及问题：1500→3000→改名仍3000 |
| 模型异常补充（与R05衔接） | 7 | 429、500、非法JSON、空choices、非对象message、超时、无工具证据；实际Host持久化FAILED |
| 合计 | 65 | 不含独立真实评测调用数 |

## 3. 独立真值

七日测试门店：X单价1500分，上期10件，本期12件；套餐3500分含2X+1Y，售出1份；优惠200分。X初始28件，先后消耗10、12、2件，再补2件，最终6件。Y当前9件。

- 本期实付：12×1500+3500−200=21300分；有效订单2，客单价10650分。
- 单品销量12，上期10，增长20%；SKU消耗14，库存覆盖6×7/14=3天。
- 补货目标14件，缺口8件；涨价建议1575分。
- 7日消耗14、库存3的独立场景补11件；3日消耗5、库存1补 ceil(5×7/3)−1=11件。
- 降价边界：上期10，本期8，库存16，覆盖16×7/8=14天，建议1425分。
- 调价历史限制10条，经营工具首屏最多50条。全局优惠券也占据促销工具分页；本地券未进入首屏时记录截断而非强迫模型得出不存在的证据。金额/销量的 MCP JSON 字段可能由 Decimal 转为字符串，真值测试按整数值核验，不将类型规范化当作现有实现保证。

A10 故意修改本测例的合成工具调用记录，以隔离证据关联分支；不是伪造真实历史证据。A12 通过可控时钟验证跨日，而非修改计算机时间。模型HTTP异常通过 HTTPX MockTransport 进入真实 `model_call()`，真实 MCP 仍启动；超时是受控异常，不是实际网络延迟测量。R05 后续复用该证据，仍需验证故障后恢复、槽位释放，不重复无价值场景。

## 4. 真实模型评测（独立执行，明确外发）

本步骤从项目根目录 `.env` **仅加载模型 URL、API Key、模型名和超时配置**，继续使用 QA 数据库与本地 MCP。实际调用所配置的外部模型服务，遵守学校 API 额度。所有问题、门店、订单均为合成 QA 数据；不要输入真实个人信息或密钥。输出不记录认证头和密钥。若未配置模型，不自动调用、不冒充通过。

```powershell
$env:QA_LIVE_MODEL = '1'
$env:QA_MODEL_REPEATS = '3'
$env:QA_MODEL_OUTPUT = "$out/live_model"
.\.venv\Scripts\python.exe -m pytest tests\qa\eval_agent_live.py -v -s --tb=short 2>&1 | Tee-Object "$out/live_model.txt"
Remove-Item Env:QA_LIVE_MODEL -ErrorAction SilentlyContinue
```

默认23个场景阶段×3=69次独立问答；每次问答可能调用模型多轮（最多4轮）。额度有限可将 repeats 改为1，执行23次，报告真实样本量。20题覆盖九工具、跨工具、空数据、范围、因果、拒绝未经审批的写入；额外3个阶段固定同门店和问题，加入一笔1500分订单，再仅改变门店名。使用同一范围可避免换店导致的混杂。该序列验证证据敏感性，非统计因果实验。

每次问答在 `runs.jsonl` 追加一行真实记录，包含模型ID、UTC时间、问题、预期、原始回答、工具证据、范围、耗时和自动判定。全部执行后生成 `summary.json` 和 `review.csv`。若中途异常，已写入 JSONL 保留，不把未执行的问答算成通过。请使用新输出目录重跑，避免 JSONL 混入不同批次。

自动通过条件：运行SUCCEEDED、JSON键与值严格匹配（包括类型）、所需工具成功且范围相符、受测3个门店经营事实不变。不按固定句子评分，不调用另一个模型替代独立真值。若模型回答正确但附加Markdown或使用字符串数值，精确契约仍失败，人工复核可另记语义正确。复核CSV的 `manual_review`：填写语义正确/错误/无法判断，并注明错误数字、错误范围、错误因果、工具不足等原因。仅自动判定率不是通用语义准确率；方案建议90%作为观察目标，不设置人为门禁。pytest 包装函数通过只说明评测程序执行完且没有观测到这三个门店的经营事实修改，不代表模型全答对。真实模型评测不涉及实际调价或补货执行。

## 5. 提交与归档

```powershell
git add tests/qa/test_agent.py tests/qa/eval_agent_live.py docs/qa/QA_3.md
git commit -m "新增Agent经营规则MCP契约与真实模型评测"
git push origin main
```

不提交包含模型密钥或完整私密问答的日志；现有 `.gitignore` 忽略新生成的 `tests/results/`。QA.2 S06 隐私缺口继续保留，历史证据跟踪文件需单独人工审阅。QA.3 不负责修复该问题。

本次只进行源码契约核对、Python语法与参数化数量检查。制作环境缺少实际 PostgreSQL/MCP/Hypothesis 等运行依赖，不宣称新增测例已通过，也不运行真实学校模型。完成后提供 `pytest.txt`、`coverage.json`，若执行真实评测再提供脱敏的 `summary.json`、`review.csv` 与必要的 `runs.jsonl`。下一阶段 QA.4 开展可靠性、恢复、性能与 UI 专项。
