"""Pipeline component for SDLC stage execution."""
from typing import Any, Dict, Optional, Callable
from enum import Enum


class PipelineStatus(Enum):
    """Pipeline execution status."""
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class PipelineStage:
    """Represents a single SDLC stage in the pipeline."""
    
    def __init__(
        self,
        name: str,
        executor: Callable,
        requires_approval: bool = False
    ):
        self.name = name
        self.executor = executor
        self.requires_approval = requires_approval
        self.status = PipelineStatus.PENDING
        self.input_data: Optional[Dict[str, Any]] = None
        self.output_data: Optional[Dict[str, Any]] = None
        self.error: Optional[str] = None
    
    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the stage with given input."""
        self.status = PipelineStatus.RUNNING
        self.input_data = input_data
        
        try:
            self.output_data = self.executor(input_data)
            self.status = PipelineStatus.COMPLETED
            return self.output_data
        except Exception as e:
            self.status = PipelineStatus.FAILED
            self.error = str(e)
            raise
    
    def pause(self) -> None:
        """Pause stage execution."""
        self.status = PipelineStatus.PAUSED
    
    def resume(self) -> None:
        """Resume stage execution."""
        self.status = PipelineStatus.RUNNING


class Pipeline:
    """Manages SDLC stage pipeline execution."""
    
    def __init__(self):
        self.stages: list[PipelineStage] = []
        self.current_stage_index: int = 0
        self.pipeline_state: Dict[str, Any] = {}
    
    def add_stage(
        self,
        name: str,
        executor: Callable,
        requires_approval: bool = False
    ) -> None:
        """Add a stage to the pipeline."""
        stage = PipelineStage(name, executor, requires_approval)
        self.stages.append(stage)
    
    def execute_next_stage(self, input_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Execute the next stage in the pipeline."""
        if self.current_stage_index >= len(self.stages):
            return None
        
        stage = self.stages[self.current_stage_index]
        
        if stage.requires_approval and not self._is_approved(stage.name):
            stage.pause()
            return None
        
        output = stage.execute(input_data)
        self.current_stage_index += 1
        
        return output
    
    def get_current_stage(self) -> Optional[PipelineStage]:
        """Get the current stage being executed."""
        if self.current_stage_index < len(self.stages):
            return self.stages[self.current_stage_index]
        return None
    
    def save_state(self) -> Dict[str, Any]:
        """Save pipeline state for recovery."""
        return {
            "current_stage_index": self.current_stage_index,
            "stages": [
                {
                    "name": stage.name,
                    "status": stage.status.value,
                    "output_data": stage.output_data
                }
                for stage in self.stages
            ]
        }
    
    def restore_state(self, state: Dict[str, Any]) -> None:
        """Restore pipeline state from saved state."""
        self.current_stage_index = state["current_stage_index"]
        
        for i, stage_state in enumerate(state["stages"]):
            if i < len(self.stages):
                self.stages[i].status = PipelineStatus(stage_state["status"])
                self.stages[i].output_data = stage_state["output_data"]
    
    def reset(self) -> None:
        """Reset pipeline to initial state."""
        self.current_stage_index = 0
        for stage in self.stages:
            stage.status = PipelineStatus.PENDING
            stage.input_data = None
            stage.output_data = None
            stage.error = None
    
    def _is_approved(self, stage_name: str) -> bool:
        """Check if stage is approved for execution."""
        # In production, this would check approval status
        return self.pipeline_state.get(f"{stage_name}_approved", False)
