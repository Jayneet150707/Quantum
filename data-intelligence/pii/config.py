"""
Configuration for PII Tokenization Service
"""

import os
from dataclasses import dataclass


@dataclass
class TokenizationConfig:
    """Configuration for PII tokenization service"""
    
    # Google Cloud Configuration
    project_id: str = os.getenv("GOOGLE_CLOUD_PROJECT", "quantum-financial-platform")
    location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    
    # KMS Configuration
    key_ring_name: str = os.getenv("KMS_KEY_RING", "quantum-platform-keyring")
    crypto_key_name: str = os.getenv("KMS_CRYPTO_KEY", "quantum-pii-tokenization-key")
    
    # Database Configuration
    db_host: str = os.getenv("PII_DB_HOST", "localhost")
    db_port: int = int(os.getenv("PII_DB_PORT", "5432"))
    db_name: str = os.getenv("PII_DB_NAME", "quantum_platform")
    db_user: str = os.getenv("PII_DB_USER", "quantum_admin")
    db_password: str = os.getenv("PII_DB_PASSWORD", "quantum_password")
    
    # PII Detection Configuration
    min_confidence_threshold: float = float(os.getenv("MIN_CONFIDENCE_THRESHOLD", "0.8"))
    enable_auto_detection: bool = os.getenv("ENABLE_AUTO_DETECTION", "true").lower() == "true"
    
    # Token Configuration
    token_length: int = int(os.getenv("TOKEN_LENGTH", "16"))
    token_expiry_days: int = int(os.getenv("TOKEN_EXPIRY_DAYS", "365"))
    
    # Security Configuration
    encryption_algorithm: str = os.getenv("ENCRYPTION_ALGORITHM", "AES-256-GCM")
    key_rotation_days: int = int(os.getenv("KEY_ROTATION_DAYS", "90"))
    
    # Audit Configuration
    enable_audit_logging: bool = os.getenv("ENABLE_AUDIT_LOGGING", "true").lower() == "true"
    audit_retention_days: int = int(os.getenv("AUDIT_RETENTION_DAYS", "2555"))  # 7 years
    
    def __post_init__(self):
        """Validate configuration after initialization"""
        if not self.project_id:
            raise ValueError("GOOGLE_CLOUD_PROJECT environment variable is required")
        
        if not (0.0 <= self.min_confidence_threshold <= 1.0):
            raise ValueError("MIN_CONFIDENCE_THRESHOLD must be between 0.0 and 1.0")
        
        if self.token_length < 8:
            raise ValueError("TOKEN_LENGTH must be at least 8 characters")
        
        if self.token_expiry_days <= 0:
            raise ValueError("TOKEN_EXPIRY_DAYS must be positive")
        
        if self.key_rotation_days <= 0:
            raise ValueError("KEY_ROTATION_DAYS must be positive")
