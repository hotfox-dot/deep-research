import hashlib
import json
import re
import time
import asyncio
from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, PDFContentScrapingStrategy, BrowserConfig,CacheMode
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from concurrent.futures import ThreadPoolExecutor

from transformers import AutoTokenizer
from bs4 import BeautifulSoup
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from core.prompts import summarize_webpage_prompt, reflection_prompt_system, map_prompt, reduce_prompt
import requests
from langchain_core.tools import tool
from pydantic import BaseModel
from langchain_openai import ChatOpenAI
from core.state import CurrentPlanRuntime
from config import get_config

_TRACE_MANAGER = None

class PlanUpdates(BaseModel):
    add_subtasks: List[str] = []
    complete_current_plan: bool = False
    activate_next_plan: bool = False
    # insert_plans: List[Dict[str, Any]] = []

def set_trace_manager(trace_manager: Any = None) -> None:
    """Register a process-local trace manager used by tool functions."""
    global _TRACE_MANAGER
    _TRACE_MANAGER = trace_manager


def _tool_trace(name: str, stage: str, payload: Dict[str, Any] | None = None) -> None:
    if _TRACE_MANAGER is None:
        return
    try:
        _TRACE_MANAGER.event("tool", f"{name}:{stage}", payload or {})
    except Exception:
        # Tracing should never break tool execution.
        pass


def _track_llm_usage(model: str, response: Any, stage: str) -> None:
    if _TRACE_MANAGER is None or not hasattr(_TRACE_MANAGER, "add_token_usage"):
        return
    try:
        _TRACE_MANAGER.add_token_usage(model, response)
    except Exception as exc:
        try:
            _TRACE_MANAGER.error("tool", f"summarise_note:{stage}:token_usage_error", exc)
        except Exception:
            pass


def _msg_text(msg: Any) -> str:
    if hasattr(msg, "content"):
        content = msg.content
        if isinstance(content, str):
            match = re.search(r"```json\s*(.*?)\s*```", content, re.DOTALL)
            if match:
                json_content = match.group(1)
                return json_content
            else:
                return content
    return str(msg)


def _format_tools(tools: List[Any]) -> str:
    """正确渲染工具列表 + 参数 schema（适配 LangChain @tool）"""
    lines = []
    for t in tools:
        name = getattr(t, "name", "unknown_tool")
        description = getattr(t, "description", "").strip() or "(无描述)"

        # === 关键：正确提取 schema ===
        schema_dict = {}
        try:
            if hasattr(t, "args_schema") and t.args_schema is not None:
                schema_dict = t.args_schema.model_json_schema()
        except Exception:
            pass

        properties = schema_dict.get("properties", {})
        required = schema_dict.get("required", [])

        # 构建易读的参数描述
        if properties:
            param_lines = []
            for param_name, info in properties.items():
                param_type = info.get("type", "any")
                if isinstance(param_type, list):
                    param_type = " | ".join(str(x) for x in param_type)

                desc = info.get("description", "").strip()
                is_required = param_name in required

                line = f"    {param_name} ({param_type})"
                if not is_required:
                    line += " [可选]"
                if desc:
                    line += f" - {desc}"
                param_lines.append(line)

            schema_text = "\n".join(param_lines)
        else:
            schema_text = "    (无参数或无法解析)"

        lines.append(
            f"- {name}:\n"
            f"  描述: {description}\n"
            f"  输入参数:\n{schema_text}"
        )

    return "\n\n".join(lines) if lines else "- (没有可用工具)"

# ==================== 1. SerpAPI Search Tool ====================
def create_serpapi_search_tool(api_key: str, num_results: int = 5):
    @tool
    def serpapi_search(query: str) -> Dict[str, Any]:
        """执行 Google 网页搜索，返回相关网页的标题、URL和简短片段。"""
        _tool_trace("serpapi_search", "start", {"query": query})
        if not query or not query.strip():
            _tool_trace("serpapi_search", "invalid_input", {"query": query})
            return {"query": query, "sources": [], "error": "查询不能为空"}

        params = {
            "engine": "google",
            "q": query.strip(),
            "api_key": api_key,
            "num": num_results,
            "hl": "zh-cn",
            "gl": "cn",
        }

        try:
            response = requests.get("https://serpapi.com/search.json", params=params, timeout=40)
            response.raise_for_status()
            data = response.json()

            sources: List[Dict[str, str]] = []
            for item in data.get("organic_results", [])[:num_results]:
                title = item.get("title", "")
                link = item.get("link", "")
                snippet = item.get("snippet", "")

                seed = (link or title or query).strip()
                source_id = f"src_{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:12]}"

                sources.append({
                    "source_id": source_id,
                    "title": title,
                    "url": link,
                    "snippet": snippet[:300],   # 精简 snippet
                })

            result = {
                "query": query,
                "sources": sources,
            }
            _tool_trace("serpapi_search", "success", {"query": query, "source_count": len(sources)})
            return result
        except Exception as e:
            _tool_trace("serpapi_search", "error", {"query": query, "error": str(e)})
            return {"query": query, "sources": [], "error": f"搜索失败: {str(e)}"}

    return serpapi_search


