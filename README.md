# Deep Research Agent

基于 LangGraph 构建的多智能体深度研究系统，支持复杂问题的任务规划、多轮检索、证据整合与结构化报告生成。

## 项目简介

Deep Research Agent 是一个自动化深度研究系统，能够：

- **智能澄清**：通过多轮对话理解用户真实需求
- **任务规划**：自动分解复杂问题为可执行的子任务
- **并行研究**：多个子代理并行执行检索和信息抽取
- **证据整合**：压缩和提炼研究发现，生成结构化报告

### 核心特性

- **多智能体协作架构**：Supervisor-Worker 模式，Supervisor 负责规划和调度，Worker 执行具体研究任务
- **状态驱动运行时**：Planning → Researching → Evaluating 状态机驱动流程
- **上下文工程**：Map-Reduce 压缩长文本，Reflections 机制优化上下文质量
- **执行追踪**：完整的事件日志和 Checkpoint 持久化

## 快速开始

### 环境要求

- Python 3.10+
- Node.js 18+ (前端开发)

### 安装依赖

```bash
# 后端依赖
pip install -r requirements.txt

# 前端依赖
cd frontend && npm install
```

### 配置环境变量

项目使用 `.env` 文件管理 API keys 和敏感配置：

```bash
# 1. 从模板创建 .env 文件
cp .env.example .env

# 2. 编辑 .env 文件，填入你的 API keys
# LLM 配置
LLM_MODEL=mimo-v2.5-pro
LLM_BASE_URL=https://token-plan-cn.xiaomimimo.com/v1
LLM_API_KEY=your_llm_api_key_here

# 搜索 API Keys
SERPAPI_API_KEY=your_serpapi_key_here
TAVILY_API_KEY=your_tavily_key_here

# 网页抓取
FIRECRAWL_API_KEY=your_firecrawl_api_key_here
```

**注意**: `.env` 文件包含敏感信息，已被 `.gitignore` 忽略，不会提交到版本控制。

### 运行方式

#### 1. CLI 模式

```bash
# 基本用法
python main.py "你的研究问题"

# 指定参数
python main.py "RAG在企业知识库中的应用" \
  --model qwen3:32b \
  --max-iterations 3 \
  --num-results 5 \
  --output-dir outputs
```

#### 2. Web 服务模式

```bash
# 启动后端服务
python -m uvicorn Server:app --host 0.0.0.0 --port 8000

# 开发模式启动前端（另一个终端）
cd frontend && npm run dev
```

访问 http://localhost:5173 查看前端界面。

## 项目结构

```
deepresearch/
├── main.py                 # CLI 入口
├── Server.py               # Web 服务入口
├── config.py               # 配置管理
├── utils.py                # 通用工具函数
├── .env                    # 环境变量 (API keys)
├── .env.example            # 环境变量模板
│
├── core/                   # 核心模块
│   ├── __init__.py
│   ├── engine.py           # LangGraph 工作流
│   ├── state.py            # 状态定义 (TypedDict)
│   ├── prompts.py          # Prompt 模板
│   └── trace.py            # 事件追踪管理器
│
├── tools/                  # 工具模块
│   ├── __init__.py
│   └── registry.py         # 工具定义 (搜索、摘要、写文档等)
│
├── agents/                 # Agent 实现
│   ├── __init__.py
│   └── child_agent.py      # 子任务 Agent
│
├── backend/                # FastAPI 后端
│   └── app/
│       ├── api/            # REST API 路由
│       ├── models/         # Pydantic 数据模型
│       └── services/       # 业务逻辑服务
│
├── frontend/               # React 前端
│   └── src/
│       ├── components/     # UI 组件
│       ├── hooks/          # React Hooks
│       ├── pages/          # 页面组件
│       └── services/       # API 调用封装
│
├── outputs/                # 运行时输出目录
│   └── task_NNNN/          # 每次任务的输出
│       ├── traces/         # 事件日志
│       └── report.md       # 研究报告
│
└── tests/                  # 测试文件
```

## 核心架构

### 工作流程

```
用户问题
    ↓
[Clarify] ←→ 用户交互（多轮澄清）
    ↓
[Brief Write] → 生成研究 Brief
    ↓
[Macro Plan] → 生成研究计划
    ↓
[Research] ←→ [Compress] （循环执行）
    │               ↑
    └─ 子代理并行研究 ─┘
    ↓
[Summary Write] → 生成最终报告
```

### 状态机驱动

Research 节点采用状态机驱动：

```
Planning → (think_tool: 生成子任务) → Researching
    ↑                                      ↓
    └── (think_tool: 评估) ←── Evaluating ←┘
                                          ↓
                                    Summary Write
```

### 数据流

```
CLI/Web 请求
    ↓
RunManager (后台线程)
    ↓
run_deep_research()
    ↓
TraceManager.emit() → events.jsonl + EventBroadcaster.publish()
    ↓
Async SSE 队列 → 浏览器 EventSource
```

## 配置说明

### LLM 配置

在 `config.py` 中配置默认模型：

```python
@dataclass
class LLMConfig:
    model: str = "mimo-v2.5-pro"
    temperature: float = 0.1
    base_url: str = "https://token-plan-cn.xiaomimimo.com/v1"
    api_key: str = ""  # 通过环境变量或参数传入
```

### 研究配置

```python
@dataclass
class ResearchConfig:
    max_iterations: int = 3      # 最大迭代轮数
    child_max_steps: int = 6     # 子代理最大步骤数
    num_results: int = 5         # 每次搜索结果数
```

## 工具列表

| 工具名称 | 功能描述 |
|---------|---------|
| `tavily_search` | Tavily 搜索引擎 |
| `serpapi_search` | SerpAPI 搜索引擎 |
| `summarise_note` | 网页内容摘要和提取 |
| `write_word` | 生成 Markdown 文档 |
| `think_tool` | 反思和计划更新 |
| `cli_ask_user` | CLI 用户交互 |

## 开发指南

### 添加新工具

在 `tool.py` 中定义新工具：

```python
@tool
def my_new_tool(input: str) -> dict:
    """工具描述"""
    # 实现逻辑
    return {"result": "..."}
```

然后在 `build_langchain_tools_by_names()` 中注册。

### 自定义 Prompt

在 `prompt_template.py` 中修改或添加新的 prompt 模型。

### 扩展 Agent

在 `agents/` 目录下创建新的 Agent 实现。

## 测试

```bash
# 工具 Schema 测试
python tests/test_tool_schema.py

# CLI 功能测试
python main.py "测试问题" --mode deepresearch --max-iterations 1
```

## 技术栈

- **后端**: Python, FastAPI, LangGraph, LangChain
- **前端**: React 19, TypeScript, Vite, Tailwind CSS
- **LLM**: 支持 Ollama (本地) 和 OpenAI 兼容 API
- **搜索**: Tavily, SerpAPI
- **网页抓取**: Crawl4AI

## 许可证

MIT License
