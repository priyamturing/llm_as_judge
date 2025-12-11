import concurrent.futures
import json
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple, Type
from collections import Counter
from pydantic import BaseModel, ValidationError
import tiktoken

from backend.strategies.base import (
    ExecutionStrategy,
    StrategyType,
    StrategyResult,
    ModelResult
)
from backend.llm.factory import LLMFactory
from backend.agents.schemas.evaluation import (
    PromptEvaluationScores,
    VerifierEvaluationScores,
    ConsensusPromptScores,
    ConsensusVerifierScores,
    format_prompt_scores_as_prose,
    format_verifier_scores_as_prose,
)
from langchain_core.messages import HumanMessage


def count_tokens(text: str, model: str = "gpt-4") -> int:
    """Count tokens in a text string using tiktoken."""
    try:
        encoding = tiktoken.encoding_for_model(model)
        return len(encoding.encode(text))
    except Exception:
        # Fallback to cl100k_base (GPT-4/GPT-3.5-turbo encoding)
        encoding = tiktoken.get_encoding("cl100k_base")
        return len(encoding.encode(text))


@dataclass
class PromptEvaluationResult(ModelResult):
    structured_scores: Optional[PromptEvaluationScores] = None


@dataclass
class VerifierEvaluationResult(ModelResult):
    structured_scores: Optional[VerifierEvaluationScores] = None


