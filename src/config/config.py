"""Configuration management for SDLC Nova Framework."""
from dataclasses import dataclass
from typing import Optional


@dataclass
class FrameworkConfig:
    """Framework configuration settings."""
    
    # Feature flags
    autonomous_mode: bool = False
    voice_mode: bool = False
    
    # AWS Configuration
    aws_region: str = "us-east-1"
    bedrock_model_id: str = "amazon.nova-pro-v1:0"
    
    # Pipeline settings
    max_retries: int = 1
    enable_parallel_execution: bool = False
    
    # Verification settings
    code_coverage_threshold: float = 0.8
    enable_security_scan: bool = True
    
    # Audit settings
    enable_audit_trail: bool = True
    audit_redaction_enabled: bool = True
    
    # Context settings
    max_context_size_mb: int = 100
    enable_compression: bool = True
    
    # Speech settings
    speech_confidence_threshold: float = 0.7
    enable_barge_in: bool = True


# SDLC Stage definitions (active stages only)
SDLC_STAGES = [
    "Requirements",
    "System Design",
    "Database Design",
    "API Specification",
    "Implementation",
    "Code Review",
    "Testing",
]

# Stages intentionally disabled in this release
DISABLED_STAGES = ["Deployment"]