# ==================== 新增：4. Tavily Search Tool ====================
# ==================== 新增：4. Tavily Search Tool（支持批量） ====================
def create_tavily_search_tool(api_key: str, num_results: int = 5):
    @tool
    def tavily_search(queries: List[str]) -> Dict[str, Any]:
        """使用 Tavily 搜索引擎执行一个或多个查询的网页搜索。
        支持批量查询（List[str]），适合并行检索不同角度的信息，提高效率。
        示例：queries = ["AI Agent 优势 2025", "AI Agent 风险案例"]
        """
        _tool_trace("tavily_search", "start", {"queries": queries})
        if isinstance(queries, str):
            queries = [queries]

        if not queries:
            _tool_trace("tavily_search", "invalid_input", {"queries": queries})
            return {"queries": [], "sources": [], "error": "查询列表不能为空"}

        all_sources: List[Dict[str, Any]] = []
        errors = []

        for query in queries:
            q = str(query).strip()
            if not q:
                continue
            try:
                response = requests.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": api_key,
                        "query": q,
                        "search_depth": "advanced",
                        "include_answer": False,
                        "include_raw_content": False,
                        "max_results": num_results,
                        "include_domains": [],
                        "exclude_domains": [],
                    },
                    headers={"Content-Type": "application/json"},
                    timeout=40
                )
                response.raise_for_status()
                data = response.json()

                for item in data.get("results", [])[:num_results]:
                    title = item.get("title", "")
                    link = item.get("url", "")
                    content = item.get("content", "") or item.get("snippet", "")
                    score = item.get("score", 0)

                    if score > 0.4:
                        seed = (link or title or q).strip()
                        source_id = f"tav_{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:12]}"

                        all_sources.append({
                            "source_id": source_id,
                            "title": title,
                            "url": link,
                            "snippet": content[:350].strip(),   # 精简内容
                            # "score": round(float(score), 4) if score else None,
                            "from_query": q,   # 新增：便于追踪哪个query产生的
                        })

            except Exception as e:
                errors.append(f"Query '{q}' 失败: {str(e)}")
                print(f"Tavily 查询失败: {q} → {str(e)}")

        result = {
            "queries": queries,
            "sources": all_sources,
            "errors": errors if errors else None
        }
        _tool_trace(
            "tavily_search",
            "success",
            {"query_count": len(queries), "source_count": len(all_sources), "error_count": len(errors)},
        )
        return result

    return tavily_search


# ==================== 2. Summarise Note Tool（原 web_read 的升级版） ====================

def _is_pdf_url(url: str, response: requests.Response = None) -> bool:
    """判断是否为 PDF（URL 或 Content-Type）"""
    if url.lower().endswith('.pdf'):
        return True
    if response and 'content-type' in response.headers:
        return 'pdf' in response.headers['content-type'].lower()
    return False


def _clean_firecrawl_output(text: str) -> str:
    """清理常见的 Cookie Consent 噪声"""
    if not text:
        return text

    # 移除常见的 CookieYes / Cookie banner 开头部分
    patterns = [
        r'!\[Revisit consent button\].*?Accept All\s*Customise Consent Preferences',
        r'We value your privacy.*?Show more',
        r'NecessaryAlways Active.*?Uncategorised.*?(?=Skip to content|\#)',
        r'Cookie\n.*?\n- Duration\n.*?\n- Description\n.*?(?=\n\n[A-Z])',
    ]

    for pattern in patterns:
        text = re.sub(pattern, '', text, flags=re.DOTALL | re.IGNORECASE)

    # 清理多余空行和常见噪声词
    text = re.sub(r'\n\s*\n+', '\n\n', text)
    text = re.sub(r'(?i)(we use cookies|consent preferences|reject all|accept all|cookieyes).*?(?=\n\n[A-Z#])', '',
                  text, flags=re.DOTALL)

    return text.strip()