class PromptConsensusStrategy(ExecutionStrategy):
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
        successful_results = [r for r in all_results if r.success and r.structured_scores is not None]
        
        if not successful_results:
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None, None),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "all_failed": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models))
                }
            )
        
        if len(successful_results) == 1:
            single_result = successful_results[0]
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None, single_result.structured_scores),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "single_model_fallback": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models)),
                    "structured_scores": single_result.structured_scores.model_dump() if single_result.structured_scores else None
                }
            )
        
        consensus_output, consensus_scores = self._build_consensus(successful_results, all_results)
        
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
                "aggregator_model": self.aggregator_model,
                "consensus_scores": consensus_scores.model_dump() if consensus_scores else None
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
        model_timeout: int = 1200,
        max_retries: int = 0,
        **kwargs
    ) -> List[PromptEvaluationResult]:
        def run_single(model_name: str, display_name: str) -> PromptEvaluationResult:
            try:
                agent = agent_class(context=context, model_name=model_name, **kwargs)
                output = agent.run()
                structured_scores = agent.get_structured_scores() if hasattr(agent, 'get_structured_scores') else None
                return PromptEvaluationResult(
                    model_name=display_name,
                    output=output,
                    success=True,
                    structured_scores=structured_scores
                )
            except Exception as e:
                return PromptEvaluationResult(
                    model_name=display_name,
                    output="",
                    success=False,
                    error=str(e),
                    structured_scores=None
                )
        
        results = []
        pending_models = list(indexed_models)
        
        for attempt in range(max_retries + 1):
            if not pending_models:
                break
                
            attempt_label = f"(attempt {attempt + 1})" if attempt > 0 else ""
            if attempt > 0:
                import logging
                logging.warning(f"🔄 Retrying {len(pending_models)} failed/timed-out models {attempt_label}")
            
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
                                results.append(PromptEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Timeout after {model_timeout}s",
                                    structured_scores=None
                                ))
                        except Exception as e:
                            import logging
                            logging.warning(f"❌ Model {display} failed: {e}")
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(PromptEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=str(e),
                                    structured_scores=None
                                ))
                except concurrent.futures.TimeoutError:
                    import logging
                    logging.warning(f"⏱️ Global timeout reached, handling incomplete futures...")
                    for future, (model, display) in futures.items():
                        if future not in completed_futures:
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(PromptEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Global timeout after {model_timeout + 60}s",
                                    structured_scores=None
                                ))
                                future.cancel()
                
                pending_models = failed_models
        
        return results
    
    def _build_consensus(
        self,
        successful_results: List[PromptEvaluationResult],
        all_results: List[PromptEvaluationResult]
    ) -> Tuple[str, Optional[ConsensusPromptScores]]:
        import logging
        logging.warning("🔄 Starting prompt consensus building...")
        logging.warning(f"   Successful models: {len(successful_results)}")
        
        prose_sections = []
        for r in successful_results:
            if r.structured_scores:
                prose = format_prompt_scores_as_prose(r.model_name, r.structured_scores)
                prose_sections.append(prose)
        
        prose_input = "\n\n---\n\n".join(prose_sections)
        
        consensus_prompt = f"""You are synthesizing multiple prompt evaluations into ONE definitive assessment.

**MODEL EVALUATIONS:**

{prose_input}

---

**YOUR TASK:**

Create a SINGLE DEFINITIVE prompt evaluation. For each checklist item:
1. Look at what each model scored (PASS or FAIL) and their reasoning
2. Decide on the final score with your own reasoning
3. Explain which model scores you accepted/rejected and why

**OUTPUT FORMAT:**

# Prompt Evaluation Consensus Report

## Clarity & Completeness

### Entities Uniquely Identified
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Action Verb Explicit
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Expected Outcome Defined
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### No Conflicting Instructions
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Decision Criteria Specified
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

## Realism

### Uses Authentic Jira Semantics
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Uses Valid Jira Operations
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Feasible and Consistent
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Plausible Context
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

### Realistic Constraints
**Final Score:** [PASS/FAIL]
**Reason:** [Your synthesized reasoning]
**Consensus Reasoning:** [Which models agreed/disagreed and why you chose this score]

## Overall Assessment
[Brief summary of prompt quality based on consensus]

---

IMPORTANT:
- Write as if this is YOUR evaluation, synthesized from multiple expert opinions
- Be definitive, not tentative
- Include specific reasons for accepting/rejecting each model's assessment
"""
        
        try:
            # Count tokens in the consensus prompt
            token_count = count_tokens(consensus_prompt)
            logging.warning(f"📤 Calling aggregator ({self.aggregator_model}) for prose consensus...")
            logging.warning(f"📊 Consensus prompt: {token_count:,} tokens, {len(consensus_prompt):,} chars")
            
            aggregator = LLMFactory.create(self.aggregator_model, request_timeout=600)  # 10 min for large consensus tasks
            response = aggregator.invoke([HumanMessage(content=consensus_prompt)])
            
            if isinstance(response.content, list):
                consensus_text = "".join([
                    block.get("text", "") 
                    for block in response.content 
                    if isinstance(block, dict) and block.get("type") == "text"
                ])
            else:
                consensus_text = str(response.content)
            
            logging.warning(f"✅ Prose consensus generated ({len(consensus_text)} chars)")
            logging.warning("📊 Extracting structured consensus scores...")
            
            consensus_scores = self._extract_consensus_scores(consensus_text)
            
            if consensus_scores:
                logging.warning("✅ Structured consensus scores extracted")
            else:
                logging.warning("⚠️ Structured extraction failed, using prose-only report")
            
            return self._build_full_report(all_results, consensus_text, consensus_scores), consensus_scores
            
        except Exception as e:
            logging.error(f"❌ Consensus building failed: {e}")
            error_msg = f"**Error during consensus building:** {e}\n\n"
            return error_msg + self._build_full_report(all_results, None, None), None
    
    def _extract_consensus_scores(self, consensus_text: str, max_retries: int = 3) -> Optional[ConsensusPromptScores]:
        import logging
        logging.warning("   Extracting prompt consensus scores...")
        
        base_model = LLMFactory.create("openrouter:google/gemini-2.5-flash-lite", request_timeout=60)
        
        if not hasattr(base_model, 'with_structured_output'):
            logging.warning("⚠️ JSON extraction model doesn't support structured output, skipping extraction")
            return None
        
        structured_model = base_model.with_structured_output(ConsensusPromptScores)  # type: ignore[union-attr]
        
        extraction_prompt = f"""
Extract the structured scores from this consensus report:

{consensus_text}

---

For each checklist item, extract:
- passed: True if "PASS", False if "FAIL"
- reason: The synthesized reasoning
- consensus_reasoning: The explanation of model agreement/disagreement

**CRITICAL:** 
- YOU MUST EXTRACT ALL 10 CHECKLIST ITEMS (5 for Clarity & Completeness + 5 for Realism)
- Do not skip any items. Every item must have a score, reason, and consensus_reasoning.
"""
        
        for attempt in range(max_retries):
            try:
                logging.warning(f"   Structured extraction attempt {attempt + 1}/{max_retries}...")
                result = structured_model.invoke([HumanMessage(content=extraction_prompt)])
                if not isinstance(result, ConsensusPromptScores):
                    result = ConsensusPromptScores.model_validate(result)
                logging.warning(f"   ✅ Extraction successful on attempt {attempt + 1}")
                return result
            except (ValidationError, Exception) as e:
                logging.warning(f"   ⚠️ Attempt {attempt + 1} failed: {type(e).__name__}: {str(e)[:100]}")
                if attempt == max_retries - 1:
                    logging.warning("   ❌ All extraction attempts failed")
                    return None
        
        return None
    
    def _build_full_report(
        self,
        all_results: List[PromptEvaluationResult],
        consensus_text: Optional[str],
        consensus_scores: Optional[ConsensusPromptScores]
    ) -> str:
        successful = [r for r in all_results if r.success]
        failed = [r for r in all_results if not r.success]
        
        unique_models = len(set(r.model_name.split(" (run")[0] for r in all_results))
        
        report = f"""# Multi-Model Prompt Evaluation Consensus

**Total Runs:** {len(all_results)} ({unique_models} unique model{"s" if unique_models != 1 else ""})
**Succeeded:** {len(successful)} ({', '.join(r.model_name for r in successful) if successful else 'None'})
**Failed:** {len(failed)} ({', '.join(r.model_name for r in failed) if failed else 'None'})
**Aggregator:** {self.aggregator_model}

---

"""
        if consensus_text:
            report += f"{consensus_text}\n\n"
            
            if consensus_scores:
                report += "---\n\n## Consensus Structured Scores\n\n```json\n"
                report += json.dumps(consensus_scores.model_dump(), indent=2)
                report += "\n```\n\n"
            
            report += "---\n\n"
        
        report += "# Individual Model Evaluations\n\n"
        
        for r in successful:
            report += f"""
## ✅ {r.model_name} Evaluation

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


class VerifierConsensusStrategy(ExecutionStrategy):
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
        successful_results = [r for r in all_results if r.success and r.structured_scores is not None]
        
        if not successful_results:
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None, None),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "all_failed": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models))
                }
            )
        
        if len(successful_results) == 1:
            single_result = successful_results[0]
            return StrategyResult(
                strategy_type=self.strategy_type,
                final_output=self._build_full_report(all_results, None, single_result.structured_scores),
                model_results=all_results,
                metadata={
                    "consensus_reached": False,
                    "single_model_fallback": True,
                    "total_runs": len(models),
                    "unique_models": len(set(models)),
                    "structured_scores": single_result.structured_scores.model_dump() if single_result.structured_scores else None
                }
            )
        
        consensus_output, consensus_scores = self._build_consensus(successful_results, all_results)
        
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
                "aggregator_model": self.aggregator_model,
                "consensus_scores": consensus_scores.model_dump() if consensus_scores else None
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
        model_timeout: int = 1200,
        max_retries: int = 0,
        **kwargs
    ) -> List[VerifierEvaluationResult]:
        def run_single(model_name: str, display_name: str) -> VerifierEvaluationResult:
            try:
                agent = agent_class(context=context, model_name=model_name, **kwargs)
                output = agent.run()
                structured_scores = agent.get_structured_scores() if hasattr(agent, 'get_structured_scores') else None
                return VerifierEvaluationResult(
                    model_name=display_name,
                    output=output,
                    success=True,
                    structured_scores=structured_scores
                )
            except Exception as e:
                return VerifierEvaluationResult(
                    model_name=display_name,
                    output="",
                    success=False,
                    error=str(e),
                    structured_scores=None
                )
        
        results = []
        pending_models = list(indexed_models)
        
        for attempt in range(max_retries + 1):
            if not pending_models:
                break
                
            attempt_label = f"(attempt {attempt + 1})" if attempt > 0 else ""
            if attempt > 0:
                import logging
                logging.warning(f"🔄 Retrying {len(pending_models)} failed/timed-out models {attempt_label}")
            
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
                                results.append(VerifierEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Timeout after {model_timeout}s",
                                    structured_scores=None
                                ))
                        except Exception as e:
                            import logging
                            logging.warning(f"❌ Model {display} failed: {e}")
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(VerifierEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=str(e),
                                    structured_scores=None
                                ))
                except concurrent.futures.TimeoutError:
                    import logging
                    logging.warning(f"⏱️ Global timeout reached, handling incomplete futures...")
                    for future, (model, display) in futures.items():
                        if future not in completed_futures:
                            failed_models.append((model, display))
                            if attempt == max_retries:
                                results.append(VerifierEvaluationResult(
                                    model_name=display,
                                    output="",
                                    success=False,
                                    error=f"Global timeout after {model_timeout + 60}s",
                                    structured_scores=None
                                ))
                                future.cancel()
                
                pending_models = failed_models
        
        return results
    
    def _build_consensus(
        self,
        successful_results: List[VerifierEvaluationResult],
        all_results: List[VerifierEvaluationResult]
    ) -> Tuple[str, Optional[ConsensusVerifierScores]]:
        import logging
        logging.warning("🔄 Starting consensus building...")
        logging.warning(f"   Successful models: {len(successful_results)}")
        
        prose_sections = []
        for r in successful_results:
            if r.structured_scores:
                prose = format_verifier_scores_as_prose(r.model_name, r.structured_scores)
                prose_sections.append(prose)
        
        prose_input = "\n\n---\n\n".join(prose_sections)
        
        all_verifier_names = set()
        for r in successful_results:
            if r.structured_scores:
                for v in r.structured_scores.verifier_scores:
                    all_verifier_names.add(v.verifier_name)
        
        verifier_sections = ""
        for v_name in sorted(all_verifier_names):
            verifier_sections += f"""
