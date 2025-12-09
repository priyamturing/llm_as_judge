from dataclasses import dataclass, field
from typing import Dict, Optional, Any, List
from enum import Enum


class ReasoningLevel(Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass
class LLMConfig:
    provider: str
    model: str
    display_name: str
    supports_tools: bool = True
    supports_thinking: bool = False
    default_temperature: float = 1.0
    reasoning_level: ReasoningLevel = ReasoningLevel.NONE
    thinking_budget: int = 0
    extra_kwargs: Dict[str, Any] = field(default_factory=dict)


class LLMRegistry:
    _models: Dict[str, LLMConfig] = {}
    
    @classmethod
    def register(cls, name: str, config: LLMConfig):
        cls._models[name] = config
    
    @classmethod
    def get(cls, name: str) -> Optional[LLMConfig]:
        return cls._models.get(name)
    
    @classmethod
    def list_models(cls) -> List[Dict[str, Any]]:
        models = [
            {
                "name": name,
                "display_name": config.display_name,
                "provider": config.provider,
                "supports_tools": config.supports_tools,
                "supports_thinking": config.supports_thinking,
                "reasoning_level": config.reasoning_level.value
            }
            for name, config in cls._models.items()
        ]
        models.append({
            "name": "openrouter:<provider>/<model>",
            "display_name": "Any OpenRouter Model (dynamic)",
            "provider": "openrouter",
            "supports_tools": True,
            "supports_thinking": False,
            "reasoning_level": "none",
            "note": "Use any model from openrouter.ai, e.g. openrouter:anthropic/claude-3.5-sonnet"
        })
        return models
    
    @classmethod
    def get_by_provider(cls, provider: str) -> List[str]:
        return [name for name, config in cls._models.items() if config.provider == provider]


LLMRegistry.register("claude-sonnet-4-5", LLMConfig(
    provider="anthropic",
    model="claude-sonnet-4-5",
    display_name="Claude Sonnet 4.5",
    supports_tools=True,
    supports_thinking=True,
    thinking_budget=40000,
    default_temperature=1.0
))

LLMRegistry.register("claude-sonnet-4-5-thinking", LLMConfig(
    provider="anthropic",
    model="claude-sonnet-4-5",
    display_name="Claude Sonnet 4.5 (Extended Thinking)",
    supports_tools=True,
    supports_thinking=True,
    thinking_budget=100000,
    default_temperature=1.0
))

LLMRegistry.register("claude-sonnet-4", LLMConfig(
    provider="anthropic",
    model="claude-sonnet-4",
    display_name="Claude Sonnet 4",
    supports_tools=True,
    supports_thinking=True,
    thinking_budget=40000,
    default_temperature=1.0
))

LLMRegistry.register("claude-3.5-sonnet", LLMConfig(
    provider="anthropic",
    model="claude-3-5-sonnet-latest",
    display_name="Claude 3.5 Sonnet",
    supports_tools=True,
    supports_thinking=False,
    default_temperature=1.0
))

LLMRegistry.register("gpt-4o", LLMConfig(
    provider="openai",
    model="gpt-4o",
    display_name="GPT-4o",
    supports_tools=True,
    supports_thinking=False,
    default_temperature=1.0
))

LLMRegistry.register("gpt-4o-mini", LLMConfig(
    provider="openai",
    model="gpt-4o-mini",
    display_name="GPT-4o Mini",
    supports_tools=True,
    supports_thinking=False,
    default_temperature=1.0
))

LLMRegistry.register("o1", LLMConfig(
    provider="openai",
    model="o1",
    display_name="OpenAI o1 (Reasoning)",
    supports_tools=True,
    supports_thinking=True,
    reasoning_level=ReasoningLevel.HIGH,
    default_temperature=1.0
))

LLMRegistry.register("o3-mini", LLMConfig(
    provider="openai",
    model="o3-mini",
    display_name="OpenAI o3-mini (Reasoning)",
    supports_tools=True,
    supports_thinking=True,
    reasoning_level=ReasoningLevel.HIGH,
    default_temperature=1.0
))

LLMRegistry.register("gpt-5.1", LLMConfig(
    provider="openai",
    model="gpt-5.1",
    display_name="GPT-5.1 (Reasoning High)",
    supports_tools=True,
    supports_thinking=True,
    reasoning_level=ReasoningLevel.HIGH,
    default_temperature=1.0
))

LLMRegistry.register("gpt-5.1-codex", LLMConfig(
    provider="openai",
    model="gpt-5.1-codex",
    display_name="GPT-5.1 Codex",
    supports_tools=True,
    supports_thinking=True,
    reasoning_level=ReasoningLevel.HIGH,
    default_temperature=1.0
))

LLMRegistry.register("gemini-2.0-flash", LLMConfig(
    provider="google",
    model="gemini-2.0-flash",
    display_name="Gemini 2.0 Flash",
    supports_tools=True,
    supports_thinking=True,
    default_temperature=1.0
))

LLMRegistry.register("gemini-1.5-pro", LLMConfig(
    provider="google",
    model="gemini-1.5-pro",
    display_name="Gemini 1.5 Pro",
    supports_tools=True,
    supports_thinking=True,
    default_temperature=1.0
))

LLMRegistry.register("deepseek-chat", LLMConfig(
    provider="deepseek",
    model="deepseek-chat",
    display_name="DeepSeek Chat",
    supports_tools=True,
    supports_thinking=False,
    default_temperature=1.0
))

LLMRegistry.register("deepseek-reasoner", LLMConfig(
    provider="deepseek",
    model="deepseek-reasoner",
    display_name="DeepSeek Reasoner (R1)",
    supports_tools=True,
    supports_thinking=True,
    reasoning_level=ReasoningLevel.HIGH,
    default_temperature=1.0
))


def get_llm(name: str) -> Optional[LLMConfig]:
    return LLMRegistry.get(name)