# ==================== 修改后的网页内容提取（使用 Firecrawl） ====================
def _extract_with_firecrawl(url: str, firecrawl_api_key: str = "") -> Dict[str, Any]:
    """使用 Firecrawl API 获取网页干净文本（优先 Markdown）"""
    config = get_config()
    if not firecrawl_api_key:
        firecrawl_api_key = config.search.firecrawl_key
    if not firecrawl_api_key:
        return {"title": "", "clean_text": "Firecrawl API Key 未提供"}

    try:
        payload = {
            "url": url,
            "formats": ["markdown"],  # 优先使用 markdown
            "onlyMainContent": True,  # 关键：只提取主要内容，跳过侧边栏、页脚、cookie banner
        }

        response = requests.post(
            "https://api.firecrawl.dev/v2/scrape",
            json=payload,
            headers={
                "Authorization": f"Bearer {firecrawl_api_key.strip()}",  # ← 必须有 Bearer + 空格
                "Content-Type": "application/json"
            },
            timeout=60
        )
        response.raise_for_status()
        data = response.json()

        # Firecrawl 返回结构通常是 data.markdown / data.html
        scrape_data = data.get("data", {}) if isinstance(data, dict) else data

        markdown = scrape_data.get("markdown", "") or ""
        html = scrape_data.get("html", "") or ""
        title = scrape_data.get("metadata", {}).get("title", "") or scrape_data.get("title", "")

        # 优先使用 markdown（Firecrawl 处理后的干净内容）
        if markdown and len(markdown.strip()) > 150:
            clean_text = markdown.strip()
        elif html and len(html.strip()) > 150:
            # fallback 到 html 并简单清理
            soup = BeautifulSoup(html, 'html.parser')
            for tag in soup.find_all(['script', 'style', 'nav', 'header', 'footer']):
                tag.decompose()
            clean_text = soup.get_text(separator='\n')
            clean_text = re.sub(r'\n\s*\n+', '\n\n', clean_text).strip()
        else:
            clean_text = "Firecrawl 返回内容为空或过短"

        if not title:
            title = url.rstrip('/').split('/')[-1] or "Untitled"
        title = re.sub(r'\s+', ' ', title)[:200]

        return {
            "title": title,
            "clean_text": clean_text,   # 根据需要调整长度上限
        }

    except Exception as e:
        return {
            "title": "",
            "clean_text": f"Firecrawl 抓取失败: {str(e)[:300]}"
        }


def _extract_with_crawl4ai_batch(urls: List[str], kind: str) -> List[Dict[str, Any]]:
    if not urls:
        return []
    pdf_config = CrawlerRunConfig(
        url_matcher="*.pdf",
        scraping_strategy=PDFContentScrapingStrategy(),
        verbose=False
    )
    # 普通网页的默认配置
    web_config = CrawlerRunConfig(
        word_count_threshold=30,
        excluded_tags=["nav", "footer", "header", "aside", "button", "form"],
        exclude_external_links=True,
        remove_overlay_elements=True,  # 移除遮挡层、弹窗、浮动元素
        remove_consent_popups=True,
        wait_for=None,  # 等待主要内容区域加载
        delay_before_return_html=10.0,  # 额外等待 JS 渲染（重要！）
        page_timeout=60000,
        cache_mode=CacheMode.BYPASS,
        verbose=False,
        markdown_generator=DefaultMarkdownGenerator(
            options={
                "body_width": 0,  # 0 = 不强制换行
                "ignore_links": True,  # 保留链接
                "ignore_images": True,
                "citations": False, }
        )
    )
    if kind == "pdf":
        config = pdf_config
    else:
        config = web_config
    async def _run_batch(url_list: List[str]) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        browser_config = BrowserConfig(
            headless=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
            extra_args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
        )
        async with AsyncWebCrawler(config=browser_config) as crawler:
            print(f"[Crawl4AI] 开始并发爬取 {len(url_list)} 个任务...")
            raw_results = await crawler.arun_many(
                urls=url_list,
                config=config,
                max_concurrent=10,  # 控流安全阀，可根据机器内存微调（建议5-15）
            )
            for url, raw in zip(url_list, raw_results):
                # arun_many 内部已经帮我们做好了异常捕获，如果失败 raw.success 会为 False
                if not raw:
                    error_msg = (
                        getattr(raw, "error_message", "") or "未知抓取错误,返回结果为 None"
                    )
                    results.append(
                        {
                            "url": url,
                            "title": "",
                            "clean_text": "",
                            "error": error_msg,
                        }
                    )
                    continue

                markdown = getattr(raw, "markdown", "") or ""
                html = getattr(raw, "html", "") or ""
                metadata = getattr(raw, "metadata", None) or {}
                title = ""
                if isinstance(metadata, dict):
                    title = str(metadata.get("title", "") or "").strip()
                if not title:
                    title = str(getattr(raw, "title", "") or "").strip()
                clean_text = markdown.strip() if markdown.strip() else html.strip()
                results.append(
                    {
                        "url": url,
                        "title": title,
                        "clean_text": clean_text,
                        "error": "",
                    }
                )
        return results
    try:
        # 检查当前环境是否已经身处一个运行中的事件循环中（如 Jupyter / FastAPI / Sanic）
        asyncio.get_running_loop()
        # 如果在异步环境中，普通的 asyncio.run 会崩溃，必须借助线程池将其托管丢出
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(lambda: asyncio.run(_run_batch(urls)))
            return future.result()
    except RuntimeError:
        # 如果是纯粹的普通同步 Python 脚本环境，直接平地起音
        return asyncio.run(_run_batch(urls))

