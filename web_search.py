import logging
from typing import Optional
from tavily import AsyncTavilyClient
import config

logger = logging.getLogger("overlay_assistant.web_search")

_client: Optional[AsyncTavilyClient] = None


def get_tavily_client() -> Optional[AsyncTavilyClient]:
    global _client
    if not config.TAVILY_API_KEY:
        return None
    if _client is None:
        _client = AsyncTavilyClient(api_key=config.TAVILY_API_KEY)
    return _client


async def search(query: str, reason: str = "") -> str:
    """
    Search the live web for current prices, recent events, post-2025 software
    versions or APIs, unfamiliar error codes, and external facts not visible on
    screen. Call multiple times with distinct short keyword queries (3-7 words)
    when comparing items or when the first search does not resolve every part
    of the user's question.

    Args:
        query: Short, keyword-focused search query (3-7 words).
        reason: Brief 3-5 word note on which specific fact or sub-question
            this search is checking.
    """
    client = get_tavily_client()
    if client is None:
        logger.warning("web_search: TAVILY_API_KEY is not set.")
        return "Error: Tavily API key is missing. Please set the TAVILY_API_KEY environment variable."

    try:
        logger.info(f"web_search: querying Tavily for '{query}' (reason: '{reason}')...")
        response = await client.search(
            query=query,
            max_results=config.WEB_SEARCH_MAX_RESULTS,
            search_depth="basic",
            include_answer=False,
        )

        results = response.get("results", [])
        if not results:
            return "No web search results found for this query. Try broader or alternative keywords."

        formatted_output = []
        for i, res in enumerate(results, 1):
            title = res.get("title", "No Title").strip()
            content = res.get("content", "").strip()[:600]
            formatted_output.append(f"{i}. {title}\n{content}")

        return "\n\n".join(formatted_output)

    except Exception as e:
        logger.exception(f"web_search: Error performing search for '{query}': {e}")
        return f"Error executing web search: {str(e)}"

    except Exception as e:
        logger.exception(f"web_search: Error performing search for '{query}': {e}")
        return f"Error executing web search: {str(e)}"