"""
Configuration for Vector Store
"""

import os
from dataclasses import dataclass


@dataclass
class VectorStoreConfig:
    """Configuration for the vector store"""
    
    # Database Configuration
    db_host: str = os.getenv("VECTOR_DB_HOST", "localhost")
    db_port: int = int(os.getenv("VECTOR_DB_PORT", "5432"))
    db_name: str = os.getenv("VECTOR_DB_NAME", "quantum_platform")
    db_user: str = os.getenv("VECTOR_DB_USER", "quantum_admin")
    db_password: str = os.getenv("VECTOR_DB_PASSWORD", "quantum_password")
    
    # Vector Configuration
    vector_dimension: int = int(os.getenv("VECTOR_DIMENSION", "768"))
    
    # Connection Pool Configuration
    min_connections: int = int(os.getenv("MIN_CONNECTIONS", "5"))
    max_connections: int = int(os.getenv("MAX_CONNECTIONS", "20"))
    command_timeout: int = int(os.getenv("COMMAND_TIMEOUT", "60"))
    
    # Search Configuration
    default_similarity_threshold: float = float(os.getenv("DEFAULT_SIMILARITY_THRESHOLD", "0.7"))
    max_search_results: int = int(os.getenv("MAX_SEARCH_RESULTS", "100"))
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        if self.vector_dimension <= 0:
            raise ValueError("VECTOR_DIMENSION must be positive")
        
        if self.min_connections <= 0:
            raise ValueError("MIN_CONNECTIONS must be positive")
        
        if self.max_connections < self.min_connections:
            raise ValueError("MAX_CONNECTIONS must be >= MIN_CONNECTIONS")
        
        if not (0.0 <= self.default_similarity_threshold <= 1.0):
            raise ValueError("DEFAULT_SIMILARITY_THRESHOLD must be between 0.0 and 1.0")
