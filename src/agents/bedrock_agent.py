"""Bedrock agent integration for SDLC stages."""
import boto3
import json
from typing import Any, Dict, Optional
from botocore.exceptions import ClientError


class BedrockAgent:
    """Specialized AI agent powered by Amazon Bedrock Nova models."""
    
    def __init__(self, model_id: str, region: str = "us-east-1"):
        self.model_id = model_id
        self.region = region
        self.client = boto3.client("bedrock-runtime", region_name=region)
        self.prompt_templates = self._load_prompt_templates()
    
    def invoke(
        self,
        stage: str,
        context: Dict[str, Any],
        user_input: Optional[str] = None
    ) -> Dict[str, Any]:
        """Invoke Bedrock agent for a specific SDLC stage."""
        prompt = self._build_prompt(stage, context, user_input)
        
        try:
            response = self._call_bedrock(prompt)
            
            return {
                "success": True,
                "output": response["output"],
                "token_count": response["token_count"],
                "model": self.model_id
            }
        except ClientError as e:
            return {
                "success": False,
                "error": str(e),
                "error_type": "ClientError"
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "error_type": type(e).__name__
            }
    
    def _call_bedrock(self, prompt: str) -> Dict[str, Any]:
        """Call Amazon Bedrock API."""
        request_body = {
            "messages": [
                {
                    "role": "user",
                    "content": [{"text": prompt}]
                }
            ],
            "inferenceConfig": {
                "maxTokens": 4096,
                "temperature": 0.7
            }
        }
        
        response = self.client.converse(
            modelId=self.model_id,
            messages=request_body["messages"],
            inferenceConfig=request_body["inferenceConfig"]
        )
        
        output_text = response["output"]["message"]["content"][0]["text"]
        
        return {
            "output": output_text,
            "token_count": {
                "input": response["usage"]["inputTokens"],
                "output": response["usage"]["outputTokens"],
                "total": response["usage"]["totalTokens"]
            }
        }
    
    def _build_prompt(
        self,
        stage: str,
        context: Dict[str, Any],
        user_input: Optional[str]
    ) -> str:
        """Build prompt for specific SDLC stage."""
        template = self.prompt_templates.get(stage, self.prompt_templates["default"])
        
        context_str = json.dumps(context, indent=2)
        user_input_str = user_input or "No additional user input provided."
        
        return template.format(
            context=context_str,
            user_input=user_input_str
        )
    
    def _load_prompt_templates(self) -> Dict[str, str]:
        """Load prompt templates for each SDLC stage."""
        return {
            "Requirements": """You are a requirements analyst. Based on the following context and user input, generate structured requirements.

Context:
{context}

User Input:
{user_input}

Generate a JSON response with:
- user_stories: List of user stories
- acceptance_criteria: List of acceptance criteria for each story
- technical_constraints: List of technical constraints
- clarifying_questions: List of questions if requirements are ambiguous

Respond ONLY with valid JSON.""",
            
            "Design": """You are a software architect. Based on the requirements, create a comprehensive design.

Context:
{context}

User Input:
{user_input}

Generate a JSON response with:
- architecture: High-level architecture description
- api_specs: API endpoint specifications
- data_models: Data model definitions
- component_diagram: Text description of component relationships

Respond ONLY with valid JSON.""",
            
            "Implementation": """You are a software developer. Based on the design specifications, generate code artifacts.

Context:
{context}

User Input:
{user_input}

Generate a JSON response with:
- code_artifacts: Dictionary mapping file paths to code content
- dependencies: List of required dependencies
- configuration: Configuration files needed

Respond ONLY with valid JSON.""",
            
            "Testing": """You are a QA engineer. Based on the implementation, generate comprehensive test cases.

Context:
{context}

User Input:
{user_input}

Generate a JSON response with:
- test_cases: List of test cases with descriptions and expected outcomes
- coverage: Estimated code coverage percentage
- test_data: Sample test data needed

Respond ONLY with valid JSON.""",
            
            "Deployment": """You are a DevOps engineer. Based on the implementation, create deployment configuration.

Context:
{context}

User Input:
{user_input}

Generate a JSON response with:
- deployment_config: Deployment configuration details
- infrastructure: Infrastructure requirements
- monitoring: Monitoring and logging setup

Respond ONLY with valid JSON.""",
            
            "default": """Analyze the following context and user input, then provide a structured response.

Context:
{context}

User Input:
{user_input}

Respond with a JSON object containing relevant information."""
        }
