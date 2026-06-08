"""Core 模块

包含 Deep Research Agent 的核心组件：
- engine: 核心工作流和图构建
- state: 状态定义
- prompts: Prompt 模板
- trace: 事件追踪管理
"""
from core.state import DeepResearchState, ChildAgentState, CurrentPlanRuntime

# 注意：engine 模块需要延迟导入以避免循环依赖
# 使用时请直接导入：from core.engine import run_deep_research

__all__ = [
    "DeepResearchState",
    "ChildAgentState",
    "CurrentPlanRuntime",
]
