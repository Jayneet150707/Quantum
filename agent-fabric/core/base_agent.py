"""
Base Agent Framework for Quantum Financial Platform
Provides core agent functionality and orchestration capabilities
"""

import asyncio
import logging
from typing import Dict, Any, List, Optional, Union, Callable, Type
from dataclasses import dataclass, field
from datetime import datetime
from abc import ABC, abstractmethod
from enum import Enum
import json
import uuid

from langchain.schema import BaseMessage, HumanMessage, AIMessage, SystemMessage
from langchain.callbacks.base import BaseCallbackHandler
from langchain.tools import BaseTool
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel, Field

from .exceptions import AgentError, WorkflowError, ToolExecutionError
from .config import AgentConfig
from .metrics import AgentMetrics

logger = logging.getLogger(__name__)


class AgentStatus(Enum):
    """Agent execution status"""
    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"


class ToolResult(BaseModel):
    """Result from tool execution"""
    tool_name: str
    success: bool
    result: Any = None
    error: Optional[str] = None
    execution_time: float = 0.0
    metadata: Dict[str, Any] = Field(default_factory=dict)


@dataclass
class AgentState:
    """State container for agent execution"""
    session_id: str
    user_id: Optional[str] = None
    messages: List[BaseMessage] = field(default_factory=list)
    context: Dict[str, Any] = field(default_factory=dict)
    tool_results: List[ToolResult] = field(default_factory=list)
    status: AgentStatus = AgentStatus.IDLE
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = field(default_factory=dict)


class AgentCallbackHandler(BaseCallbackHandler):
    """Callback handler for agent execution monitoring"""
    
    def __init__(self, agent_name: str, metrics: AgentMetrics):
        self.agent_name = agent_name
        self.metrics = metrics
        self.start_time = None
    
    def on_chain_start(self, serialized: Dict[str, Any], inputs: Dict[str, Any], **kwargs):
        """Called when agent chain starts"""
        self.start_time = datetime.utcnow()
        self.metrics.increment_counter(f"{self.agent_name}.executions.started")
        logger.info(f"Agent {self.agent_name} started execution")
    
    def on_chain_end(self, outputs: Dict[str, Any], **kwargs):
        """Called when agent chain ends successfully"""
        if self.start_time:
            duration = (datetime.utcnow() - self.start_time).total_seconds()
            self.metrics.record_histogram(f"{self.agent_name}.execution.duration", duration)
        
        self.metrics.increment_counter(f"{self.agent_name}.executions.completed")
        logger.info(f"Agent {self.agent_name} completed execution")
    
    def on_chain_error(self, error: Exception, **kwargs):
        """Called when agent chain encounters an error"""
        self.metrics.increment_counter(f"{self.agent_name}.executions.failed")
        logger.error(f"Agent {self.agent_name} failed: {error}")
    
    def on_tool_start(self, serialized: Dict[str, Any], input_str: str, **kwargs):
        """Called when tool execution starts"""
        tool_name = serialized.get("name", "unknown")
        self.metrics.increment_counter(f"{self.agent_name}.tools.{tool_name}.started")
    
    def on_tool_end(self, output: str, **kwargs):
        """Called when tool execution ends"""
        pass
    
    def on_tool_error(self, error: Exception, **kwargs):
        """Called when tool execution fails"""
        self.metrics.increment_counter(f"{self.agent_name}.tools.errors")


