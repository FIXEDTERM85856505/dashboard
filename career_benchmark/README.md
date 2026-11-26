# 建筑职业 AI 对话离线批处理脚本

`career_benchmark` 只提供本地批量运行能力，不包含网页、FastAPI 服务或部署入口。唯一主入口是 `run_chat_batch.py`：它循环处理问题，并按照主项目后端的 Cora 对话逻辑和混合 RAG 生成结果文件。

## 独立边界

- 唯一案例语料是 `data/current_profiles.json`，当前固定包含 P001-P071 共 71 条案例。
- 批量问题默认读取本目录的 `data/construct-career-benchmark.xlsx`，不依赖仓库外部文件。
- 模型配置固定读取本目录的 `llm_providers.json`，密钥只从本目录 `.env` 或进程环境变量读取。
- 运行代码不读取数据库，不读取或导出其他 profile 文件，也不提供 `--profiles` 覆盖入口。
- 主应用的 `backend` 与 `src` 不导入本目录；自动测试会校验双向隔离边界。

## 后端一致性

批处理脚本与主项目后端保持一致的处理包括：身份与领域系统提示词、提示词注入检测、单条消息 4000 字符限制、长历史裁剪、周期性身份提醒、用户画像拼装、测验结果拼装、检索查询构造、profile RAG 文档格式、模型调用参数，以及 OpenAI/OpenAI-compatible、Anthropic、Google 三类供应商路由。

`hybrid_rag.py` 和 `llm_providers.json` 与主项目后端保持逐文件一致；测试还会对关键聊天函数和检索查询函数执行 AST 一致性检查。批处理层新增的内容仅限问题循环、失败重试、断点续跑和结果写入。HTTP 路由、IP 限流、在线会话、Cookie 和数据库属于网页服务层，不参与该脚本。

案例数据是唯一有意设置的来源差异：主项目从数据库读取，批处理脚本固定且只读取 `data/current_profiles.json`。

## RAG 流程

1. BM25 对案例文本进行词法倒排召回，默认 Top 30。
2. Qwen3-Embedding-0.6B 生成归一化向量，并通过 cosine HNSW 召回 Top 30。
3. RRF 仅按两路排名进行倒数排名融合，默认 `k=60`，形成 Top 30 精排池。
4. Qwen3-Reranker-0.6B 使用 Sentence Transformers `CrossEncoder` 对候选逐对打分。
5. 默认返回 Top 8 案例，作为 Cora 系统提示词中的只读证据。

默认模型为 `Qwen/Qwen3-Embedding-0.6B` 和 `Qwen/Qwen3-Reranker-0.6B`。HNSW 索引按案例内容、embedding 模型和索引参数生成指纹并持久化；案例或配置变化时自动重建。

## 安装

在包含 `career_benchmark` 目录的父目录执行：

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r career_benchmark\requirements-rag.txt
Copy-Item career_benchmark\.env.example career_benchmark\.env
```

在 `career_benchmark/.env` 中只填写所选聊天模型对应的 API Key。本地 embedding 和 reranker 不需要 API Key。两个 0.6B 模型首次运行时会下载到本机；建议使用 CUDA GPU，CPU 也可运行。

在 `.env` 中选择运行模式：

```dotenv
# 原 Cora 对话逻辑，不检索案例，也不加载两个 Qwen 0.6B 模型
RAG_ENABLED=false

# 原 Cora 对话逻辑 + BM25/HNSW/RRF/Qwen 混合 RAG
RAG_ENABLED=true
```

命令行的 `--rag-enabled` 或 `--no-rag` 会覆盖本次运行模式。例如：

```powershell
python career_benchmark\run_chat_batch.py --model gpt-4o-mini --no-rag
```

## 批量 AI 对话

仅校验 40 道问题和固定案例文件，不加载 Qwen 模型、不调用聊天 API：

```powershell
python career_benchmark\run_chat_batch.py --validate-only
```

执行全部问题：

```powershell
python career_benchmark\run_chat_batch.py --model deepseek-v4-flash --rag-device cuda
```

小批量、重复运行和断点续跑：

```powershell
python career_benchmark\run_chat_batch.py --model gpt-4o-mini --question-id Q01,Q02 --runs 3 --output-dir career_benchmark\outputs\chat-trial
python career_benchmark\run_chat_batch.py --model gpt-4o-mini --question-id Q01,Q02 --runs 3 --output-dir career_benchmark\outputs\chat-trial --resume
```

可通过 `--user-profile profile.json` 和 `--quiz-result quiz.json` 向整批问题注入与线上对话相同的用户画像和测验结果结构。输出目录包含 `chat_results.csv`、`chat_results.jsonl` 和 `chat_run_manifest.json`；失败项会保留并返回非零退出码，修复后可用 `--resume` 重试。

每条结果会记录 `temperature`、`top_p`、`max_tokens`、`seed`、`model_id`、`api_access_date`、`provider`、`provider_adapter` 和 `reply_rule`。`api_access_date` 为 UTC ISO 8601 时间；`provider_default` 表示该参数未由脚本显式发送，实际值由 API 供应商决定。

## 测试

```powershell
python -B -m unittest discover -s career_benchmark\tests -v
```
