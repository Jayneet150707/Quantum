"""
Comprehensive Testing Framework for Quantum Financial Platform
Python 3.13 compatible testing utilities and fixtures
"""

import asyncio
import pytest
import pytest_asyncio
from typing import Dict, Any, List, Optional, AsyncGenerator
from unittest.mock import AsyncMock, MagicMock
import httpx
from fastapi.testclient import TestClient
import redis.asyncio as redis
import asyncpg
from datetime import datetime
import uuid
import json

from agent_fabric.core.base_agent import BaseAgent, AgentState
from agent_fabric.core.config import AgentConfig
from agent_fabric.core.metrics import AgentMetrics
from data_intelligence.embeddings.embedding_service import EmbeddingService
from data_intelligence.vector_store.pgvector_client import PgVectorClient
from data_intelligence.pii.tokenization_service import TokenizationService


class TestConfig:
    """Test configuration"""
    
    # Database URLs for testing
    TEST_POSTGRES_URL = "postgresql://test_user:test_pass@localhost:5433/test_db"
    TEST_REDIS_URL = "redis://localhost:6380"
    
    # Service URLs for testing
    TEST_JAVA_SERVICES_URL = "http://localhost:8081"
    TEST_AGENT_FABRIC_URL = "http://localhost:8001"
    
    # Test data paths
    TEST_DATA_DIR = "testing/data"
    FIXTURES_DIR = "testing/fixtures"


