"""
Embedding Service for Quantum Financial Platform
Handles document embeddings using Google Vertex AI
"""

import asyncio
import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json

import asyncpg
from google.cloud import aiplatform
from google.cloud import storage
from google.auth import default
import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

from .exceptions import EmbeddingServiceError, DocumentProcessingError
from .config import EmbeddingConfig

logger = logging.getLogger(__name__)


@dataclass
class DocumentChunk:
    """Represents a document chunk with metadata"""
    doc_id: str
    chunk_id: str
    chunk_text: str
    chunk_index: int
    metadata: Dict[str, Any]
    created_at: datetime


@dataclass
class EmbeddingResult:
    """Represents an embedding result"""
    chunk_id: str
    embedding: List[float]
    dimension: int
    model_name: str
    created_at: datetime


class EmbeddingService:
    """Service for generating and managing document embeddings"""
    
    def __init__(self, config: EmbeddingConfig):
        self.config = config
        self.db_pool: Optional[asyncpg.Pool] = None
        self.gcs_client: Optional[storage.Client] = None
        self.vertex_client: Optional[aiplatform.gapic.PredictionServiceClient] = None
        self._setup_clients()
    
    def _setup_clients(self):
        """Initialize Google Cloud clients"""
        try:
            credentials, project = default()
            
            # Initialize Vertex AI
            aiplatform.init(
                project=self.config.project_id,
                location=self.config.location,
                credentials=credentials
            )
            
            # Initialize GCS client
            self.gcs_client = storage.Client(
                project=self.config.project_id,
                credentials=credentials
            )
            
            # Initialize Vertex AI Prediction client
            self.vertex_client = aiplatform.gapic.PredictionServiceClient(
                credentials=credentials
            )
            
            logger.info("Google Cloud clients initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize Google Cloud clients: {e}")
            raise EmbeddingServiceError(f"Client initialization failed: {e}")
    
    async def initialize_db_pool(self):
        """Initialize database connection pool"""
        try:
            self.db_pool = await asyncpg.create_pool(
                host=self.config.db_host,
                port=self.config.db_port,
                database=self.config.db_name,
                user=self.config.db_user,
                password=self.config.db_password,
                min_size=5,
                max_size=20,
                command_timeout=60
            )
            
            # Ensure pgvector extension is enabled
            async with self.db_pool.acquire() as conn:
                await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                await self._create_tables(conn)
            
            logger.info("Database pool initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize database pool: {e}")
            raise EmbeddingServiceError(f"Database initialization failed: {e}")
    
    async def _create_tables(self, conn: asyncpg.Connection):
        """Create necessary database tables"""
        try:
            # Create documents table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id VARCHAR(255) PRIMARY KEY,
                    filename VARCHAR(500) NOT NULL,
                    content_type VARCHAR(100),
                    file_size BIGINT,
                    gcs_path VARCHAR(1000),
                    metadata JSONB,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                )
            """)
            
            # Create document chunks table with vector embeddings
            await conn.execute(f"""
                CREATE TABLE IF NOT EXISTS document_chunks (
                    chunk_id VARCHAR(255) PRIMARY KEY,
                    doc_id VARCHAR(255) REFERENCES documents(doc_id) ON DELETE CASCADE,
                    chunk_text TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    embedding vector({self.config.embedding_dimension}),
                    metadata JSONB,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    UNIQUE(doc_id, chunk_index)
                )
            """)
            
            # Create indexes for efficient vector search
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding 
                ON document_chunks USING ivfflat (embedding vector_cosine_ops)
                WITH (lists = 100)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_document_chunks_doc_id 
                ON document_chunks(doc_id)
            """)
            
            logger.info("Database tables created successfully")
            
        except Exception as e:
            logger.error(f"Failed to create database tables: {e}")
            raise EmbeddingServiceError(f"Table creation failed: {e}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10)
    )
    async def generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for a list of texts using Vertex AI"""
        try:
            if not texts:
                return []
            
            # Prepare the request for Vertex AI
            endpoint = f"projects/{self.config.project_id}/locations/{self.config.location}/publishers/google/models/{self.config.embedding_model}"
            
            instances = [{"content": text} for text in texts]
            
            # Make prediction request
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.vertex_client.predict(
                    endpoint=endpoint,
                    instances=instances
                )
            )
            
            # Extract embeddings from response
            embeddings = []
            for prediction in response.predictions:
                embedding = prediction.get("embeddings", {}).get("values", [])
                if not embedding:
                    raise EmbeddingServiceError("Empty embedding received from Vertex AI")
                embeddings.append(embedding)
            
            logger.info(f"Generated {len(embeddings)} embeddings successfully")
            return embeddings
            
        except Exception as e:
            logger.error(f"Failed to generate embeddings: {e}")
            raise EmbeddingServiceError(f"Embedding generation failed: {e}")
    
    async def chunk_document(self, text: str, doc_id: str, metadata: Dict[str, Any] = None) -> List[DocumentChunk]:
        """Split document into chunks for embedding"""
        try:
            if not text.strip():
                raise DocumentProcessingError("Empty document text")
            
            chunks = []
            chunk_size = self.config.chunk_size
            overlap = self.config.chunk_overlap
            
            # Simple text chunking with overlap
            start = 0
            chunk_index = 0
            
            while start < len(text):
                end = min(start + chunk_size, len(text))
                chunk_text = text[start:end].strip()
                
                if chunk_text:
                    chunk_id = self._generate_chunk_id(doc_id, chunk_index)
                    
                    chunk = DocumentChunk(
                        doc_id=doc_id,
                        chunk_id=chunk_id,
                        chunk_text=chunk_text,
                        chunk_index=chunk_index,
                        metadata=metadata or {},
                        created_at=datetime.utcnow()
                    )
                    chunks.append(chunk)
                    chunk_index += 1
                
                # Move start position with overlap
                start = end - overlap if end < len(text) else end
            
            logger.info(f"Document {doc_id} split into {len(chunks)} chunks")
            return chunks
            
        except Exception as e:
            logger.error(f"Failed to chunk document {doc_id}: {e}")
            raise DocumentProcessingError(f"Document chunking failed: {e}")
    
    def _generate_chunk_id(self, doc_id: str, chunk_index: int) -> str:
        """Generate unique chunk ID"""
        content = f"{doc_id}_{chunk_index}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]
    
    async def process_document(self, doc_id: str, text: str, metadata: Dict[str, Any] = None) -> List[EmbeddingResult]:
        """Process a document: chunk it and generate embeddings"""
        try:
            # Chunk the document
            chunks = await self.chunk_document(text, doc_id, metadata)
            
            if not chunks:
                raise DocumentProcessingError("No chunks generated from document")
            
            # Extract texts for embedding
            chunk_texts = [chunk.chunk_text for chunk in chunks]
            
            # Generate embeddings
            embeddings = await self.generate_embeddings(chunk_texts)
            
            if len(embeddings) != len(chunks):
                raise EmbeddingServiceError("Mismatch between chunks and embeddings count")
            
            # Create embedding results
            results = []
            for chunk, embedding in zip(chunks, embeddings):
                result = EmbeddingResult(
                    chunk_id=chunk.chunk_id,
                    embedding=embedding,
                    dimension=len(embedding),
                    model_name=self.config.embedding_model,
                    created_at=datetime.utcnow()
                )
                results.append(result)
            
            # Store in database
            await self._store_embeddings(chunks, results)
            
            logger.info(f"Processed document {doc_id} with {len(results)} embeddings")
            return results
            
        except Exception as e:
            logger.error(f"Failed to process document {doc_id}: {e}")
            raise DocumentProcessingError(f"Document processing failed: {e}")
    
    async def _store_embeddings(self, chunks: List[DocumentChunk], results: List[EmbeddingResult]):
        """Store chunks and embeddings in database"""
        try:
            async with self.db_pool.acquire() as conn:
                async with conn.transaction():
                    # Insert chunks with embeddings
                    for chunk, result in zip(chunks, results):
                        await conn.execute("""
                            INSERT INTO document_chunks 
                            (chunk_id, doc_id, chunk_text, chunk_index, embedding, metadata, created_at)
                            VALUES ($1, $2, $3, $4, $5, $6, $7)
                            ON CONFLICT (chunk_id) DO UPDATE SET
                                chunk_text = EXCLUDED.chunk_text,
                                embedding = EXCLUDED.embedding,
                                metadata = EXCLUDED.metadata,
                                created_at = EXCLUDED.created_at
                        """, 
                        chunk.chunk_id,
                        chunk.doc_id,
                        chunk.chunk_text,
                        chunk.chunk_index,
                        result.embedding,
                        json.dumps(chunk.metadata),
                        chunk.created_at
                        )
            
            logger.info(f"Stored {len(chunks)} chunks with embeddings")
            
        except Exception as e:
            logger.error(f"Failed to store embeddings: {e}")
            raise EmbeddingServiceError(f"Database storage failed: {e}")
    
    async def search_similar_documents(
        self, 
        query_text: str, 
        limit: int = 5,
        similarity_threshold: float = 0.7,
        doc_filters: Dict[str, Any] = None
    ) -> List[Dict[str, Any]]:
        """Search for similar document chunks using vector similarity"""
        try:
            # Generate embedding for query
            query_embeddings = await self.generate_embeddings([query_text])
            if not query_embeddings:
                raise EmbeddingServiceError("Failed to generate query embedding")
            
            query_embedding = query_embeddings[0]
            
            # Build SQL query with optional filters
            base_query = """
                SELECT 
                    dc.chunk_id,
                    dc.doc_id,
                    dc.chunk_text,
                    dc.chunk_index,
                    dc.metadata,
                    dc.embedding <=> $1 as distance,
                    1 - (dc.embedding <=> $1) as similarity
                FROM document_chunks dc
                WHERE 1 - (dc.embedding <=> $1) >= $2
            """
            
            params = [query_embedding, similarity_threshold]
            param_count = 2
            
            # Add document filters if provided
            if doc_filters:
                for key, value in doc_filters.items():
                    param_count += 1
                    base_query += f" AND dc.metadata->>${param_count} = ${param_count + 1}"
                    params.extend([key, str(value)])
                    param_count += 1
            
            base_query += f" ORDER BY similarity DESC LIMIT ${param_count + 1}"
            params.append(limit)
            
            # Execute search
            async with self.db_pool.acquire() as conn:
                rows = await conn.fetch(base_query, *params)
            
            # Format results
            results = []
            for row in rows:
                result = {
                    'chunk_id': row['chunk_id'],
                    'doc_id': row['doc_id'],
                    'chunk_text': row['chunk_text'],
                    'chunk_index': row['chunk_index'],
                    'metadata': json.loads(row['metadata']) if row['metadata'] else {},
                    'similarity': float(row['similarity']),
                    'distance': float(row['distance'])
                }
                results.append(result)
            
            logger.info(f"Found {len(results)} similar documents for query")
            return results
            
        except Exception as e:
            logger.error(f"Failed to search similar documents: {e}")
            raise EmbeddingServiceError(f"Document search failed: {e}")
    
    async def get_document_chunks(self, doc_id: str) -> List[Dict[str, Any]]:
        """Get all chunks for a specific document"""
        try:
            async with self.db_pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT chunk_id, chunk_text, chunk_index, metadata, created_at
                    FROM document_chunks
                    WHERE doc_id = $1
                    ORDER BY chunk_index
                """, doc_id)
            
            chunks = []
            for row in rows:
                chunk = {
                    'chunk_id': row['chunk_id'],
                    'chunk_text': row['chunk_text'],
                    'chunk_index': row['chunk_index'],
                    'metadata': json.loads(row['metadata']) if row['metadata'] else {},
                    'created_at': row['created_at'].isoformat()
                }
                chunks.append(chunk)
            
            logger.info(f"Retrieved {len(chunks)} chunks for document {doc_id}")
            return chunks
            
        except Exception as e:
            logger.error(f"Failed to get document chunks: {e}")
            raise EmbeddingServiceError(f"Chunk retrieval failed: {e}")
    
    async def delete_document_embeddings(self, doc_id: str) -> bool:
        """Delete all embeddings for a document"""
        try:
            async with self.db_pool.acquire() as conn:
                result = await conn.execute("""
                    DELETE FROM document_chunks WHERE doc_id = $1
                """, doc_id)
            
            deleted_count = int(result.split()[-1])
            logger.info(f"Deleted {deleted_count} chunks for document {doc_id}")
            return deleted_count > 0
            
        except Exception as e:
            logger.error(f"Failed to delete document embeddings: {e}")
            raise EmbeddingServiceError(f"Embedding deletion failed: {e}")
    
    async def get_embedding_stats(self) -> Dict[str, Any]:
        """Get statistics about stored embeddings"""
        try:
            async with self.db_pool.acquire() as conn:
                stats = await conn.fetchrow("""
                    SELECT 
                        COUNT(*) as total_chunks,
                        COUNT(DISTINCT doc_id) as total_documents,
                        AVG(LENGTH(chunk_text)) as avg_chunk_length,
                        MIN(created_at) as oldest_embedding,
                        MAX(created_at) as newest_embedding
                    FROM document_chunks
                """)
            
            return {
                'total_chunks': stats['total_chunks'],
                'total_documents': stats['total_documents'],
                'avg_chunk_length': float(stats['avg_chunk_length']) if stats['avg_chunk_length'] else 0,
                'oldest_embedding': stats['oldest_embedding'].isoformat() if stats['oldest_embedding'] else None,
                'newest_embedding': stats['newest_embedding'].isoformat() if stats['newest_embedding'] else None
            }
            
        except Exception as e:
            logger.error(f"Failed to get embedding stats: {e}")
            raise EmbeddingServiceError(f"Stats retrieval failed: {e}")
    
    async def close(self):
        """Close database connections and cleanup resources"""
        try:
            if self.db_pool:
                await self.db_pool.close()
            logger.info("Embedding service closed successfully")
        except Exception as e:
            logger.error(f"Error closing embedding service: {e}")


# Example usage and testing
async def main():
    """Example usage of the EmbeddingService"""
    from .config import EmbeddingConfig
    
    config = EmbeddingConfig()
    service = EmbeddingService(config)
    
    try:
        await service.initialize_db_pool()
        
        # Example document processing
        doc_text = """
        This is a sample financial document about loan applications.
        It contains information about credit scoring, risk assessment,
        and regulatory compliance requirements for financial institutions.
        """
        
        # Process document
        results = await service.process_document(
            doc_id="sample_doc_001",
            text=doc_text,
            metadata={"type": "loan_policy", "version": "1.0"}
        )
        
        print(f"Generated {len(results)} embeddings")
        
        # Search for similar content
        similar_docs = await service.search_similar_documents(
            query_text="loan application requirements",
            limit=3
        )
        
        print(f"Found {len(similar_docs)} similar documents")
        for doc in similar_docs:
            print(f"- {doc['doc_id']}: {doc['similarity']:.3f}")
        
        # Get stats
        stats = await service.get_embedding_stats()
        print(f"Embedding stats: {stats}")
        
    finally:
        await service.close()


if __name__ == "__main__":
    asyncio.run(main())
