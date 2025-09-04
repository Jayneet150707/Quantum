"""
Configuration for Vertex AI Client
"""

import os
from dataclasses import dataclass


@dataclass
class VertexAIConfig:
    """Configuration for Vertex AI operations"""
    
    # Google Cloud Configuration
    project_id: str = os.getenv("GOOGLE_CLOUD_PROJECT", "quantum-financial-platform")
    location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    
    # Model Storage
    model_bucket: str = os.getenv("MODEL_BUCKET", "quantum-models")
    data_bucket: str = os.getenv("DATA_BUCKET", "quantum-data")
    
    # Training Configuration
    training_machine_type: str = os.getenv("TRAINING_MACHINE_TYPE", "n1-standard-4")
    accelerator_type: str = os.getenv("ACCELERATOR_TYPE", "NVIDIA_TESLA_T4")
    accelerator_count: int = int(os.getenv("ACCELERATOR_COUNT", "1"))
    
    # Prediction Configuration
    prediction_machine_type: str = os.getenv("PREDICTION_MACHINE_TYPE", "n1-standard-2")
    min_replica_count: int = int(os.getenv("MIN_REPLICA_COUNT", "1"))
    max_replica_count: int = int(os.getenv("MAX_REPLICA_COUNT", "3"))
    
    # Model Registry Configuration
    model_registry_location: str = os.getenv("MODEL_REGISTRY_LOCATION", "us-central1")
    
    # Timeout Configuration
    training_timeout: int = int(os.getenv("TRAINING_TIMEOUT", "3600"))  # 1 hour
    prediction_timeout: int = int(os.getenv("PREDICTION_TIMEOUT", "30"))  # 30 seconds
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        if not self.project_id:
            raise ValueError("GOOGLE_CLOUD_PROJECT environment variable is required")
        
        if self.accelerator_count < 0:
            raise ValueError("ACCELERATOR_COUNT must be non-negative")
        
        if self.min_replica_count <= 0:
            raise ValueError("MIN_REPLICA_COUNT must be positive")
        
        if self.max_replica_count < self.min_replica_count:
            raise ValueError("MAX_REPLICA_COUNT must be >= MIN_REPLICA_COUNT")