class BaseAgent(ABC):
    """Base class for all agents in the Quantum platform"""
    
    def __init__(self, config: AgentConfig, metrics: AgentMetrics):
        self.config = config
        self.metrics = metrics
        self.name = self.__class__.__name__
        self.tools: List[BaseTool] = []
        self.callback_handler = AgentCallbackHandler(self.name, metrics)
        self.state_graph: Optional[StateGraph] = None
        self._setup_agent()
    
    def _setup_agent(self):
        """Setup agent with tools and configuration"""
        try:
            # Initialize tools
            self.tools = self._initialize_tools()
            
            # Setup state graph
            self.state_graph = self._build_state_graph()
            
            logger.info(f"Agent {self.name} initialized with {len(self.tools)} tools")
            
        except Exception as e:
            logger.error(f"Failed to setup agent {self.name}: {e}")
            raise AgentError(f"Agent setup failed: {e}")
    
    @abstractmethod
    def _initialize_tools(self) -> List[BaseTool]:
        """Initialize tools specific to this agent"""
        pass
    
    @abstractmethod
    def _build_state_graph(self) -> StateGraph:
        """Build the state graph for this agent"""
        pass
    
    @abstractmethod
    async def process_message(self, message: str, state: AgentState) -> AgentState:
        """Process a message and update agent state"""
        pass
    
    async def execute(
        self, 
        input_data: Dict[str, Any], 
        session_id: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Execute the agent with given input"""
        try:
            # Create or update session
            if not session_id:
                session_id = str(uuid.uuid4())
            
            # Initialize state
            state = AgentState(
                session_id=session_id,
                user_id=user_id,
                context=input_data.copy(),
                status=AgentStatus.RUNNING
            )
            
            # Execute the agent workflow
            result = await self._execute_workflow(state)
            
            # Update final state
            result.status = AgentStatus.COMPLETED
            result.updated_at = datetime.utcnow()
            
            return self._format_response(result)
            
        except Exception as e:
            logger.error(f"Agent {self.name} execution failed: {e}")
            self.metrics.increment_counter(f"{self.name}.executions.failed")
            raise AgentError(f"Agent execution failed: {e}")
    
    async def _execute_workflow(self, state: AgentState) -> AgentState:
        """Execute the agent workflow using LangGraph"""
        try:
            if not self.state_graph:
                raise WorkflowError("State graph not initialized")
            
            # Compile the graph with memory
            memory = MemorySaver()
            workflow = self.state_graph.compile(checkpointer=memory)
            
            # Execute the workflow
            config = {"configurable": {"thread_id": state.session_id}}
            
            # Convert state to graph input format
            graph_input = self._state_to_graph_input(state)
            
            # Run the workflow
            result = await workflow.ainvoke(graph_input, config=config)
            
            # Convert result back to agent state
            updated_state = self._graph_output_to_state(result, state)
            
            return updated_state
            
        except Exception as e:
            logger.error(f"Workflow execution failed: {e}")
            raise WorkflowError(f"Workflow execution failed: {e}")
    
    def _state_to_graph_input(self, state: AgentState) -> Dict[str, Any]:
        """Convert agent state to graph input format"""
        return {
            "messages": [msg.content if hasattr(msg, 'content') else str(msg) for msg in state.messages],
            "context": state.context,
            "session_id": state.session_id,
            "user_id": state.user_id
        }
    
    def _graph_output_to_state(self, output: Dict[str, Any], original_state: AgentState) -> AgentState:
        """Convert graph output back to agent state"""
        # Update the original state with results
        original_state.context.update(output.get("context", {}))
        
        # Add any new messages
        if "messages" in output:
            for msg in output["messages"]:
                if isinstance(msg, str):
                    original_state.messages.append(AIMessage(content=msg))
                else:
                    original_state.messages.append(msg)
        
        # Update metadata
        original_state.metadata.update(output.get("metadata", {}))
        original_state.updated_at = datetime.utcnow()
        
        return original_state
    
    def _format_response(self, state: AgentState) -> Dict[str, Any]:
        """Format the final response"""
        return {
            "session_id": state.session_id,
            "status": state.status.value,
            "messages": [
                {
                    "type": msg.__class__.__name__,
                    "content": msg.content if hasattr(msg, 'content') else str(msg),
                    "timestamp": datetime.utcnow().isoformat()
                }
                for msg in state.messages
            ],
            "context": state.context,
            "tool_results": [
                {
                    "tool_name": tr.tool_name,
                    "success": tr.success,
                    "result": tr.result,
                    "error": tr.error,
                    "execution_time": tr.execution_time,
                    "metadata": tr.metadata
                }
                for tr in state.tool_results
            ],
            "metadata": state.metadata,
            "created_at": state.created_at.isoformat(),
            "updated_at": state.updated_at.isoformat()
        }
    
    async def execute_tool(
        self, 
        tool_name: str, 
        tool_input: Dict[str, Any],
        state: AgentState
    ) -> ToolResult:
        """Execute a specific tool"""
        try:
            # Find the tool
            tool = next((t for t in self.tools if t.name == tool_name), None)
            if not tool:
                raise ToolExecutionError(f"Tool {tool_name} not found")
            
            start_time = datetime.utcnow()
            
            # Execute the tool
            try:
                if hasattr(tool, 'arun'):
                    result = await tool.arun(tool_input)
                else:
                    result = tool.run(tool_input)
                
                execution_time = (datetime.utcnow() - start_time).total_seconds()
                
                tool_result = ToolResult(
                    tool_name=tool_name,
                    success=True,
                    result=result,
                    execution_time=execution_time,
                    metadata={"input": tool_input}
                )
                
                # Record metrics
                self.metrics.record_histogram(f"{self.name}.tools.{tool_name}.duration", execution_time)
                self.metrics.increment_counter(f"{self.name}.tools.{tool_name}.success")
                
                logger.debug(f"Tool {tool_name} executed successfully in {execution_time:.2f}s")
                
            except Exception as tool_error:
                execution_time = (datetime.utcnow() - start_time).total_seconds()
                
                tool_result = ToolResult(
                    tool_name=tool_name,
                    success=False,
                    error=str(tool_error),
                    execution_time=execution_time,
                    metadata={"input": tool_input}
                )
                
                # Record metrics
                self.metrics.increment_counter(f"{self.name}.tools.{tool_name}.error")
                
                logger.error(f"Tool {tool_name} failed: {tool_error}")
            
            # Add to state
            state.tool_results.append(tool_result)
            
            return tool_result
            
        except Exception as e:
            logger.error(f"Tool execution failed: {e}")
            raise ToolExecutionError(f"Tool execution failed: {e}")
    
    def get_available_tools(self) -> List[Dict[str, Any]]:
        """Get list of available tools"""
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "parameters": getattr(tool, 'args_schema', {})
            }
            for tool in self.tools
        ]
    
    async def get_state(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get current state for a session"""
        # This would typically retrieve from a state store
        # For now, return None as state is managed in memory
        return None
    
    async def reset_state(self, session_id: str) -> bool:
        """Reset state for a session"""
        try:
            # This would typically clear state from a state store
            logger.info(f"Reset state for session {session_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to reset state: {e}")
            return False
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get agent metrics"""
        return self.metrics.get_metrics(prefix=self.name)


class MultiAgentOrchestrator:
    """Orchestrator for managing multiple agents"""
    
    def __init__(self, config: AgentConfig, metrics: AgentMetrics):
        self.config = config
        self.metrics = metrics
        self.agents: Dict[str, BaseAgent] = {}
        self.routing_rules: Dict[str, Callable] = {}
    
    def register_agent(self, agent: BaseAgent):
        """Register an agent with the orchestrator"""
        self.agents[agent.name] = agent
        logger.info(f"Registered agent: {agent.name}")
    
    def register_routing_rule(self, pattern: str, handler: Callable):
        """Register a routing rule for agent selection"""
        self.routing_rules[pattern] = handler
        logger.info(f"Registered routing rule: {pattern}")
    
    async def route_request(
        self, 
        request: Dict[str, Any], 
        session_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Route request to appropriate agent"""
        try:
            # Determine which agent to use
            agent_name = await self._select_agent(request)
            
            if agent_name not in self.agents:
                raise AgentError(f"Agent {agent_name} not found")
            
            agent = self.agents[agent_name]
            
            # Execute the agent
            result = await agent.execute(
                request, 
                session_id=session_id,
                user_id=request.get("user_id")
            )
            
            # Add orchestration metadata
            result["orchestrator"] = {
                "selected_agent": agent_name,
                "routing_timestamp": datetime.utcnow().isoformat()
            }
            
            return result
            
        except Exception as e:
            logger.error(f"Request routing failed: {e}")
            raise AgentError(f"Request routing failed: {e}")
    
    async def _select_agent(self, request: Dict[str, Any]) -> str:
        """Select appropriate agent based on request"""
        # Simple rule-based routing
        request_type = request.get("type", "").lower()
        
        routing_map = {
            "kyc": "KYCAgent",
            "ocr": "OCRAgent", 
            "credit": "CreditAgent",
            "fraud": "FraudAgent",
            "collections": "CollectionsAgent",
            "general": "GeneralAgent"
        }
        
        return routing_map.get(request_type, "GeneralAgent")
    
    def get_agent_status(self) -> Dict[str, Any]:
        """Get status of all registered agents"""
        return {
            "agents": list(self.agents.keys()),
            "total_agents": len(self.agents),
            "routing_rules": len(self.routing_rules),
            "timestamp": datetime.utcnow().isoformat()
        }


# Example usage and testing
async def main():
    """Example usage of the base agent framework"""
    from .config import AgentConfig
    from .metrics import AgentMetrics
    
    # This would be implemented by specific agents
    class ExampleAgent(BaseAgent):
        def _initialize_tools(self) -> List[BaseTool]:
            return []  # Would return actual tools
        
        def _build_state_graph(self) -> StateGraph:
            # Simple example graph
            graph = StateGraph(dict)
            graph.add_node("start", lambda x: x)
            graph.add_edge("start", END)
            graph.set_entry_point("start")
            return graph
        
        async def process_message(self, message: str, state: AgentState) -> AgentState:
            state.messages.append(HumanMessage(content=message))
            state.messages.append(AIMessage(content=f"Processed: {message}"))
            return state
    
    config = AgentConfig()
    metrics = AgentMetrics()
    
    # Create and test agent
    agent = ExampleAgent(config, metrics)
    
    result = await agent.execute({
        "message": "Test message",
        "type": "general"
    })
    
    print(f"Agent execution result: {result}")


if __name__ == "__main__":
    asyncio.run(main())
