"""
Custom exceptions for PII Tokenization Service
"""


class TokenizationError(Exception):
    """Base exception for tokenization errors"""
    pass


class PIIDetectionError(TokenizationError):
    """Exception raised when PII detection fails"""
    pass


class EncryptionError(TokenizationError):
    """Exception raised when encryption fails"""
    pass


class DecryptionError(TokenizationError):
    """Exception raised when decryption fails"""
    pass


class TokenNotFoundError(TokenizationError):
    """Exception raised when token is not found"""
    pass


class InvalidTokenError(TokenizationError):
    """Exception raised when token format is invalid"""
    pass


class KMSError(TokenizationError):
    """Exception raised when KMS operations fail"""
    pass


class VaultError(TokenizationError):
    """Exception raised when token vault operations fail"""
    pass


class AuditError(TokenizationError):
    """Exception raised when audit logging fails"""
    pass
