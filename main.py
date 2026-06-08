"""CLI 入口模块

命令行接口，支持三种 agent 模式：langchain, custom, deepresearch
"""
import argparse
from typing import Any, Dict

from langchain_ollama import ChatOllama

from config import get_config
from core.engine import run_deep_research
from tools import build_langchain_tools_by_names


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Simple web-search agent (LangGraph ReAct + custom ReAct + deepresearch)."
    )
    parser.add_argument(
        "question",
        nargs="?",
        default='收集整理目前国际综合实力前十的保险公司的相关资料，横向比较各公司的融资情况、信誉度、过往五年的增长幅度、实际分红、未来在中国发展潜力等维度，并为我评估出最有可能在未来资产排名靠前的2-3家公司',
        help="User question",
    )
    parser.add_argument(
        "--mode",
        choices=["langchain", "custom", "deepresearch"],
        default="deepresearch",
        help="Agent implementation mode",
    )
    parser.add_argument("--model", default="", help="LLM model name (default from config)")
    parser.add_argument("--max-steps", type=int, default=6, help="Max ReAct loop steps (custom mode)")
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=3,
        help="Max planner-retrieve-analyze-critic loops (deepresearch mode)",
    )
    parser.add_argument(
        "--llm-retries",
        type=int,
        default=3,
        help="Retry count for transient LLM connection failures (deepresearch mode)",
    )
    parser.add_argument(
        "--llm-retry-base-delay",
        type=float,
        default=1.0,
        help="Base delay seconds for LLM retry backoff (deepresearch mode)",
    )
    parser.add_argument("--num-results", type=int, default=3, help="search result count")
    parser.add_argument(
        "--tools",
        default="tavily_search,summarise_note,write_word,think_tool",
        help="Comma-separated tool names (e.g. serpapi_search,web_read,write_word)",
    )
    parser.add_argument(
        "--show-trace",
        action="store_true",
        default=True,
        help="Print ReAct trace in custom mode",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs",
        help="Directory for tool outputs (e.g. generated markdown files)",
    )
    parser.add_argument(
        "--output-docx-name",
        default="agent_result.md",
        help="Default markdown filename used by write_word tool",
    )
    parser.add_argument(
        "--trace-enabled",
        action="store_true",
        default=True,
        help="Enable TraceManager event/checkpoint persistence (deepresearch mode)",
    )
    parser.add_argument(
        "--trace-dir",
        default="outputs/traces",
        help="Directory to store trace runs",
    )
    parser.add_argument(
        "--checkpoint-db",
        default="",
        help="Path to LangGraph checkpoint sqlite file (optional)",
    )
    parser.add_argument(
        "--checkpoint-thread-id",
        default="",
        help="Thread id for LangGraph checkpointing/resume",
    )
    parser.add_argument(
        "--checkpoint-id",
        default="",
        help="Specific checkpoint id to resume from (optional)",
    )
    parser.add_argument(
        "--resume",
        default=False,
        action="store_true",
        help="Resume from LangGraph checkpoint state",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # 从配置获取 API keys
    config = get_config()

    if args.mode == "deepresearch":
        result = run_deep_research(
            question=args.question,
            model=args.model,
            serpapi_key=config.search.serpapi_key,
            tavily_api_key=config.search.tavily_key,
            num_results=args.num_results,
            tool_names=args.tools,
            output_dir=args.output_dir,
            output_docx_name=args.output_docx_name,
            max_iterations=args.max_iterations,
            verbose=args.show_trace,
            trace_enabled=args.trace_enabled,
            trace_dir=args.trace_dir,
            checkpoint_db_path=args.checkpoint_db or None,
            checkpoint_thread_id=args.checkpoint_thread_id or None,
            checkpoint_id=args.checkpoint_id or None,
            resume_from_checkpoint=args.resume,
        )
        print(result["answer"])
        if result.get("word_result"):
            print(result["word_result"])
        usage = result.get("token_usage", {})
        if usage:
            print("Token usage summary:")
            print(usage)
        if result.get("trace_path"):
            print(f"Trace saved to: {result['trace_path']}")
        return

    print(f"Finish the query")


if __name__ == "__main__":
    main()
