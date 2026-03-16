"""Audit trail for tracking all agent invocations and decisions."""
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


class AuditTrail:
    """Persistent logging system for agent invocations and decisions."""
    
    def __init__(self, enable_redaction: bool = True):
        self.enable_redaction = enable_redaction
        self.logs: List[Dict[str, Any]] = []
        self.log_path = Path("audit_logs")
        self.log_path.mkdir(exist_ok=True)
        self.current_log_file = self.log_path / f"audit_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.jsonl"
    
    def log_agent_invocation(
        self,
        agent_id: str,
        stage: str,
        model: str,
        prompt: str,
        response: str,
        token_count: Dict[str, int]
    ) -> None:
        """Log a Bedrock agent invocation."""
        log_entry = {
            "type": "agent_invocation",
            "timestamp": datetime.utcnow().isoformat(),
            "agent_id": agent_id,
            "stage": stage,
            "model": model,
            "prompt": self._redact_sensitive_data(prompt) if self.enable_redaction else prompt,
            "response": self._redact_sensitive_data(response) if self.enable_redaction else response,
            "token_count": token_count
        }
        
        self._write_log(log_entry)
    
    def log_user_steering(
        self,
        stage: str,
        user_input: str,
        context_modification: Dict[str, Any]
    ) -> None:
        """Log user steering intervention."""
        log_entry = {
            "type": "user_steering",
            "timestamp": datetime.utcnow().isoformat(),
            "stage": stage,
            "user_input": self._redact_sensitive_data(user_input) if self.enable_redaction else user_input,
            "context_modification": context_modification
        }
        
        self._write_log(log_entry)
    
    def log_error(
        self,
        stage: str,
        error_type: str,
        error_message: str,
        context: Optional[Dict[str, Any]] = None
    ) -> None:
        """Log an error occurrence."""
        log_entry = {
            "type": "error",
            "timestamp": datetime.utcnow().isoformat(),
            "stage": stage,
            "error_type": error_type,
            "error_message": error_message,
            "context": context or {}
        }
        
        self._write_log(log_entry)
    
    def log_stage_transition(
        self,
        from_stage: str,
        to_stage: str,
        artifacts_passed: List[str]
    ) -> None:
        """Log transition between SDLC stages."""
        log_entry = {
            "type": "stage_transition",
            "timestamp": datetime.utcnow().isoformat(),
            "from_stage": from_stage,
            "to_stage": to_stage,
            "artifacts_passed": artifacts_passed
        }
        
        self._write_log(log_entry)
    
    def query_logs(
        self,
        log_type: Optional[str] = None,
        stage: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Query logs with filters."""
        filtered_logs = self.logs
        
        if log_type:
            filtered_logs = [log for log in filtered_logs if log.get("type") == log_type]
        
        if stage:
            filtered_logs = [log for log in filtered_logs if log.get("stage") == stage]
        
        if start_date:
            filtered_logs = [log for log in filtered_logs if log.get("timestamp", "") >= start_date]
        
        if end_date:
            filtered_logs = [log for log in filtered_logs if log.get("timestamp", "") <= end_date]
        
        return filtered_logs
    
    def _redact_sensitive_data(self, text: str) -> str:
        """Redact sensitive information from text."""
        # Redact email addresses
        text = re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', '[EMAIL]', text)
        
        # Redact API keys and tokens
        text = re.sub(r'\b[A-Za-z0-9]{32,}\b', '[TOKEN]', text)
        
        # Redact AWS access keys
        text = re.sub(r'AKIA[0-9A-Z]{16}', '[AWS_KEY]', text)
        
        return text
    
    def _write_log(self, log_entry: Dict[str, Any]) -> None:
        """Write log entry to file and memory."""
        self.logs.append(log_entry)
        
        with open(self.current_log_file, "a") as f:
            f.write(json.dumps(log_entry) + "\n")