def _chunk_text_by_tokens(text: str, tokenizer: Any, max_tokens: int, overlap_tokens: int) -> List[str]:
    token_ids = tokenizer.encode(text)
    total_tokens = len(token_ids)
    if not token_ids:
        return [""]
    chunks = []
    step = max_tokens - overlap_tokens
    for start in range(0, total_tokens, step):
        end = min(start + max_tokens, total_tokens)
        piece_ids = token_ids[start:end]
        chunk_text = tokenizer.decode(piece_ids, skip_special_tokens=True)
        chunks.append(chunk_text)

        # 如果已经到文本末尾，提前结束
        if end == total_tokens:
            break
    return chunks

@tool
def summarise_note(urls: List[str], focus: str = "", task: str = "", reflections: List[Any] | None = None) -> Dict[str, Any]:
    """升级版网页阅读工具：普通网页走 crawl4ai 批量抓取，PDF 单独提取。
    - urls: 单个或多个 URL
    - focus: 指定总结焦点（可选）
    """
    _tool_trace("summarise_note", "start", {"urls": urls, "focus": focus, "task": task, "reflections": bool(reflections)})
    if isinstance(urls, str):
        urls = [urls]
    if reflections is None:
        reflections = []

    config = get_config()
    tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen3-8B")

    summarise_llm = ChatOpenAI(
        model=config.summary_llm.model,
        temperature=config.summary_llm.temperature,
        top_p=config.summary_llm.top_p,
        base_url=config.summary_llm.base_url,
        api_key=config.summary_llm.api_key,
    )
    reflection_llm = ChatOpenAI(
        model=config.llm.model,
        temperature=0.4,
        base_url=config.llm.base_url,
        api_key=config.llm.api_key,
    )

    pages = []

    pdf_urls: List[str] = []
    web_urls: List[str] = []
    for url in urls:
        if _is_pdf_url(url):
            pdf_urls.append(url)
        else:
            web_urls.append(url)

    web_results = _extract_with_crawl4ai_batch(web_urls, "web")
    pdf_results = _extract_with_crawl4ai_batch(pdf_urls, "pdf")

    web_iter = iter(web_results)
    pdf_iter = iter(pdf_results)
    batch_results: List[Dict[str, Any]] = []
    for url in urls:
        if _is_pdf_url(url):
            batch_results.append(next(pdf_iter))
        else:
            batch_results.append(next(web_iter))
    print(f"网页抓取完成，开始处理 {len(batch_results)} 个结果...")
    for result in batch_results:
        url = result.get("url", "")
        try:
            title = (result.get("title", "") or url).strip()
            clean_text = result.get("clean_text", "") or ""
            if not clean_text:
                page_info = {
                    "url": url,
                    "title": title,
                    "content": "内容提取失败,返回结果为空",
                }
                pages.append(page_info)
                continue
            clean_text = _clean_firecrawl_output(clean_text)
            # 计算当前文本tokens长度，过长时采用map-reduce
            text_tokens = tokenizer.encode(clean_text)
            summary_text = ""
            chunk_summaries: List[str] = []
            if len(text_tokens) > 24000:
                for chunk in _chunk_text_by_tokens(
                        clean_text,
                        tokenizer,
                        max_tokens=8500,  # ← 调大到 8000-9500 更合适
                        overlap_tokens=1500  # ← 强烈建议加上重叠
                ):
                    # Chunk Prompt 应该更明确是“局部总结”
                    chunk_prompt = map_prompt(chunk)  # 建议单独写一个
                    chunk_resp = summarise_llm.invoke(chunk_prompt)
                    _track_llm_usage('qwen3:8b', chunk_resp, "summary_chunk")
                    time.sleep(30)

                    chunk_raw = _msg_text(chunk_resp).strip()
                    try:
                        chunk_summary = json.loads(chunk_raw)
                        chunk_str = json.dumps(chunk_summary, ensure_ascii=False)
                    except:
                        chunk_str = chunk_raw
                    chunk_summaries.append(chunk_str)

                # === Merge 阶段 ===
                merged_text = "\n\n".join(chunk_summaries)
                # Merge Prompt 应该强调“综合提炼”而不是简单总结
                merge_prompt = reduce_prompt(merged_text, focus)

                merge_resp = summarise_llm.invoke(merge_prompt)
                _track_llm_usage('qwen3:8b', merge_resp, "summary_merge")
                time.sleep(30)  # 主动放慢速率，避免连续调用超出TPM限制
                merge_raw = _msg_text(merge_resp).strip()
                try:
                    summary_text = json.loads(merge_raw)
                except Exception:
                    summary_text = merge_raw
            else:
                summary_prompt = summarize_webpage_prompt(clean_text, focus)
                summary_resp = summarise_llm.invoke(summary_prompt)
                _track_llm_usage('qwen3:8b', summary_resp, "summary")
                summary_raw = _msg_text(summary_resp).strip()
                time.sleep(30)  # 主动放慢速率，避免连续调用超出TPM限制
                try:
                    summary_text = json.loads(summary_raw)
                except Exception:
                    summary_text = summary_raw
            page_info = {
                "url": url,
                "title": title,
                "content": summary_text,
            }
            pages.append(page_info)
            _tool_trace("summarise_note", "url_success", {"url": url, "title": title})
            time.sleep(0.5)

        except Exception as e:
            pages.append({
                "url": url,
                "title": url,
                "content": f"当前url处理失败: {str(e)[:150]}"
            })
            _tool_trace("summarise_note", "url_error", {"url": url, "error": str(e)[:200]})
            print(f"处理失败: {url} → {str(e)[:150]}")

    note_sections = []
    note_sections.append("历史反思:" + "\n".join([str(reflection) for reflection in reflections]).strip())
    note_sections.append("本轮页面总结:" + "\n".join([str(page['content']) for page in pages]).strip())


    reflection_result: Any = ""
    if note_sections:
        reflection_prompt = reflection_prompt_system(note_sections, task)
        reflection_resp = reflection_llm.invoke(reflection_prompt)
        _track_llm_usage("mimo-v2.5-pro", reflection_resp, "reflection")
        reflection_raw = _msg_text(reflection_resp).strip()
        try:
            reflection_result = json.loads(reflection_raw)
        except Exception:
            print(f"llm reflection 输出非 JSON 格式，已原样返回文本: {reflection_raw[:30]}")
            reflection_result = reflection_raw
        _tool_trace("summarise_note", "reflection_done", {"has_reflection": True})
    else:
        _tool_trace("summarise_note", "reflection_skipped", {"reason": "empty_note"})

    result = {
        "pages": pages,
        "reflection": reflection_result,
    }
    _tool_trace("summarise_note", "success", {"url_count": len(urls), "page_count": len(pages)})
    return result




