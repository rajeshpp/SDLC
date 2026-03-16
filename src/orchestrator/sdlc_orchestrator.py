"""Central orchestrator for SDLC pipeline management."""
import json
import time
from typing import Any, Dict, List, Optional
from ..config.config import FrameworkConfig, SDLC_STAGES
from ..context.context_window import ContextWindow
from ..audit.audit_trail import AuditTrail
from ..agents.agent_factory import AgentFactory
from ..verification.verification_validator import VerificationValidator
from ..speech.nova_speech_handler import NovaSpeechHandler
from .pipeline import Pipeline


class SDLCOrchestrator:
    """Central coordinator for SDLC pipeline management."""
    
    def __init__(self, config: FrameworkConfig):
        self.config = config
        self.context_window = ContextWindow(
            max_size_mb=config.max_context_size_mb,
            enable_compression=config.enable_compression
        )
        self.audit_trail = AuditTrail(enable_redaction=config.audit_redaction_enabled)
        self.agent_factory = AgentFactory(
            default_model_id=config.bedrock_model_id,
            region=config.aws_region
        )
        self.validator = VerificationValidator(
            coverage_threshold=config.code_coverage_threshold,
            enable_security_scan=config.enable_security_scan
        )
        self.speech_handler = NovaSpeechHandler(
            region=config.aws_region,
            confidence_threshold=config.speech_confidence_threshold
        )
        self.pipeline = Pipeline()
        self.steering_history: List[Dict[str, Any]] = []
        self.current_stage_index = 0
        self._setup_pipeline()
    
    def _setup_pipeline(self) -> None:
        """Initialize pipeline with SDLC stages."""
        for stage in SDLC_STAGES:
            self.pipeline.add_stage(
                name=stage,
                executor=lambda input_data, s=stage: self._execute_stage(s, input_data),
                requires_approval=not self.config.autonomous_mode
            )
    
    def start(self, initial_requirements: str, use_voice: bool = False) -> Dict[str, Any]:
        """Start SDLC pipeline with initial requirements."""
        if use_voice and self.config.voice_mode:
            self.speech_handler.enable_voice_mode()
        
        # Store initial requirements
        initial_context = {"user_input": initial_requirements}
        self.context_window.store_artifact("Initial", initial_context)
        
        # Execute pipeline
        if self.config.autonomous_mode:
            return self._run_autonomous_mode(initial_requirements)
        else:
            return self._run_interactive_mode(initial_requirements)
    
    def _run_autonomous_mode(self, requirements: str) -> Dict[str, Any]:
        """Execute all stages autonomously."""
        current_input = {"requirements": requirements}
        results = {}
        
        for stage in SDLC_STAGES:
            try:
                output = self._execute_stage_with_retry(stage, current_input)
                results[stage] = output
                current_input = output
                
                # Log stage transition
                self.audit_trail.log_stage_transition(
                    from_stage=stage if stage != SDLC_STAGES[0] else "Initial",
                    to_stage=stage,
                    artifacts_passed=list(output.keys())
                )
            except Exception as e:
                self.audit_trail.log_error(stage, type(e).__name__, str(e))
                return {
                    "success": False,
                    "failed_stage": stage,
                    "error": str(e),
                    "completed_stages": results
                }
        
        return {
            "success": True,
            "results": results,
            "pipeline_state": self.pipeline.save_state()
        }
    
    def _run_interactive_mode(self, requirements: str) -> Dict[str, Any]:
        """Execute stages with user interaction."""
        return {
            "success": True,
            "mode": "interactive",
            "message": "Pipeline ready. Call execute_next_stage() to proceed.",
            "current_stage": SDLC_STAGES[0]
        }
    
    def execute_next_stage(self, user_approval: bool = True) -> Dict[str, Any]:
        """Execute next stage in interactive mode."""
        if self.current_stage_index >= len(SDLC_STAGES):
            return {"success": False, "message": "All stages completed"}
        
        if not user_approval:
            return {"success": False, "message": "User did not approve stage execution"}
        
        stage = SDLC_STAGES[self.current_stage_index]
        context = self.context_window.get_latest_artifacts()
        
        try:
            output = self._execute_stage(stage, context)
            self.current_stage_index += 1
            
            return {
                "success": True,
                "stage": stage,
                "output": output,
                "next_stage": SDLC_STAGES[self.current_stage_index] if self.current_stage_index < len(SDLC_STAGES) else None
            }
        except Exception as e:
            self.audit_trail.log_error(stage, type(e).__name__, str(e))
            return {
                "success": False,
                "stage": stage,
                "error": str(e)
            }
    
    def _execute_stage(self, stage: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single SDLC stage."""
        agent = self.agent_factory.create_agent(stage)
        
        # Invoke agent
        response = agent.invoke(stage, input_data)
        
        if not response["success"]:
            raise Exception(f"Agent invocation failed: {response.get('error')}")
        
        # Log invocation
        self.audit_trail.log_agent_invocation(
            agent_id=f"{stage}_agent",
            stage=stage,
            model=response["model"],
            prompt=str(input_data),
            response=response["output"],
            token_count=response["token_count"]
        )
        
        # Parse and store output
        try:
            output = json.loads(response["output"])
        except json.JSONDecodeError:
            output = {"raw_output": response["output"]}
        
        # Validate artifact
        validation = self.validator.validate_artifact(stage, output, input_data)
        output["validation"] = validation
        
        # Store in context
        self.context_window.store_artifact(stage, output)
        
        return output
    
    def _execute_stage_with_retry(self, stage: str, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute stage with retry logic."""
        last_error = None
        
        for attempt in range(self.config.max_retries + 1):
            try:
                return self._execute_stage(stage, input_data)
            except Exception as e:
                last_error = e
                if attempt < self.config.max_retries:
                    time.sleep(2 ** attempt)  # Exponential backoff
        
        raise last_error
    
    def apply_steering(self, stage: str, user_input: str) -> Dict[str, Any]:
        """Apply user steering at any stage."""
        steering_entry = {
            "timestamp": time.time(),
            "stage": stage,
            "user_input": user_input
        }
        self.steering_history.append(steering_entry)
        
        # Log steering
        self.audit_trail.log_user_steering(
            stage=stage,
            user_input=user_input,
            context_modification={"steering_applied": True}
        )
        
        # Update context with steering
        current_context = self.context_window.get_latest_artifacts()
        current_context["steering"] = user_input
        
        # Re-execute stage with steering
        try:
            output = self._execute_stage(stage, current_context)
            return {
                "success": True,
                "stage": stage,
                "output": output
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e)
            }
    
    def get_progress(self) -> Dict[str, Any]:
        """Get current pipeline progress."""
        return {
            "current_stage_index": self.current_stage_index,
            "total_stages": len(SDLC_STAGES),
            "current_stage": SDLC_STAGES[self.current_stage_index] if self.current_stage_index < len(SDLC_STAGES) else "Completed",
            "completed_stages": SDLC_STAGES[:self.current_stage_index],
            "pipeline_state": self.pipeline.save_state()
        }
    
    def save_state(self) -> Dict[str, Any]:
        """Save orchestrator state for recovery."""
        return {
            "current_stage_index": self.current_stage_index,
            "steering_history": self.steering_history,
            "pipeline_state": self.pipeline.save_state(),
            "context_artifacts": self.context_window.get_latest_artifacts()
        }
    
    def restore_state(self, state: Dict[str, Any]) -> None:
        """Restore orchestrator state."""
        self.current_stage_index = state["current_stage_index"]
        self.steering_history = state["steering_history"]
        self.pipeline.restore_state(state["pipeline_state"])
