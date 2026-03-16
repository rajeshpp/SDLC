"""Verification and validation framework for SDLC artifacts."""
import re
import ast
from typing import Any, Dict, List, Optional


class VerificationValidator:
    """Analyzes and validates SDLC artifacts and outputs."""
    
    def __init__(self, coverage_threshold: float = 0.8, enable_security_scan: bool = True):
        self.coverage_threshold = coverage_threshold
        self.enable_security_scan = enable_security_scan
    
    def validate_artifact(
        self,
        stage: str,
        artifact: Dict[str, Any],
        requirements: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Validate artifact against requirements and quality standards."""
        validation_result = {
            "stage": stage,
            "is_valid": True,
            "issues": [],
            "compliance_report": {}
        }
        
        # Stage-specific validation
        if stage == "Requirements":
            validation_result = self._validate_requirements(artifact, validation_result)
        elif stage == "Design":
            validation_result = self._validate_design(artifact, requirements, validation_result)
        elif stage == "Implementation":
            validation_result = self._validate_implementation(artifact, validation_result)
        elif stage == "Testing":
            validation_result = self._validate_testing(artifact, validation_result)
        
        validation_result["is_valid"] = len(validation_result["issues"]) == 0
        
        return validation_result
    
    def _validate_requirements(
        self,
        artifact: Dict[str, Any],
        result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate requirements artifact."""
        if "user_stories" not in artifact or not artifact["user_stories"]:
            result["issues"].append("Missing or empty user stories")
        
        if "acceptance_criteria" not in artifact or not artifact["acceptance_criteria"]:
            result["issues"].append("Missing or empty acceptance criteria")
        
        result["compliance_report"]["requirements_count"] = len(artifact.get("user_stories", []))
        
        return result
    
    def _validate_design(
        self,
        artifact: Dict[str, Any],
        requirements: Optional[Dict[str, Any]],
        result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate design artifact."""
        if "architecture" not in artifact:
            result["issues"].append("Missing architecture specification")
        
        if "api_specs" not in artifact:
            result["issues"].append("Missing API specifications")
        
        # Check consistency with requirements
        if requirements:
            result["compliance_report"]["requirements_coverage"] = self._check_requirements_coverage(
                artifact, requirements
            )
        
        return result
    
    def _validate_implementation(
        self,
        artifact: Dict[str, Any],
        result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate implementation artifact with static analysis."""
        if "code_artifacts" not in artifact:
            result["issues"].append("Missing code artifacts")
            return result
        
        code_artifacts = artifact["code_artifacts"]
        
        for filepath, code in code_artifacts.items():
            # Syntax validation
            if filepath.endswith(".py"):
                syntax_issues = self._validate_python_syntax(code)
                result["issues"].extend(syntax_issues)
            
            # Security scanning
            if self.enable_security_scan:
                security_issues = self._scan_security(code)
                result["issues"].extend(security_issues)
        
        result["compliance_report"]["files_analyzed"] = len(code_artifacts)
        
        return result
    
    def _validate_testing(
        self,
        artifact: Dict[str, Any],
        result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Validate testing artifact."""
        if "test_cases" not in artifact or not artifact["test_cases"]:
            result["issues"].append("Missing or empty test cases")
        
        coverage = artifact.get("coverage", 0)
        if coverage < self.coverage_threshold:
            result["issues"].append(
                f"Code coverage {coverage} below threshold {self.coverage_threshold}"
            )
        
        result["compliance_report"]["coverage"] = coverage
        result["compliance_report"]["test_count"] = len(artifact.get("test_cases", []))
        
        return result
    
    def _validate_python_syntax(self, code: str) -> List[str]:
        """Validate Python code syntax."""
        issues = []
        try:
            ast.parse(code)
        except SyntaxError as e:
            issues.append(f"Syntax error: {e}")
        
        return issues
    
    def _scan_security(self, code: str) -> List[str]:
        """Perform basic security scanning."""
        issues = []
        
        # Check for common security issues
        if re.search(r'eval\s*\(', code):
            issues.append("Security: Use of eval() detected")
        
        if re.search(r'exec\s*\(', code):
            issues.append("Security: Use of exec() detected")
        
        if re.search(r'password\s*=\s*["\'][^"\']+["\']', code, re.IGNORECASE):
            issues.append("Security: Hardcoded password detected")
        
        return issues
    
    def _check_requirements_coverage(
        self,
        design: Dict[str, Any],
        requirements: Dict[str, Any]
    ) -> float:
        """Check how well design covers requirements."""
        # Simplified coverage check
        req_count = len(requirements.get("user_stories", []))
        if req_count == 0:
            return 1.0
        
        # In production, this would do semantic matching
        return 0.85  # Placeholder