# ==================== 3. CLI Ask User & Write Tool（保持精简） ====================
@tool
def cli_ask_user(question: str) -> str:
    """在终端询问用户问题"""
    _tool_trace("cli_ask_user", "start", {"question": question})
    try:
        answer = input(f"[Clarify] {question.strip()}\n> ").strip()
        _tool_trace("cli_ask_user", "success", {"answered": bool(answer)})
        return answer
    except (EOFError, KeyboardInterrupt):
        _tool_trace("cli_ask_user", "cancel")
        return ""


@tool
def write_word(content: str, file_name: str = "agent_result_rag.md") -> str:
    """保存研究结果为 Markdown"""
    _tool_trace("write_word", "start", {"file_name": file_name, "content_len": len(content or "")})
    output_dir = Path("outputs")
    output_dir.mkdir(parents=True, exist_ok=True)
    if not file_name.endswith(".md"):
        file_name += ".md"
    file_path = output_dir / file_name

    markdown = f"# Agent Research Output\n\nGenerated at: {datetime.now().isoformat(timespec='seconds')}\n\n{content}\n"
    file_path.write_text(markdown, encoding="utf-8")
    result = f"已保存: {file_path.resolve()}"
    _tool_trace("write_word", "success", {"path": str(file_path.resolve())})
    return result


