from typing import Any, List

from backend.strategies.base import (
    ExecutionStrategy,
    StrategyType,
    StrategyResult,
    ModelResult
)


class SingleModelStrategy(ExecutionStrategy):
    strategy_type = StrategyType.SINGLE
    
    def execute(
        self,
        agent_class: type,
        context: Any,
        models: List[str],
        **kwargs
    ) -> StrategyResult:
        model_name = models[0] if models else "claude-sonnet-4-5"
        
        try:
            agent = agent_class(context=context, model_name=model_name, **kwargs)
            output = agent.run()
            
            result = ModelResult(
                model_name=model_name,
                output=output,
                success=True
            )
            
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=output,
                model_results=[result]
            )
            
        except Exception as e:
            result = ModelResult(
                model_name=model_name,
                output="",
                success=False,
                error=str(e)
            )
            
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=f"Error: {e}",
                model_results=[result]
            )

