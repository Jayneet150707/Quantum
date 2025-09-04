"""
Custom exceptions for Vertex AI operations
"""


class VertexAIError(Exception):
    """Base exception for Vertex AI errors"""
    pass


class ModelTrainingError(VertexAIError):
    """Exception raised when model training fails"""
    pass


class ModelDeploymentError(VertexAIError):
    """Exception raised when model deployment fails"""
    pass


class PredictionError(VertexAIError):
    """Exception raised when prediction fails"""
    pass


class ModelNotFoundError(VertexAIError):
    """Exception raised when model is not found"""
    pass


class EndpointNotFoundError(VertexAIError):
    """Exception raised when endpoint is not found"""
    pass


class TrainingJobError(VertexAIError):
    """Exception raised when training job fails"""
    pass


class BatchPredictionError(VertexAIError):
    """Exception raised when batch prediction fails"""
    pass