@tool(
    description="""
Research plan state management tool.

Use this tool to:
1. Evaluate current plan progress
2. Update plan summary
3. Update plan facts
4. Generate new independent atomic retrieval subtasks
5. Decide whether current plan is complete

The tool does not perform research.
It only returns structured state updates.

CRITICAL RULES FOR SUBTASKS:
- Every subtask MUST be an atomic, standalone retrieval task.
- Subtasks MUST be executable completely independently by child agents.
- Child agents have ZERO information sharing with each other.
- NEVER reference previous findings, previous lists, or "based on prior data".

CRITICAL RULES FOR FACTS:
- Preserve concrete factual information that may be required by future plans.
- Facts should be structured and reusable.
- Do NOT store facts only inside summaries.
- Facts should contain entities, lists, definitions, classifications,
  statistics, names, dates, or other information that may be needed later.
"""
)
def think_tool(
    reflection: str,
    current_plan_summary: str,
    current_plan_facts: Dict[str, Any],
    plan_updates: PlanUpdates,
) -> dict:
    """
    Research plan state management tool.

    Args:
        reflection:
            Detailed reasoning about:
            - current plan progress
            - evidence quality
            - remaining gaps
            - completion assessment
            - next actions

        current_plan_summary:
            Updated compressed narrative summary for the current plan.

        current_plan_facts:
            Structured facts extracted from all available findings.
            Facts should preserve important information that may be required
            by future plans.

        plan_updates:
            Structured modifications to research state.

    Returns:
        Structured state patch for the supervisor.
    """

    return {
        "reflection": reflection,
        "current_plan_summary": current_plan_summary,
        "current_plan_facts": current_plan_facts,
        "plan_updates": plan_updates,
    }

# ==================== 工具构建函数 ====================
def build_langchain_tools_by_names(
    tool_names: List[str],
    serpapi_key: str,        
    tavily_api_key: str,  
    num_results: int = 5,
    **kwargs,
) -> List[Any]:
    tool_map = {}

    if "serpapi_search" in tool_names:
        tool_map["serpapi_search"] = create_serpapi_search_tool(api_key=serpapi_key, num_results=num_results)

    # ==================== 新增 Tavily 支持 ====================
    if "tavily_search" in tool_names:
        key_to_use = tavily_api_key   
        tool_map["tavily_search"] = create_tavily_search_tool(
            api_key=key_to_use,
            num_results=num_results
        )

    if "summarise_note" in tool_names or "web_read" in tool_names:
        tool_map["summarise_note"] = summarise_note

    if "cli_ask_user" in tool_names:
        tool_map["cli_ask_user"] = cli_ask_user

    if "write_word" in tool_names:
        tool_map["write_word"] = write_word

    if "think_tool" in tool_names:
        tool_map["think_tool"] = think_tool


    tools = []
    for name in tool_names:
        real_name = "summarise_note" if name == "web_read" else name
        if real_name in tool_map:
            tools.append(tool_map[real_name])
        else:
            raise ValueError(f"未知工具: {name}")

    return tools

if '__main__' == __name__:
    # 简单测试
    print("=== 测试工具构建 ===")
    config = get_config()
    selected_tools = build_langchain_tools_by_names(
        tool_names="tavily_search,web_read,write_word,cli_ask_user".split(","),
        serpapi_key=config.search.serpapi_key,
        tavily_api_key=config.search.tavily_key,
        num_results=5,
    )
    print(_format_tools(selected_tools))