"""
Configuration for Embedding Service
"""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class EmbeddingConfig:
    """Configuration for the embedding service"""
    
    # Google Cloud Configuration
    project_id: str = os.getenv("GOOGLE_CLOUD_PROJECT", "quantum-financial-platform")
    location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    
    # Vertex AI Configuration
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "textembedding-gecko@003")
    embedding_dimension: int = int(os.getenv("EMBEDDING_DIMENSION", "768"))
    
    # Database Configuration
    db_host: str = os.getenv("DB_HOST", "localhost")
    db_port: int = int(os.getenv("DB_PORT", "5432"))
    db_name: str = os.getenv("DB_NAME", "quantum_platform")
    db_user: str = os.getenv("DB_USER", "quantum_admin")
    db_password: str = os.getenv("DB_PASSWORD", "quantum_password")
    
    # Document Processing Configuration
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "1000"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "200"))
    
    # GCS Configuration
    gcs_bucket_documents: str = os.getenv("GCS_BUCKET_DOCUMENTS", "quantum-documents")
    gcs_bucket_models: str = os.getenv("GCS_BUCKET_MODELS", "quantum-models")
    
    # Service Configuration
    max_batch_size: int = int(os.getenv("MAX_BATCH_SIZE", "100"))
    request_timeout: int = int(os.getenv("REQUEST_TIMEOUT", "30"))
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        if not self.project_id:
            raise ValueError("GOOGLE_CLOUD_PROJECT environment variable is required")
        
        if self.embedding_dimension <= 0:
            raise ValueError("EMBEDDING_DIMENSION must be positive")
        
        if self.chunk_size <= 0:
            raise ValueError("CHUNK_SIZE must be positive")
        
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be less than CHUNK_SIZE")
