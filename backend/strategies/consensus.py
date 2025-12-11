import concurrent.futures
import json
import os
from collections import Counter
from typing import Any, List, Optional, Tuple

from backend.strategies.base import (
    ExecutionStrategy,
    StrategyType,
    StrategyResult,
    ModelResult
)
from backend.llm.factory import LLMFactory
from langchain_core.messages import HumanMessage


class ConsensusStrategy(ExecutionStrategy):
    strategy_type = StrategyType.CONSENSUS
    
    def __init__(self, aggregator_model: str = "claude-sonnet-4-5"):
        self.aggregator_model = aggregator_model
    
    def execute(
        self,
        agent_class: type,
        context: Any,
        models: List[str],
        **kwargs
    ) -> StrategyResult:
        if not models or len(models) < 2:
            models = ["claude-sonnet-4-5", "gpt-4o", "gemini-2.0-flash"]
        
        indexed_models = self._add_run_indices(models)
        all_results = self._run_parallel(agent_class, context, indexed_models, **kwargs)
        successful_results = [r for r in all_results if r.success]
        
        if not successful_results:
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "all_failed": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models))
                }
            )
        
        if len(successful_results) == 1:
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "single_model_fallback": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models))
                }
            )
        
        trace_summary = self._extract_trace_summary(context)
        agent_name = getattr(agent_class, 'name', 'forensic')
        consensus_output = self._build_consensus(successful_results, all_results, trace_summary, agent_name)
        
        return StrategyResult(
            strategy_type=self.strategy_type,
            final_output=consensus_output,
            model_results=all_results,
            metadata={
                "consensus_reached": True,
                "runs_in_consensus": len(successful_results),
                "runs_failed": len(all_results) - len(successful_results),
                "total_runs": len(models),
                "unique_models": len(set(models)),
                "aggregator_model": self.aggregator_model
            }
        )
    
    def _extract_trace_summary(self, context: Any) -> str:
        """Extract failed verifiers from trace file for aggregator verification."""
        try:
            if not hasattr(context, 'trace_path') or not context.trace_path:
                return ""
            
            if not os.path.exists(context.trace_path):
                return ""
            
            with open(context.trace_path, 'r') as f:
                trace_data = json.load(f)
            
            failed_verifiers = []
            if 'results' in trace_data and trace_data['results']:
                result = trace_data['results'][0]
                if 'verifiers' in result:
                    for v in result['verifiers']:
                        if not v.get('success', True):
                            failed_verifiers.append({
                                'query': v.get('query', 'N/A'),
                                'expected': v.get('expected_value'),
                                'actual': v.get('actual_value'),
                                'message': v.get('message', '')
                            })
                elif 'response' in result:
                    for item in result['response']:
                        if item.get('type') == 'verifier_results':
                            for v in item.get('results', []):
                                if not v.get('success', True):
                                    failed_verifiers.append({
                                        'query': v.get('query', 'N/A'),
                                        'expected': v.get('expected_value'),
                                        'actual': v.get('actual_value'),
                                        'message': v.get('message', '')
                                    })
            
            if not failed_verifiers:
                return "No failed verifiers found in trace."
            
            summary = f"**{len(failed_verifiers)} Failed Verifiers from Trace:**\n\n"
            for i, fv in enumerate(failed_verifiers, 1):
                summary += f"{i}. **Query:** `{fv['query'][:200]}...`\n"
                summary += f"   Expected: {fv['expected']}, Actual: {fv['actual']}\n\n"
            
            return summary
            
        except Exception as e:
            return f"Could not extract trace summary: {e}"
    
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
        model_timeout: int = 1200,
        max_retries: int = 0,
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
        
        results = []
        pending_models = list(indexed_models)
        
        for attempt in range(max_retries + 1):
            if not pending_models:
                break
                
            if attempt > 0:
                import logging
                logging.warning(f"🔄 Retrying {len(pending_models)} failed/timed-out models (attempt {attempt + 1})")
            
            with concurrent.futures.ThreadPoolExecutor(max_workers=len(pending_models)) as executor:
                futures = {
                    executor.submit(run_single, model, display): (model, display)
                    for model, display in pending_models
                }
                
                failed_models = []
                completed_futures = set()
                
                try:
                    for future in concurrent.futures.as_completed(futures, timeout=model_timeout + 60):
                        completed_futures.add(future)
                        model, display = futures[future]
                        try:
                            result = future.result(timeout=10)
                            if result.success:
                                results.append(result)
                            else:
                                failed_models.append((model, display))
                                if attempt == max_retries:
                                    results.append(result)
                        except concurrent.futures.TimeoutError:
                            import logging
                            logging.warning(f"⏱️ Model {display} timed out getting result")
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(ModelResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Timeout after {model_timeout}s"
                                ))
                        except Exception as e:
                            import logging
                            logging.warning(f"❌ Model {display} failed: {e}")
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(ModelResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=str(e)
                                ))
                except concurrent.futures.TimeoutError:
                    import logging
                    logging.warning(f"⏱️ Global timeout reached, handling incomplete futures...")
                    for future, (model, display) in futures.items():
                        if future not in completed_futures:
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(ModelResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Global timeout after {model_timeout + 60}s"
                                ))
                                future.cancel()
                
                pending_models = failed_models
        
        return results
    
    def _build_consensus(self, successful_results: List[ModelResult], all_results: List[ModelResult], trace_summary: str, agent_name: str = "forensic") -> str:
        analyses_text = "\n\n---\n\n".join([
            f"### {r.model_name}\n\n{r.output}"
            for r in successful_results
        ])
        
        if agent_name == "harness_evaluator":
            consensus_prompt = self._get_harness_consensus_prompt(analyses_text)
        else:
            consensus_prompt = self._get_forensic_consensus_prompt(analyses_text, trace_summary)
        
        
        try:
            aggregator = LLMFactory.create(self.aggregator_model)
            response = aggregator.invoke([HumanMessage(content=consensus_prompt)])
            
            if isinstance(response.content, list):
                consensus_text = "".join([
                    block.get("text", "") 
                    for block in response.content 
                    if block.get("type") == "text"
                ])
            else:
                consensus_text = str(response.content)
            
            return self._build_full_report(all_results, consensus_text)
            
        except Exception as e:
            error_msg = f"**Error during consensus building:** {e}\n\n"
            return error_msg + self._build_full_report(all_results, None)
    
    def _get_harness_consensus_prompt(self, analyses_text: str) -> str:
        return f"""You are synthesizing {len(analyses_text.split('###')) - 1} harness evaluations into ONE definitive assessment.

**ANALYSES TO SYNTHESIZE:**

{analyses_text}

---

**YOUR TASK:**

Create a SINGLE DEFINITIVE harness evaluation report. Do NOT compare what each model said. Instead:

1. **Extract consensus scores** - where models agree on scores, use those; where they differ, use the most justified score
2. **Combine insights** - merge observations about prompt clarity, verifier quality
3. **Produce ONE clear evaluation** as if YOU evaluated the harness yourself

**OUTPUT FORMAT:**

# Harness Evaluation Report

## Harness Overview
[Brief description of what this task harness does]

## Prompt Evaluation

### Clarity & Completeness: [X/3]
**Reason:** [Synthesized justification]

### Realism: [X/3]  
**Reason:** [Synthesized justification]

**Prompt Total: [X/6]**

## Verifier Evaluation

[For each verifier identified, provide:]

### Verifier: [Name]
| Dimension | Score | Reason |
|-----------|-------|--------|
| Correctness | X/1 | [reason] |
| Completeness | X/1 | [reason] |
| Robustness | X/1 | [reason] |
| Atomicity | X/1 | [reason] |

## Overall Assessment
[Brief qualitative summary of harness quality]

## Raw JSON Scores

```json
{{
  "prompt_scores": {{
    "clarity_completeness": {{"score": X, "reason": "..."}},
    "realism": {{"score": X, "reason": "..."}}
  }},
  "verifier_scores": [
    {{
      "verifier_name": "...",
      "correctness": {{"score": X, "reason": "..."}},
      "completeness": {{"score": X, "reason": "..."}},
      "robustness": {{"score": X, "reason": "..."}},
      "atomicity": {{"score": X, "reason": "..."}}
    }}
  ],
  "overall_assessment": "..."
}}
```

---

IMPORTANT:
- Do NOT say "Model A said X, Model B said Y"
- Write as if this is YOUR evaluation
- Include the JSON scores block at the end
"""

    def _get_forensic_consensus_prompt(self, analyses_text: str, trace_summary: str) -> str:
        return f"""You are synthesizing forensic analyses into ONE definitive report.

**GROUND TRUTH (from actual trace file):**
{trace_summary}

---

**ANALYSES TO SYNTHESIZE:**

{analyses_text}

---

**YOUR TASK:**

Create a SINGLE DEFINITIVE forensic report. Do NOT compare models or discuss what each model said. Instead:

1. **Extract the FACTS** that multiple analyses agree on (these are likely correct)
2. **Verify against ground truth** - if an analysis claims X verifiers failed, check if that matches the trace
3. **Produce ONE clear report** as if YOU analyzed the trace yourself

**OUTPUT FORMAT:**

# Forensic Analysis Report

## Summary
[2-3 sentences: How many verifiers failed, main categories of failures]

## Failed Verifiers Analysis

### Failure 1: [Name]
- **What happened:** [One clear explanation]
- **Root cause:** [The actual reason]
- **What should have been done:** [Correct approach]

[Repeat for each failure]

## Model Behavior Patterns
[Any patterns in how the model made mistakes - e.g., gave up after errors, used wrong fields]

## Verdict
[3 paragraph summary:
- Paragraph 1: What the model did correctly
- Paragraph 2: What went wrong
- Paragraph 3: What the model should have done]

---

IMPORTANT: 
- Do NOT say "Model A said X, Model B said Y"
- Do NOT include "Individual Model Contributions" section
- Write as if this is YOUR analysis, synthesized from multiple sources
- Be direct and definitive, not tentative
"""
    
    def _build_full_report(self, all_results: List[ModelResult], consensus_text: Optional[str] = None) -> str:
        successful = [r for r in all_results if r.success]
        failed = [r for r in all_results if not r.success]
        
        unique_models = len(set(r.model_name.split(" (run")[0] for r in all_results))
        
        report = f"""# Multi-Model Consensus Analysis

**Total Runs:** {len(all_results)} ({unique_models} unique model{"s" if unique_models != 1 else ""})
**Succeeded:** {len(successful)} ({', '.join(r.model_name for r in successful) if successful else 'None'})
**Failed:** {len(failed)} ({', '.join(r.model_name for r in failed) if failed else 'None'})
**Aggregator:** {self.aggregator_model}

---

"""
        if consensus_text:
            report += f"{consensus_text}\n\n---\n\n"
        
        report += "# Individual Analyses\n\n"
        
        for r in successful:
            report += f"""
## ✅ {r.model_name} Analysis

{r.output}

---
"""
        
        if failed:
            report += "\n# Failed Models\n\n"
            for r in failed:
                report += f"""
## ❌ {r.model_name} (Failed)

**Error:** {r.error}

---
"""
        
        return report
