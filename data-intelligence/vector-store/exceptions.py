"""
Custom exceptions for the Vector Store
"""


class VectorStoreError(Exception):
    """Base exception for vector store errors"""
    pass


class DatabaseConnectionError(VectorStoreError):
    """Exception raised when database connection fails"""
    pass


class VectorSearchError(VectorStoreError):
    """Exception raised when vector search fails"""
    pass


class DocumentNotFoundError(VectorStoreError):
    """Exception raised when document is not found"""
    pass


class CollectionNotFoundError(VectorStoreError):
    """Exception raised when collection is not found"""
    pass


class InvalidEmbeddingError(VectorStoreError):
    """Exception raised when embedding is invalid"""
    pass


class ConfigurationError(VectorStoreError):
    """Exception raised when configuration is invalid"""
    pass
