# Quantum Financial Services Platform

A comprehensive financial services platform built with LangGraph Agent Fabric and Google ADK integration.

## Architecture Overview

### 🏗️ Foundation Layer
- **API Gateway**: Kong with JWT + mTLS security
- **Observability**: OpenTelemetry tracing across all services
- **Security**: Google Secret Manager, KMS for PII tokenization
- **Infrastructure**: Google Cloud Platform (GCP)

### 🧠 Data & Intelligence Layer (Google ADK)
- **Vector Store**: AlloyDB with pgvector for embeddings
- **Document Storage**: Google Cloud Storage (GCS)
- **ML Platform**: Vertex AI for model training/hosting
- **Feature Store**: BigQuery for analytics and feature engineering

### 🤖 Agent Fabric (LangGraph - Python 3.13)
- **Orchestration**: LangGraph for multi-agent workflows
- **Agents**: KYC, OCR, Credit, Fraud, Collections
- **RAG**: Document retrieval with policy guardrails
- **HiTL**: Human-in-the-loop for high-risk decisions

### ⚙️ Domain Services (Java 21 + Spring Boot)
- **Business Logic**: Microservices for core financial operations
- **Communication**: REST/gRPC APIs with event-driven patterns
- **Data**: Transactional consistency with audit trails

## Branch Structure

- `foundation-infrastructure` - Core infrastructure and security
- `google-adk-integration` - Data & Intelligence layer
- `langgraph-agent-fabric` - Agent orchestration system
- `financial-domain-agents` - Specialized financial agents
- `rag-guardrails-system` - RAG and policy enforcement
- `java-domain-services-core` - Core Java microservices
- `java-domain-services-extended` - Additional Java services
- `integration-communication` - Inter-service communication
- `testing-framework` - Comprehensive test suites
- `devops-deployment` - CI/CD and deployment

## Technology Stack

### Python Services (3.13)
- **Framework**: FastAPI + LangGraph
- **AI/ML**: LangChain, Google Vertex AI SDK
- **Database**: asyncpg for PostgreSQL/AlloyDB
- **Messaging**: Google Pub/Sub, Kafka
- **Testing**: pytest, pytest-asyncio

### Java Services (21)
- **Framework**: Spring Boot 3.2+
- **Database**: Spring Data JPA, R2DBC
- **Messaging**: Spring Kafka, Spring Cloud Stream
- **Security**: Spring Security, OAuth2
- **Testing**: JUnit 5, TestContainers, WireMock

### Infrastructure
- **Container**: Docker + Kubernetes
- **API Gateway**: Kong
- **Observability**: OpenTelemetry, Prometheus, Grafana
- **Security**: Google Secret Manager, KMS
- **CI/CD**: GitHub Actions

## Getting Started

### Prerequisites
- Java 21
- Python 3.13
- Docker & Docker Compose
- Google Cloud SDK
- kubectl

### Quick Start
```bash
# Clone and setup
git clone <repository-url>
cd quantum-financial-platform

# Setup infrastructure
docker-compose -f infrastructure/docker-compose.yml up -d

# Start agent fabric
cd agent-fabric && python -m uvicorn api.main:app --reload

# Start Java services
cd domain-services && ./gradlew bootRun
```

## Development Workflow

1. **Feature Development**: Create feature branch from appropriate service branch
2. **Testing**: Run comprehensive test suites before PR
3. **Integration**: Test cross-service communication
4. **Deployment**: Automated CI/CD pipeline deployment

## Security & Compliance

- **PII Protection**: Tokenization with Google KMS
- **API Security**: JWT + mTLS authentication
- **Audit Trail**: Complete transaction logging
- **Compliance**: Regulatory reporting capabilities

## Monitoring & Observability

- **Distributed Tracing**: End-to-end journey tracking
- **Metrics**: Business and technical KPIs
- **Logging**: Structured logging across all services
- **Alerting**: Proactive issue detection

## Contributing

Please read our [Contributing Guidelines](CONTRIBUTING.md) and follow the established patterns for each service type.

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
