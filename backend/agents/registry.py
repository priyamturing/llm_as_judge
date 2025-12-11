from typing import Dict, Type, Optional
from backend.agents.base import BaseAgent
from backend.core.context import AgentContext


class AgentRegistry:
    _agents: Dict[str, Type[BaseAgent]] = {}
    
    @classmethod
    def register(cls, name: str):
        def decorator(agent_class: Type[BaseAgent]):
            cls._agents[name] = agent_class
            return agent_class
        return decorator
    
    @classmethod
    def get(cls, name: str) -> Optional[Type[BaseAgent]]:
        return cls._agents.get(name)
    
    @classmethod
    def list_agents(cls) -> Dict[str, str]:
        return {
            name: agent_cls.description 
            for name, agent_cls in cls._agents.items()
        }
    
    @classmethod
    def create(cls, name: str, context: AgentContext) -> BaseAgent:
        agent_class = cls.get(name)
        if not agent_class:
            available = list(cls._agents.keys())
            raise ValueError(f"Agent '{name}' not found. Available: {available}")
        return agent_class(context)


def get_agent(name: str, context: AgentContext) -> BaseAgent:
    return AgentRegistry.create(name, context)





