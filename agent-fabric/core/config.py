"""
Configuration for Agent Fabric
"""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class AgentConfig:
    """Configuration for agent fabric"""
    
    # Service Configuration
    service_name: str = os.getenv("AGENT_SERVICE_NAME", "quantum-agent-fabric")
    service_version: str = os.getenv("AGENT_SERVICE_VERSION", "1.0.0")
    
    # API Configuration
    api_host: str = os.getenv("AGENT_API_HOST", "0.0.0.0")
    api_port: int = int(os.getenv("AGENT_API_PORT", "8000"))
    
    # LangGraph Configuration
    max_iterations: int = int(os.getenv("MAX_ITERATIONS", "10"))
    timeout_seconds: int = int(os.getenv("TIMEOUT_SECONDS", "300"))
    
    # Tool Configuration
    tool_timeout: int = int(os.getenv("TOOL_TIMEOUT", "30"))
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))
    
    # Java Services Configuration
    java_services_base_url: str = os.getenv("JAVA_SERVICES_BASE_URL", "http://localhost:8080")
    java_services_timeout: int = int(os.getenv("JAVA_SERVICES_TIMEOUT", "30"))
    
    # Database Configuration
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379")
    postgres_url: str = os.getenv("POSTGRES_URL", "postgresql://quantum_admin:quantum_password@localhost:5432/quantum_platform")
    
    # Security Configuration
    jwt_secret: str = os.getenv("JWT_SECRET", "quantum-secret-key")
    enable_auth: bool = os.getenv("ENABLE_AUTH", "true").lower() == "true"
    
    # Logging Configuration
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    enable_debug: bool = os.getenv("ENABLE_DEBUG", "false").lower() == "true"
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        if self.max_iterations <= 0:
            raise ValueError("MAX_ITERATIONS must be positive")
        
        if self.timeout_seconds <= 0:
            raise ValueError("TIMEOUT_SECONDS must be positive")
        
        if self.tool_timeout <= 0:
            raise ValueError("TOOL_TIMEOUT must be positive")
