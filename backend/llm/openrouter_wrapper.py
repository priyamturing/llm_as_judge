"""OpenRouter timeout wrapper.

OpenRouter ignores httpx-level timeouts, so we use asyncio.wait_for()
to enforce a hard timeout at the application level with retry support.
"""

import asyncio
from typing import Any, List

from langchain_core.messages import BaseMessage
from langchain_core.language_models.chat_models import BaseChatModel


class OpenRouterWithTimeout:
    """Wrapper for OpenRouter models that enforces timeout using asyncio.
    
    OpenRouter ignores httpx-level timeouts, so we use asyncio.wait_for()
    to enforce a hard timeout at the application level.
    
    Usage:
        base_model = ChatOpenAI(model="...", base_url="https://openrouter.ai/api/v1", ...)
        model = OpenRouterWithTimeout(base_model, timeout=120, max_retries=2)
        response = model.invoke([HumanMessage(content="Hello")])
    """
    
    def __init__(self, model: BaseChatModel, timeout: int = 120, max_retries: int = 2):
        """Initialize the wrapper.
        
        Args:
            model: The underlying ChatOpenAI model configured for OpenRouter
            timeout: Timeout in seconds for each attempt
            max_retries: Number of retries after initial attempt (total attempts = max_retries + 1)
        """
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
    
    def invoke(self, messages: List[BaseMessage], **kwargs) -> Any:
        """Synchronous invoke with timeout and retry."""
        try:
            loop = asyncio.get_running_loop()
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(asyncio.run, self._invoke_with_retry(messages, **kwargs))
                return future.result()
        except RuntimeError:
            return asyncio.run(self._invoke_with_retry(messages, **kwargs))
    
    async def ainvoke(self, messages: List[BaseMessage], **kwargs) -> Any:
        """Async invoke with timeout and retry."""
        return await self._invoke_with_retry(messages, **kwargs)
    
    async def _invoke_with_retry(self, messages: List[BaseMessage], **kwargs) -> Any:
        """Internal method that handles timeout and retry logic."""
        import logging
        
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.wait_for(
                    self.model.ainvoke(messages, **kwargs),
                    timeout=self.timeout
                )
            except asyncio.TimeoutError:
                if attempt < self.max_retries:
                    wait_time = min(2 ** attempt, 8)
                    logging.warning(
                        f"⏱️ OpenRouter attempt {attempt+1}/{self.max_retries+1} timed out after {self.timeout}s, "
                        f"retrying in {wait_time}s..."
                    )
                    await asyncio.sleep(wait_time)
                else:
                    logging.error(
                        f"❌ OpenRouter all {self.max_retries+1} attempts timed out after {self.timeout}s each"
                    )
                    raise asyncio.TimeoutError(
                        f"OpenRouter: All {self.max_retries + 1} attempts timed out after {self.timeout}s each"
                    )
    
    def bind_tools(self, tools: List[Any]):
        """Proxy bind_tools to underlying model and return self for chaining."""
        self.model = self.model.bind_tools(tools)
        return self
    
    def with_structured_output(self, schema: Any, **kwargs):
        """Create a structured output version that still has timeout.
        
        Returns a new wrapper around the structured model.
        """
        structured_model = self.model.with_structured_output(schema, **kwargs)
        return OpenRouterWithTimeout(structured_model, self.timeout, self.max_retries)
    
    def __getattr__(self, name: str) -> Any:
        """Proxy all other attributes to underlying model."""
        return getattr(self.model, name)

