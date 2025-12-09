import concurrent.futures
from collections import Counter
from typing import Any, List, Tuple

from backend.strategies.base import (
    ExecutionStrategy,
    StrategyType,
    StrategyResult,
    ModelResult
)


class ParallelStrategy(ExecutionStrategy):
    strategy_type = StrategyType.PARALLEL
    
    def execute(
        self,
        agent_class: type,
        context: Any,
        models: List[str],
        **kwargs
    ) -> StrategyResult:
        if not models:
            models = ["claude-sonnet-4"]
        
        indexed_models = self._add_run_indices(models)
        results = self._run_parallel(agent_class, context, indexed_models, **kwargs)
        
        successful_outputs = [r.output for r in results if r.success]
        
        combined_output = self._combine_outputs(results)
        
        return StrategyResult(
            strategy_type=self.strategy_type,
            final_output=combined_output,
            model_results=results,
            metadata={
                "total_runs": len(models),
                "unique_models": len(set(models)),
                "successful": len(successful_outputs),
                "failed": len(models) - len(successful_outputs)
            }
        )
    
    def _add_run_indices(self, models: List[str]) -> List[Tuple[str, str]]:
        counts = Counter(models)
        has_duplicates = any(c > 1 for c in counts.values())
        
        if not has_duplicates:
            return [(m, m) for m in models]
        
        seen: dict[str, int] = {}
        indexed = []
        for model in models:
            if counts[model] > 1:
                run_num = seen.get(model, 0) + 1
                seen[model] = run_num
                display_name = f"{model} (run {run_num})"
            else:
                display_name = model
            indexed.append((model, display_name))
        return indexed
    
    def _run_parallel(
        self,
        agent_class: type,
        context: Any,
        indexed_models: List[Tuple[str, str]],
        **kwargs
    ) -> List[ModelResult]:
        def run_single(model_name: str, display_name: str) -> ModelResult:
            try:
                agent = agent_class(context=context, model_name=model_name, **kwargs)
                output = agent.run()
                return ModelResult(
                    model_name=display_name,
                    output=output,
                    success=True
                )
            except Exception as e:
                return ModelResult(
                    model_name=display_name,
                    output="",
                    success=False,
                    error=str(e)
                )
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(indexed_models)) as executor:
            futures = {
                executor.submit(run_single, model, display): (model, display) 
                for model, display in indexed_models
            }
            results = []
            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())
        
        return results
    
    def _combine_outputs(self, results: List[ModelResult]) -> str:
        successful = [r for r in results if r.success]
        failed = [r for r in results if not r.success]
        unique_models = len(set(r.model_name.split(" (run")[0] for r in results))
        
        header = f"""# Parallel Analysis

**Total Runs:** {len(results)} ({unique_models} unique model{"s" if unique_models != 1 else ""})
**Succeeded:** {len(successful)} ({', '.join(r.model_name for r in successful) if successful else 'None'})
**Failed:** {len(failed)} ({', '.join(r.model_name for r in failed) if failed else 'None'})

---
"""
        
        sections = [header]
        
        for result in results:
            if result.success:
                sections.append(f"""
## Analysis by {result.model_name}

{result.output}

---
""")
            else:
                sections.append(f"""
## Analysis by {result.model_name}

**Error:** {result.error}

---
""")
        
        return "\n".join(sections)