@pytest.fixture(scope="session")
def event_loop():
    """Create an instance of the default event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
async def test_db_pool() -> AsyncGenerator[asyncpg.Pool, None]:
    """Create test database connection pool"""
    pool = await asyncpg.create_pool(
        TestConfig.TEST_POSTGRES_URL,
        min_size=1,
        max_size=5
    )
    
    # Setup test schema
    async with pool.acquire() as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await conn.execute("CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"")
    
    yield pool
    
    # Cleanup
    await pool.close()


@pytest.fixture
async def test_redis() -> AsyncGenerator[redis.Redis, None]:
    """Create test Redis connection"""
    redis_client = redis.from_url(TestConfig.TEST_REDIS_URL)
    
    # Clear test data
    await redis_client.flushdb()
    
    yield redis_client
    
    # Cleanup
    await redis_client.flushdb()
    await redis_client.close()


@pytest.fixture
def test_agent_config() -> AgentConfig:
    """Create test agent configuration"""
    config = AgentConfig()
    config.postgres_url = TestConfig.TEST_POSTGRES_URL
    config.redis_url = TestConfig.TEST_REDIS_URL
    config.java_services_base_url = TestConfig.TEST_JAVA_SERVICES_URL
    config.enable_auth = False
    config.log_level = "DEBUG"
    return config


@pytest.fixture
def test_metrics() -> AgentMetrics:
    """Create test metrics instance"""
    return AgentMetrics()


@pytest.fixture
async def mock_java_service():
    """Mock Java service responses"""
    mock = AsyncMock()
    
    # Mock KYC service responses
    mock.kyc_service.initiate_kyc.return_value = {
        "kycId": str(uuid.uuid4()),
        "status": "INITIATED",
        "customerId": "test-customer-123"
    }
    
    mock.kyc_service.get_status.return_value = {
        "kycId": str(uuid.uuid4()),
        "status": "COMPLETED",
        "verificationResult": "APPROVED"
    }
    
    # Mock Credit service responses
    mock.credit_service.calculate_score.return_value = {
        "customerId": "test-customer-123",
        "creditScore": 750,
        "riskCategory": "LOW",
        "factors": ["good_payment_history", "stable_income"]
    }
    
    # Mock Fraud service responses
    mock.fraud_service.check_fraud.return_value = {
        "transactionId": str(uuid.uuid4()),
        "fraudScore": 0.15,
        "riskLevel": "LOW",
        "flags": []
    }
    
    return mock


@pytest.fixture
async def test_embedding_service(test_db_pool) -> EmbeddingService:
    """Create test embedding service"""
    from data_intelligence.embeddings.config import EmbeddingConfig
    
    config = EmbeddingConfig()
    config.db_host = "localhost"
    config.db_port = 5433
    config.db_name = "test_db"
    config.db_user = "test_user"
    config.db_password = "test_pass"
    
    service = EmbeddingService(config)
    service.db_pool = test_db_pool
    
    # Mock Vertex AI client
    service.vertex_client = AsyncMock()
    service.vertex_client.predict.return_value.predictions = [
        {"embeddings": {"values": [0.1] * 768}}
    ]
    
    return service


@pytest.fixture
async def test_vector_client(test_db_pool) -> PgVectorClient:
    """Create test vector store client"""
    from data_intelligence.vector_store.config import VectorStoreConfig
    
    config = VectorStoreConfig()
    config.db_host = "localhost"
    config.db_port = 5433
    config.db_name = "test_db"
    config.db_user = "test_user"
    config.db_password = "test_pass"
    
    client = PgVectorClient(config)
    client.pool = test_db_pool
    
    await client._setup_database()
    
    return client


@pytest.fixture
async def test_tokenization_service(test_db_pool) -> TokenizationService:
    """Create test tokenization service"""
    from data_intelligence.pii.config import TokenizationConfig
    
    config = TokenizationConfig()
    config.db_host = "localhost"
    config.db_port = 5433
    config.db_name = "test_db"
    config.db_user = "test_user"
    config.db_password = "test_pass"
    
    service = TokenizationService(config)
    service.db_pool = test_db_pool
    
    # Mock KMS client
    service.kms_client = MagicMock()
    service.encryption_key = b"test-encryption-key-32-bytes-long"
    
    return service


class MockAgent(BaseAgent):
    """Mock agent for testing"""
    
    def _initialize_tools(self):
        return []
    
    def _build_state_graph(self):
        from langgraph.graph import StateGraph, END
        
        graph = StateGraph(dict)
        graph.add_node("start", lambda x: x)
        graph.add_edge("start", END)
        graph.set_entry_point("start")
        return graph
    
    async def process_message(self, message: str, state: AgentState) -> AgentState:
        from langchain.schema import HumanMessage, AIMessage
        
        state.messages.append(HumanMessage(content=message))
        state.messages.append(AIMessage(content=f"Mock response to: {message}"))
        return state


@pytest.fixture
def test_agent(test_agent_config, test_metrics) -> MockAgent:
    """Create test agent"""
    return MockAgent(test_agent_config, test_metrics)


class TestDataFactory:
    """Factory for creating test data"""
    
    @staticmethod
    def create_kyc_request() -> Dict[str, Any]:
        """Create test KYC request"""
        return {
            "customerId": f"test-customer-{uuid.uuid4()}",
            "documentType": "AADHAAR",
            "documentNumber": "1234-5678-9012",
            "personalInfo": {
                "firstName": "John",
                "lastName": "Doe",
                "dateOfBirth": "1990-01-01",
                "address": {
                    "street": "123 Test Street",
                    "city": "Test City",
                    "state": "Test State",
                    "zipCode": "12345",
                    "country": "India"
                }
            }
        }
    
    @staticmethod
    def create_credit_request() -> Dict[str, Any]:
        """Create test credit request"""
        return {
            "customerId": f"test-customer-{uuid.uuid4()}",
            "loanAmount": 100000,
            "loanPurpose": "HOME_LOAN",
            "income": {
                "monthly": 50000,
                "source": "SALARY",
                "verified": True
            },
            "employment": {
                "type": "FULL_TIME",
                "company": "Test Company",
                "experience": 5
            }
        }
    
    @staticmethod
    def create_fraud_check_request() -> Dict[str, Any]:
        """Create test fraud check request"""
        return {
            "transactionId": str(uuid.uuid4()),
            "customerId": f"test-customer-{uuid.uuid4()}",
            "amount": 10000,
            "transactionType": "TRANSFER",
            "deviceInfo": {
                "deviceId": "test-device-123",
                "ipAddress": "192.168.1.1",
                "userAgent": "Test Browser"
            },
            "timestamp": datetime.utcnow().isoformat()
        }
    
    @staticmethod
    def create_document_text() -> str:
        """Create test document text"""
        return """
        This is a test financial document containing information about
        loan policies and procedures. It includes details about credit
        assessment, risk evaluation, and compliance requirements.
        The document serves as a reference for financial institutions
        processing loan applications and managing customer relationships.
        """


class AsyncTestClient:
    """Async HTTP test client"""
    
    def __init__(self, base_url: str):
        self.base_url = base_url
        self.client = httpx.AsyncClient(base_url=base_url)
    
    async def post(self, url: str, json: Dict[str, Any] = None, **kwargs):
        """Async POST request"""
        return await self.client.post(url, json=json, **kwargs)
    
    async def get(self, url: str, **kwargs):
        """Async GET request"""
        return await self.client.get(url, **kwargs)
    
    async def put(self, url: str, json: Dict[str, Any] = None, **kwargs):
        """Async PUT request"""
        return await self.client.put(url, json=json, **kwargs)
    
    async def delete(self, url: str, **kwargs):
        """Async DELETE request"""
        return await self.client.delete(url, **kwargs)
    
    async def close(self):
        """Close the client"""
        await self.client.aclose()


@pytest.fixture
async def async_test_client() -> AsyncGenerator[AsyncTestClient, None]:
    """Create async test client"""
    client = AsyncTestClient(TestConfig.TEST_AGENT_FABRIC_URL)
    yield client
    await client.close()


class DatabaseTestHelper:
    """Helper for database testing"""
    
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool
    
    async def cleanup_tables(self, tables: List[str]):
        """Clean up test tables"""
        async with self.pool.acquire() as conn:
            for table in tables:
                await conn.execute(f"TRUNCATE TABLE {table} CASCADE")
    
    async def insert_test_data(self, table: str, data: Dict[str, Any]):
        """Insert test data"""
        async with self.pool.acquire() as conn:
            columns = list(data.keys())
            values = list(data.values())
            placeholders = [f"${i+1}" for i in range(len(values))]
            
            query = f"""
                INSERT INTO {table} ({', '.join(columns)})
                VALUES ({', '.join(placeholders)})
            """
            
            await conn.execute(query, *values)
    
    async def count_records(self, table: str, where_clause: str = None) -> int:
        """Count records in table"""
        async with self.pool.acquire() as conn:
            query = f"SELECT COUNT(*) FROM {table}"
            if where_clause:
                query += f" WHERE {where_clause}"
            
            result = await conn.fetchval(query)
            return result


@pytest.fixture
def db_helper(test_db_pool) -> DatabaseTestHelper:
    """Create database test helper"""
    return DatabaseTestHelper(test_db_pool)


# Test utilities
def assert_response_success(response, expected_status: int = 200):
    """Assert HTTP response is successful"""
    assert response.status_code == expected_status
    assert response.headers.get("content-type", "").startswith("application/json")


def assert_agent_response_valid(response: Dict[str, Any]):
    """Assert agent response is valid"""
    assert "session_id" in response
    assert "status" in response
    assert "messages" in response
    assert isinstance(response["messages"], list)


def assert_kyc_response_valid(response: Dict[str, Any]):
    """Assert KYC response is valid"""
    assert "kycId" in response
    assert "status" in response
    assert "customerId" in response


def assert_credit_response_valid(response: Dict[str, Any]):
    """Assert credit response is valid"""
    assert "customerId" in response
    assert "creditScore" in response
    assert "riskCategory" in response


def assert_fraud_response_valid(response: Dict[str, Any]):
    """Assert fraud response is valid"""
    assert "transactionId" in response
    assert "fraudScore" in response
    assert "riskLevel" in response


# Performance testing utilities
class PerformanceTimer:
    """Timer for performance testing"""
    
    def __init__(self):
        self.start_time = None
        self.end_time = None
    
    def start(self):
        """Start timer"""
        self.start_time = datetime.utcnow()
    
    def stop(self):
        """Stop timer"""
        self.end_time = datetime.utcnow()
    
    @property
    def duration(self) -> float:
        """Get duration in seconds"""
        if self.start_time and self.end_time:
            return (self.end_time - self.start_time).total_seconds()
        return 0.0


@pytest.fixture
def performance_timer() -> PerformanceTimer:
    """Create performance timer"""
    return PerformanceTimer()


# Example test cases
@pytest.mark.asyncio
async def test_agent_execution(test_agent):
    """Test agent execution"""
    result = await test_agent.execute({
        "message": "Test message",
        "type": "general"
    })
    
    assert_agent_response_valid(result)
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_embedding_service(test_embedding_service):
    """Test embedding service"""
    doc_text = TestDataFactory.create_document_text()
    
    results = await test_embedding_service.process_document(
        doc_id="test-doc-001",
        text=doc_text,
        metadata={"type": "test"}
    )
    
    assert len(results) > 0
    assert all(len(result.embedding) == 768 for result in results)


@pytest.mark.asyncio
async def test_tokenization_service(test_tokenization_service):
    """Test PII tokenization"""
    text = "Customer SSN is 123-45-6789 and credit card is 4532-1234-5678-9012"
    
    result = await test_tokenization_service.tokenize_text(text)
    
    assert "tokenized_text" in result
    assert len(result["tokens"]) > 0
    assert "SSN_" in result["tokenized_text"]
    assert "CC_" in result["tokenized_text"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
