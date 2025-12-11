from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from enum import Enum


class StrategyType(Enum):
    SINGLE = "single"
    PARALLEL = "parallel"
    CONSENSUS = "consensus"


@dataclass
class ModelResult:
    model_name: str
    output: str
    success: bool
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StrategyResult:
    strategy_type: StrategyType
    final_output: str
    model_results: List[ModelResult]
    metadata: Dict[str, Any] = field(default_factory=dict)


class ExecutionStrategy(ABC):
    strategy_type: StrategyType
    
    @abstractmethod
    def execute(
        self,
        agent_class: type,
        context: Any,
        models: List[str],
        **kwargs
    ) -> StrategyResult:
        pass
    
    @staticmethod
    def get_strategy(strategy_type: str) -> "ExecutionStrategy":
        from backend.strategies.single import SingleModelStrategy
        from backend.strategies.parallel import ParallelStrategy
        from backend.strategies.consensus import ConsensusStrategy
        from backend.strategies.evaluation_consensus import (
            PromptConsensusStrategy,
            VerifierConsensusStrategy,
        )
        
        strategies = {
            "single": SingleModelStrategy(),
            "parallel": ParallelStrategy(),
            "consensus": ConsensusStrategy(),
            "prompt_consensus": PromptConsensusStrategy(),
            "verifier_consensus": VerifierConsensusStrategy(),
        }
        
        if strategy_type not in strategies:
            raise ValueError(f"Unknown strategy: {strategy_type}. Available: {list(strategies.keys())}")
        
        return strategies[strategy_type]