### Verifier: {v_name}

**Correctness**
- Final Score: [0/1]
- Reason: [Your synthesized reasoning]
- Consensus Reasoning: [Which models agreed/disagreed and why]

**Completeness**
- Final Score: [0/1]
- Reason: [Your synthesized reasoning]
- Consensus Reasoning: [Which models agreed/disagreed and why]

**Robustness**
- Final Score: [0/1]
- Reason: [Your synthesized reasoning]
- Consensus Reasoning: [Which models agreed/disagreed and why]

**Atomicity**
- Final Score: [0/1]
- Reason: [Your synthesized reasoning]
- Consensus Reasoning: [Which models agreed/disagreed and why]

"""
        
        consensus_prompt = f"""You are synthesizing multiple verifier evaluations into ONE definitive assessment.

**MODEL EVALUATIONS:**

{prose_input}

---

**YOUR TASK:**

Create a SINGLE DEFINITIVE verifier evaluation. For each verifier and each rubric dimension:
1. Look at what each model scored (0 or 1) and their reasoning
2. Decide on the final score with your own reasoning
3. Explain which model scores you accepted/rejected and why

**OUTPUT FORMAT:**

# Verifier Evaluation Consensus Report

{verifier_sections}

## Overall Assessment
[Brief summary of verifier quality based on consensus]

