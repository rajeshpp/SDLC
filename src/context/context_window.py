"""Context management for SDLC artifacts."""
import json
import zlib
from datetime import datetime
from typing import Any, Dict, List, Optional
from pathlib import Path


class ContextWindow:
    """Manages SDLC artifacts and context across pipeline stages."""
    
    def __init__(self, max_size_mb: int = 100, enable_compression: bool = True):
        self.max_size_mb = max_size_mb
        self.enable_compression = enable_compression
        self.artifacts: Dict[str, List[Dict[str, Any]]] = {}
        self.current_version: Dict[str, int] = {}
        self.storage_path = Path("context_storage")
        self.storage_path.mkdir(exist_ok=True)
    
    def store_artifact(self, stage: str, artifact: Dict[str, Any]) -> int:
        """Store artifact for a specific stage with versioning."""
        if stage not in self.artifacts:
            self.artifacts[stage] = []
            self.current_version[stage] = 0
        
        version = self.current_version[stage] + 1
        versioned_artifact = {
            "version": version,
            "timestamp": datetime.utcnow().isoformat(),
            "data": artifact
        }
        
        self.artifacts[stage].append(versioned_artifact)
        self.current_version[stage] = version
        
        # Persist to disk
        self._persist_artifact(stage, versioned_artifact)
        
        return version
    
    def get_artifact(self, stage: str, version: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Retrieve artifact for a stage, optionally by version."""
        if stage not in self.artifacts or not self.artifacts[stage]:
            return None
        
        if version is None:
            return self.artifacts[stage][-1]["data"]
        
        for artifact in self.artifacts[stage]:
            if artifact["version"] == version:
                return artifact["data"]
        
        return None
    
    def get_latest_artifacts(self) -> Dict[str, Any]:
        """Get the latest artifact from each stage."""
        return {
            stage: artifacts[-1]["data"]
            for stage, artifacts in self.artifacts.items()
            if artifacts
        }
    
    def rollback(self, stage: str, version: int) -> bool:
        """Rollback to a specific version of a stage artifact."""
        if stage not in self.artifacts:
            return False
        
        target_idx = None
        for idx, artifact in enumerate(self.artifacts[stage]):
            if artifact["version"] == version:
                target_idx = idx
                break
        
        if target_idx is None:
            return False
        
        # Remove versions after target
        self.artifacts[stage] = self.artifacts[stage][:target_idx + 1]
        self.current_version[stage] = version
        return True
    
    def validate_schema(self, stage: str, artifact: Dict[str, Any]) -> bool:
        """Validate artifact against expected schema for stage."""
        required_fields = {
            "Requirements": ["user_stories", "acceptance_criteria"],
            "Design": ["architecture", "api_specs"],
            "Implementation": ["code_artifacts"],
            "Testing": ["test_cases", "coverage"],
            "Deployment": ["deployment_config"]
        }
        
        if stage not in required_fields:
            return False
        
        return all(field in artifact for field in required_fields[stage])
    
    def _persist_artifact(self, stage: str, artifact: Dict[str, Any]) -> None:
        """Persist artifact to disk."""
        stage_path = self.storage_path / stage
        stage_path.mkdir(exist_ok=True)
        
        filename = f"v{artifact['version']}.json"
        filepath = stage_path / filename
        
        data = json.dumps(artifact)
        if self.enable_compression:
            data = zlib.compress(data.encode())
            filepath = filepath.with_suffix(".json.gz")
        
        with open(filepath, "wb" if self.enable_compression else "w") as f:
            f.write(data)
    
    def check_corruption(self) -> bool:
        """Check for context corruption."""
        try:
            for stage, artifacts in self.artifacts.items():
                for artifact in artifacts:
                    if not isinstance(artifact, dict):
                        return True
                    if "version" not in artifact or "data" not in artifact:
                        return True
            return False
        except Exception:
            return True
    
    def get_size_mb(self) -> float:
        """Calculate current context size in MB."""
        total_size = sum(
            len(json.dumps(artifact).encode())
            for artifacts in self.artifacts.values()
            for artifact in artifacts
        )
        return total_size / (1024 * 1024)
