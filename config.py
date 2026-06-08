"""配置管理模块

集中管理项目的默认配置，避免硬编码。
使用 .env 文件管理敏感信息（API keys 等）。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from dotenv import load_dotenv

# 加载 .env 文件
_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
else:
    # 尝试加载 .env.example 作为默认值
    _example_path = Path(__file__).parent / ".env.example"
    if _example_path.exists():
        load_dotenv(_example_path)


@dataclass
class LLMConfig:
    """LLM 配置"""
    model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "mimo-v2.5-pro"))
    temperature: float = 0.1
    base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://token-plan-cn.xiaomimimo.com/v1"))
    api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))


@dataclass
class SummaryLLMConfig:
    """Summarise LLM 配置"""
    model: str = field(default_factory=lambda: os.getenv("SUMMARY_MODEL", "Qwen/Qwen3-8B"))
    temperature: float = 0.1
    top_p: float = 0.8
    base_url: str = field(default_factory=lambda: os.getenv("SUMMARY_BASE_URL", "https://api.siliconflow.cn/v1"))
    api_key: str = field(default_factory=lambda: os.getenv("SUMMARY_API_KEY", ""))


@dataclass
class SearchConfig:
    """搜索 API 配置"""
    serpapi_key: str = field(default_factory=lambda: os.getenv("SERPAPI_API_KEY", ""))
    tavily_key: str = field(default_factory=lambda: os.getenv("TAVILY_API_KEY", ""))
    firecrawl_key: str = field(default_factory=lambda: os.getenv("FIRECRAWL_API_KEY", ""))


@dataclass
class ResearchConfig:
    """研究任务配置"""
    max_iterations: int = 3
    child_max_steps: int = 6
    num_results: int = 5
    max_main_rounds: int = 3


@dataclass
class OutputConfig:
    """输出配置"""
    output_dir: str = field(default_factory=lambda: os.getenv("AGENT_OUTPUTS_DIR", "outputs"))
    trace_dir: str = field(default_factory=lambda: os.getenv("AGENT_TRACE_DIR", "outputs/traces"))
    output_docx_name: str = "agent_result.md"
    trace_enabled: bool = True


@dataclass
class AppConfig:
    """应用总配置"""
    llm: LLMConfig = field(default_factory=LLMConfig)
    summary_llm: SummaryLLMConfig = field(default_factory=SummaryLLMConfig)
    search: SearchConfig = field(default_factory=SearchConfig)
    research: ResearchConfig = field(default_factory=ResearchConfig)
    output: OutputConfig = field(default_factory=OutputConfig)

    # 默认工具列表
    default_tools: List[str] = field(
        default_factory=lambda: ["tavily_search", "summarise_note", "write_word", "think_tool"]
    )


# 全局默认配置实例
DEFAULT_CONFIG = AppConfig()


def get_config() -> AppConfig:
    """获取默认配置"""
    return DEFAULT_CONFIG
