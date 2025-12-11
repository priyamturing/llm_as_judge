import os
from typing import List, Optional, Union

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable

from backend.llm.registry import LLMRegistry, LLMConfig

ChatModel = Union[BaseChatModel, Runnable]


class LLMFactory:
    
    @staticmethod
    def create(model_name: str, tools: Optional[List] = None, **override_kwargs) -> ChatModel:
        if model_name.startswith("openrouter:"):
            config = LLMFactory._create_dynamic_openrouter_config(model_name)
        elif model_name.startswith("google:"):
            config = LLMFactory._create_dynamic_google_config(model_name)
        else:
            config = LLMRegistry.get(model_name)
            if not config:
                available = [m["name"] for m in LLMRegistry.list_models()]
                raise ValueError(
                    f"Model '{model_name}' not found. Available: {available}\n"
                    f"Tip: Use 'openrouter:<provider>/<model>' or 'google:<model>' for dynamic models."
                )
        
        model = LLMFactory._create_by_provider(config, **override_kwargs)
        
        if tools and config.supports_tools:
            model = model.bind_tools(tools)
        
        return model
    
    @staticmethod
    def _create_dynamic_openrouter_config(model_name: str) -> LLMConfig:
        openrouter_model = model_name[len("openrouter:"):]
        
        return LLMConfig(
            provider="openrouter",
            model=openrouter_model,
            display_name=f"{openrouter_model} (OpenRouter)",
            supports_tools=True,
            supports_thinking=False,
            default_temperature=1.0
        )
    
    @staticmethod
    def _create_dynamic_google_config(model_name: str) -> LLMConfig:
        google_model = model_name[len("google:"):]
        
        return LLMConfig(
            provider="google",
            model=google_model,
            display_name=f"{google_model} (Google)",
            supports_tools=True,
            supports_thinking=True,
            default_temperature=1.0
        )
    
    @staticmethod
    def _create_by_provider(config: LLMConfig, **override_kwargs) -> BaseChatModel:
        request_timeout = override_kwargs.pop("request_timeout", 120)
        max_retries = override_kwargs.pop("max_retries", 2)
        
        kwargs: dict = {
            "model": config.model,
            "temperature": override_kwargs.get("temperature", config.default_temperature),
            "max_retries": max_retries,
            **config.extra_kwargs,
            **override_kwargs
        }
        
        if config.provider == "anthropic":
            return LLMFactory._create_anthropic(config, kwargs, request_timeout)
        elif config.provider == "openai":
            return LLMFactory._create_openai(config, kwargs, request_timeout)
        elif config.provider == "google":
            return LLMFactory._create_google(config, kwargs, request_timeout)
        elif config.provider == "deepseek":
            return LLMFactory._create_deepseek(config, kwargs, request_timeout)
        elif config.provider == "openrouter":
            return LLMFactory._create_openrouter(config, kwargs, request_timeout)
        elif config.provider == "xai":
            return LLMFactory._create_xai(config, kwargs, request_timeout)
        else:
            raise ValueError(f"Unknown provider: {config.provider}")
    
    @staticmethod
    def _create_anthropic(config: LLMConfig, kwargs: dict, request_timeout: int) -> BaseChatModel:
        from langchain_anthropic import ChatAnthropic
        
        kwargs["default_request_timeout"] = request_timeout
        
        if config.supports_thinking and config.thinking_budget > 0:
            thinking_budget = kwargs.pop("thinking_budget", config.thinking_budget)
            kwargs["thinking"] = {
                "type": "enabled",
                "budget_tokens": thinking_budget
            }
            # Anthropic requires max_tokens > thinking.budget_tokens
            # Set max_tokens to thinking_budget + output buffer if not already set
            if "max_tokens" not in kwargs:
                kwargs["max_tokens"] = thinking_budget + 8000
        
        kwargs.pop("thinking_budget", None)
        
        return ChatAnthropic(**kwargs)
    
    @staticmethod
    def _create_openai(config: LLMConfig, kwargs: dict, request_timeout: int) -> BaseChatModel:
        from langchain_openai import ChatOpenAI
        
        kwargs["request_timeout"] = request_timeout
        kwargs.pop("thinking_budget", None)
        if config.reasoning_level.value != "none":
            kwargs["output_version"] = "responses/v1"
            kwargs["include"] = ["reasoning.encrypted_content"]
            kwargs["use_responses_api"] = True
            kwargs["extra_body"] = {"use_encrypted_content": True}
            kwargs["model_kwargs"] = kwargs.get("model_kwargs", {})
            kwargs["model_kwargs"]["reasoning_effort"] = config.reasoning_level.value
        
        return ChatOpenAI(**kwargs)
    
    @staticmethod
    def _create_google(config: LLMConfig, kwargs: dict, request_timeout: int) -> BaseChatModel:
        from langchain_google_genai import ChatGoogleGenerativeAI
        
        kwargs["timeout"] = request_timeout
        kwargs.pop("thinking_budget", None)
        
        return ChatGoogleGenerativeAI(**kwargs)
    
    @staticmethod
    def _create_deepseek(config: LLMConfig, kwargs: dict, request_timeout: int) -> BaseChatModel:
        from langchain_openai import ChatOpenAI
        
        kwargs["request_timeout"] = request_timeout
        kwargs.pop("thinking_budget", None)
        kwargs["base_url"] = "https://api.deepseek.com/v1"
        kwargs["api_key"] = os.getenv("DEEPSEEK_API_KEY")
        
        return ChatOpenAI(**kwargs)
    
    @staticmethod
    def _create_openrouter(config: LLMConfig, kwargs: dict, request_timeout: int):
        from langchain_openai import ChatOpenAI
        from backend.llm.openrouter_wrapper import OpenRouterWithTimeout
        
        max_retries = kwargs.pop("max_retries", 2)
        kwargs.pop("thinking_budget", None)
        kwargs["base_url"] = "https://openrouter.ai/api/v1"
        kwargs["api_key"] = os.getenv("OPENROUTER_API_KEY")
        kwargs["default_headers"] = {
            "HTTP-Referer": os.getenv("OPENROUTER_REFERER", "https://github.com/llm-judge"),
            "X-Title": os.getenv("OPENROUTER_TITLE", "LLM Judge")
        }
        kwargs["max_retries"] = 0  # Disable internal retries, wrapper handles it
        
        base_model = ChatOpenAI(**kwargs)
        return OpenRouterWithTimeout(base_model, timeout=request_timeout, max_retries=max_retries)
    
    @staticmethod
    def _create_xai(config: LLMConfig, kwargs: dict, request_timeout: int) -> BaseChatModel:
        from langchain_xai import ChatXAI
        
        kwargs["timeout"] = request_timeout
        kwargs.pop("thinking_budget", None)
        kwargs["api_key"] = os.getenv("XAI_API_KEY")
        
        # Grok-4 reasoning support
        if "grok-4" in config.model.lower() and "reasoning" not in config.model.lower():
            kwargs["output_version"] = "responses/v1"
            kwargs["include"] = ["reasoning.encrypted_content"]
            kwargs["use_responses_api"] = True
            kwargs["extra_body"] = {"use_encrypted_content": True}
        
        return ChatXAI(**kwargs)
