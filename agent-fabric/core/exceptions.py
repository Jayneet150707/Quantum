"""
Custom exceptions for Agent Fabric
"""


class AgentError(Exception):
    """Base exception for agent errors"""
    pass


class WorkflowError(AgentError):
    """Exception raised when workflow execution fails"""
    pass


class ToolExecutionError(AgentError):
    """Exception raised when tool execution fails"""
    pass


class StateError(AgentError):
    """Exception raised when state management fails"""
    pass


class ConfigurationError(AgentError):
    """Exception raised when configuration is invalid"""
    pass


class AuthenticationError(AgentError):
    """Exception raised when authentication fails"""
    pass


class TimeoutError(AgentError):
    """Exception raised when operations timeout"""
    pass


class ValidationError(AgentError):
    """Exception raised when input validation fails"""
    pass