---

IMPORTANT:
- Write as if this is YOUR evaluation, synthesized from multiple expert opinions
- Be definitive, not tentative
- Include specific reasons for accepting/rejecting each model's assessment
"""
        
        try:
            # Count tokens in the consensus prompt
            token_count = count_tokens(consensus_prompt)
            logging.warning(f"   Total verifiers: {len(all_verifier_names)}")
            logging.warning(f"📤 Calling aggregator ({self.aggregator_model}) for prose consensus...")
            logging.warning(f"📊 Consensus prompt: {token_count:,} tokens, {len(consensus_prompt):,} chars")
            
            aggregator = LLMFactory.create(self.aggregator_model, request_timeout=600)  # 10 min for large consensus tasks
            response = aggregator.invoke([HumanMessage(content=consensus_prompt)])
            
            if isinstance(response.content, list):
                consensus_text = "".join([
                    block.get("text", "") 
                    for block in response.content 
                    if isinstance(block, dict) and block.get("type") == "text"
                ])
            else:
                consensus_text = str(response.content)
            
            logging.warning(f"✅ Prose consensus generated ({len(consensus_text)} chars)")
            logging.warning("📊 Extracting structured consensus scores...")
            
            consensus_scores = self._extract_consensus_scores(consensus_text, list(all_verifier_names))
            
            if consensus_scores:
                logging.warning("✅ Structured consensus scores extracted")
            else:
                logging.warning("⚠️ Structured extraction failed, using prose-only report")
            
            return self._build_full_report(all_results, consensus_text, consensus_scores), consensus_scores
            
        except Exception as e:
            logging.error(f"❌ Consensus building failed: {e}")
            error_msg = f"**Error during consensus building:** {e}\n\n"
            return error_msg + self._build_full_report(all_results, None, None), None
    
    def _extract_consensus_scores(
        self,
        consensus_text: str,
        verifier_names: List[str],
        max_retries: int = 3
    ) -> Optional[ConsensusVerifierScores]:
        import logging
        
        logging.warning(f"   Extracting scores for {len(verifier_names)} verifiers...")
        
        base_model = LLMFactory.create("openrouter:google/gemini-2.5-flash-lite", request_timeout=60)
        
        if not hasattr(base_model, 'with_structured_output'):
            logging.warning("⚠️ JSON extraction model doesn't support structured output, skipping extraction")
            return None
        
        structured_model = base_model.with_structured_output(ConsensusVerifierScores)  # type: ignore[union-attr]
        
        extraction_prompt = f"""
