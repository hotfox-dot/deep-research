"""构建 tool.py 中全部工具并输出其 schema 描述（LLM 工具描述格式）"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tools import build_langchain_tools_by_names, _format_tools


def main():
    all_tool_names = [
        "serpapi_search",
        "tavily_search",
        "summarise_note",
        "cli_ask_user",
        "write_word",
        "think_tool",
    ]

    tools = build_langchain_tools_by_names(
        tool_names=all_tool_names,
        serpapi_key="dummy_key",
        tavily_api_key="dummy_key",
        num_results=5,
    )

    print("=" * 80)
    print("LLM Tool Descriptions (via _format_tools)")
    print("=" * 80)
    print(_format_tools(tools))

    print("\n")
    print("=" * 80)
    print("Per-Tool Schema Details")
    print("=" * 80)
    for t in tools:
        name = getattr(t, "name", "unknown")
        desc = getattr(t, "description", "").strip()
        print(f"\n--- {name} ---")
        print(f"Description: {desc}")

        schema = {}
        try:
            if hasattr(t, "args_schema") and t.args_schema is not None:
                schema = t.args_schema.model_json_schema()
        except Exception as e:
            schema = {"error": str(e)}

        if schema:
            import json
            print(f"JSON Schema:\n{json.dumps(schema, indent=2, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
