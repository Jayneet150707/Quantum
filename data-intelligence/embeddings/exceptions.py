"""
Custom exceptions for the Embedding Service
"""


class EmbeddingServiceError(Exception):
    """Base exception for embedding service errors"""
    pass


class DocumentProcessingError(EmbeddingServiceError):
    """Exception raised when document processing fails"""
    pass


class VectorSearchError(EmbeddingServiceError):
    """Exception raised when vector search fails"""
    pass


class DatabaseConnectionError(EmbeddingServiceError):
    """Exception raised when database connection fails"""
    pass


class VertexAIError(EmbeddingServiceError):
    """Exception raised when Vertex AI API calls fail"""
    pass


class ConfigurationError(EmbeddingServiceError):
    """Exception raised when configuration is invalid"""
    pass