Extract the structured scores from this consensus report:

{consensus_text}

---

The verifiers to extract are: {verifier_names}

For each verifier and each dimension (Correctness, Completeness, Robustness, Atomicity), extract:
- score: 0 or 1
- reason: The synthesized reasoning
- consensus_reasoning: The explanation of model agreement/disagreement

**CRITICAL:** 
- YOU MUST EXTRACT SCORES FOR ALL {len(verifier_names)} VERIFIERS listed above
- Each verifier must have scores for ALL 4 DIMENSIONS (Correctness, Completeness, Robustness, Atomicity)
- Do not skip any verifiers or dimensions. Every score must have a reason and consensus_reasoning.
- Total items to extract: {len(verifier_names) * 4} (verifiers × dimensions)
"""
        
        for attempt in range(max_retries):
            try:
                logging.warning(f"   Structured extraction attempt {attempt + 1}/{max_retries}...")
                result = structured_model.invoke([HumanMessage(content=extraction_prompt)])
                if not isinstance(result, ConsensusVerifierScores):
                    result = ConsensusVerifierScores.model_validate(result)
                logging.warning(f"   ✅ Extraction successful on attempt {attempt + 1}")
                return result
            except (ValidationError, Exception) as e:
                logging.warning(f"   ⚠️ Attempt {attempt + 1} failed: {type(e).__name__}: {str(e)[:100]}")
                if attempt == max_retries - 1:
                    logging.warning("   ❌ All extraction attempts failed")
                    return None
        
        return None
    
    def _build_full_report(
        self,
        all_results: List[VerifierEvaluationResult],
        consensus_text: Optional[str],
        consensus_scores: Optional[ConsensusVerifierScores]
    ) -> str:
        successful = [r for r in all_results if r.success]
        failed = [r for r in all_results if not r.success]
        
        unique_models = len(set(r.model_name.split(" (run")[0] for r in all_results))
        
        report = f"""# Multi-Model Verifier Evaluation Consensus

**Total Runs:** {len(all_results)} ({unique_models} unique model{"s" if unique_models != 1 else ""})
**Succeeded:** {len(successful)} ({', '.join(r.model_name for r in successful) if successful else 'None'})
**Failed:** {len(failed)} ({', '.join(r.model_name for r in failed) if failed else 'None'})
**Aggregator:** {self.aggregator_model}

---

"""
        if consensus_text:
            report += f"{consensus_text}\n\n"
            
            if consensus_scores:
                report += "---\n\n## Consensus Structured Scores\n\n```json\n"
                report += json.dumps(consensus_scores.model_dump(), indent=2)
                report += "\n```\n\n"
            
            report += "---\n\n"
        
        report += "# Individual Model Evaluations\n\n"
        
        for r in successful:
            report += f"""
## ✅ {r.model_name} Evaluation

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

