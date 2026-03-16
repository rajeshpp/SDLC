"""Factory for creating Bedrock agents."""
from typing import Dict
from .bedrock_agent import BedrockAgent


class AgentFactory:
    """Factory for creating specialized Bedrock agents."""
    
    def __init__(self, default_model_id: str, region: str = "us-east-1"):
        self.default_model_id = default_model_id
        self.region = region
        self._agent_cache: Dict[str, BedrockAgent] = {}
    
    def create_agent(self, stage: str, model_id: str = None) -> BedrockAgent:
        """Create or retrieve cached agent for a stage."""
        model = model_id or self.default_model_id
        cache_key = f"{stage}_{model}"
        
        if cache_key not in self._agent_cache:
            self._agent_cache[cache_key] = BedrockAgent(model, self.region)
        
        return self._agent_cache[cache_key]
    
    def clear_cache(self) -> None:
        """Clear agent cache."""
        self._agent_cache.clear()
