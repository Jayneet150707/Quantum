"""
PostgreSQL with pgvector client for Quantum Financial Platform
Handles vector operations and database management
"""

import asyncio
import logging
from typing import List, Dict, Any, Optional, Tuple, Union
from dataclasses import dataclass
from datetime import datetime
import json
import uuid

import asyncpg
import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential

from .exceptions import VectorStoreError, DatabaseConnectionError, VectorSearchError
from .config import VectorStoreConfig

logger = logging.getLogger(__name__)


@dataclass
class VectorDocument:
    """Represents a document with vector embedding"""
    id: str
    content: str
    embedding: List[float]
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: Optional[datetime] = None


@dataclass
class SearchResult:
    """Represents a vector search result"""
    id: str
    content: str
    metadata: Dict[str, Any]
    similarity: float
    distance: float


class PgVectorClient:
    """Client for PostgreSQL with pgvector extension"""
    
    def __init__(self, config: VectorStoreConfig):
        self.config = config
        self.pool: Optional[asyncpg.Pool] = None
        self._connection_string = self._build_connection_string()
    
    def _build_connection_string(self) -> str:
        """Build PostgreSQL connection string"""
        return (
            f"postgresql://{self.config.db_user}:{self.config.db_password}"
            f"@{self.config.db_host}:{self.config.db_port}/{self.config.db_name}"
        )
    
    async def initialize(self):
        """Initialize the database connection pool and setup tables"""
        try:
            self.pool = await asyncpg.create_pool(
                self._connection_string,
                min_size=self.config.min_connections,
                max_size=self.config.max_connections,
                command_timeout=self.config.command_timeout,
                server_settings={
                    'application_name': 'quantum-vector-store',
                    'search_path': 'public'
                }
            )
            
            # Setup database schema
            await self._setup_database()
            
            logger.info("PgVector client initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize PgVector client: {e}")
            raise DatabaseConnectionError(f"Database initialization failed: {e}")
    
    async def _setup_database(self):
        """Setup database schema and extensions"""
        try:
            async with self.pool.acquire() as conn:
                # Enable pgvector extension
                await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                
                # Create vector documents table
                await conn.execute(f"""
                    CREATE TABLE IF NOT EXISTS vector_documents (
                        id VARCHAR(255) PRIMARY KEY,
                        content TEXT NOT NULL,
                        embedding vector({self.config.vector_dimension}),
                        metadata JSONB DEFAULT '{{}}',
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    )
                """)
                
                # Create indexes for efficient vector search
                await conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_vector_documents_embedding_cosine
                    ON vector_documents USING ivfflat (embedding vector_cosine_ops)
                    WITH (lists = 100)
                """)
                
                await conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_vector_documents_embedding_l2
                    ON vector_documents USING ivfflat (embedding vector_l2_ops)
                    WITH (lists = 100)
                """)
                
                await conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_vector_documents_metadata
                    ON vector_documents USING gin (metadata)
                """)
                
                await conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_vector_documents_created_at
                    ON vector_documents(created_at)
                """)
                
                # Create collections table for organizing documents
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS vector_collections (
                        id VARCHAR(255) PRIMARY KEY,
                        name VARCHAR(255) NOT NULL UNIQUE,
                        description TEXT,
                        metadata JSONB DEFAULT '{}',
                        created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                        updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                    )
                """)
                
                # Create document-collection mapping
                await conn.execute("""
                    CREATE TABLE IF NOT EXISTS document_collections (
                        document_id VARCHAR(255) REFERENCES vector_documents(id) ON DELETE CASCADE,
                        collection_id VARCHAR(255) REFERENCES vector_collections(id) ON DELETE CASCADE,
                        added_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                        PRIMARY KEY (document_id, collection_id)
                    )
                """)
                
                logger.info("Database schema setup completed")
                
        except Exception as e:
            logger.error(f"Failed to setup database schema: {e}")
            raise VectorStoreError(f"Schema setup failed: {e}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10)
    )
    async def insert_document(
        self, 
        content: str, 
        embedding: List[float], 
        metadata: Dict[str, Any] = None,
        document_id: Optional[str] = None
    ) -> str:
        """Insert a document with its vector embedding"""
        try:
            if not document_id:
                document_id = str(uuid.uuid4())
            
            if len(embedding) != self.config.vector_dimension:
                raise VectorStoreError(
                    f"Embedding dimension {len(embedding)} doesn't match "
                    f"configured dimension {self.config.vector_dimension}"
                )
            
            async with self.pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO vector_documents (id, content, embedding, metadata, created_at)
                    VALUES ($1, $2, $3, $4, NOW())
                    ON CONFLICT (id) DO UPDATE SET
                        content = EXCLUDED.content,
                        embedding = EXCLUDED.embedding,
                        metadata = EXCLUDED.metadata,
                        updated_at = NOW()
                """, document_id, content, embedding, json.dumps(metadata or {}))
            
            logger.debug(f"Inserted document {document_id}")
            return document_id
            
        except Exception as e:
            logger.error(f"Failed to insert document: {e}")
            raise VectorStoreError(f"Document insertion failed: {e}")
    
    async def insert_documents_batch(
        self, 
        documents: List[Tuple[str, List[float], Dict[str, Any]]]
    ) -> List[str]:
        """Insert multiple documents in a batch"""
        try:
            document_ids = []
            
            async with self.pool.acquire() as conn:
                async with conn.transaction():
                    for content, embedding, metadata in documents:
                        document_id = str(uuid.uuid4())
                        
                        if len(embedding) != self.config.vector_dimension:
                            raise VectorStoreError(
                                f"Embedding dimension {len(embedding)} doesn't match "
                                f"configured dimension {self.config.vector_dimension}"
                            )
                        
                        await conn.execute("""
                            INSERT INTO vector_documents (id, content, embedding, metadata, created_at)
                            VALUES ($1, $2, $3, $4, NOW())
                        """, document_id, content, embedding, json.dumps(metadata or {}))
                        
                        document_ids.append(document_id)
            
            logger.info(f"Inserted {len(document_ids)} documents in batch")
            return document_ids
            
        except Exception as e:
            logger.error(f"Failed to insert documents batch: {e}")
            raise VectorStoreError(f"Batch insertion failed: {e}")
    
    async def search_similar(
        self,
        query_embedding: List[float],
        limit: int = 10,
        similarity_threshold: float = 0.0,
        metadata_filter: Dict[str, Any] = None,
        collection_id: Optional[str] = None,
        distance_metric: str = "cosine"
    ) -> List[SearchResult]:
        """Search for similar documents using vector similarity"""
        try:
            if len(query_embedding) != self.config.vector_dimension:
                raise VectorSearchError(
                    f"Query embedding dimension {len(query_embedding)} doesn't match "
                    f"configured dimension {self.config.vector_dimension}"
                )
            
            # Choose distance operator based on metric
            if distance_metric == "cosine":
                distance_op = "<=>"
                similarity_expr = "1 - (vd.embedding <=> $1)"
            elif distance_metric == "l2":
                distance_op = "<->"
                similarity_expr = "1 / (1 + (vd.embedding <-> $1))"
            else:
                raise VectorSearchError(f"Unsupported distance metric: {distance_metric}")
            
            # Build base query
            base_query = f"""
                SELECT 
                    vd.id,
                    vd.content,
                    vd.metadata,
                    vd.embedding {distance_op} $1 as distance,
                    {similarity_expr} as similarity
                FROM vector_documents vd
            """
            
            params = [query_embedding]
            where_conditions = []
            param_count = 1
            
            # Add collection filter
            if collection_id:
                base_query += " JOIN document_collections dc ON vd.id = dc.document_id"
                param_count += 1
                where_conditions.append(f"dc.collection_id = ${param_count}")
                params.append(collection_id)
            
            # Add metadata filters
            if metadata_filter:
                for key, value in metadata_filter.items():
                    param_count += 1
                    where_conditions.append(f"vd.metadata->>${param_count} = ${param_count + 1}")
                    params.extend([key, str(value)])
                    param_count += 1
            
            # Add similarity threshold
            if similarity_threshold > 0:
                param_count += 1
                where_conditions.append(f"{similarity_expr} >= ${param_count}")
                params.append(similarity_threshold)
            
            # Combine conditions
            if where_conditions:
                base_query += " WHERE " + " AND ".join(where_conditions)
            
            # Add ordering and limit
            param_count += 1
            base_query += f" ORDER BY distance ASC LIMIT ${param_count}"
            params.append(limit)
            
            # Execute search
            async with self.pool.acquire() as conn:
                rows = await conn.fetch(base_query, *params)
            
            # Format results
            results = []
            for row in rows:
                result = SearchResult(
                    id=row['id'],
                    content=row['content'],
                    metadata=json.loads(row['metadata']) if row['metadata'] else {},
                    similarity=float(row['similarity']),
                    distance=float(row['distance'])
                )
                results.append(result)
            
            logger.debug(f"Found {len(results)} similar documents")
            return results
            
        except Exception as e:
            logger.error(f"Failed to search similar documents: {e}")
            raise VectorSearchError(f"Vector search failed: {e}")
    
    async def get_document(self, document_id: str) -> Optional[VectorDocument]:
        """Get a document by ID"""
        try:
            async with self.pool.acquire() as conn:
                row = await conn.fetchrow("""
                    SELECT id, content, embedding, metadata, created_at, updated_at
                    FROM vector_documents
                    WHERE id = $1
                """, document_id)
            
            if not row:
                return None
            
            return VectorDocument(
                id=row['id'],
                content=row['content'],
                embedding=list(row['embedding']),
                metadata=json.loads(row['metadata']) if row['metadata'] else {},
                created_at=row['created_at'],
                updated_at=row['updated_at']
            )
            
        except Exception as e:
            logger.error(f"Failed to get document {document_id}: {e}")
            raise VectorStoreError(f"Document retrieval failed: {e}")
    
    async def delete_document(self, document_id: str) -> bool:
        """Delete a document by ID"""
        try:
            async with self.pool.acquire() as conn:
                result = await conn.execute("""
                    DELETE FROM vector_documents WHERE id = $1
                """, document_id)
            
            deleted = int(result.split()[-1]) > 0
            if deleted:
                logger.debug(f"Deleted document {document_id}")
            
            return deleted
            
        except Exception as e:
            logger.error(f"Failed to delete document {document_id}: {e}")
            raise VectorStoreError(f"Document deletion failed: {e}")
    
    async def create_collection(
        self, 
        name: str, 
        description: str = None, 
        metadata: Dict[str, Any] = None
    ) -> str:
        """Create a new collection"""
        try:
            collection_id = str(uuid.uuid4())
            
            async with self.pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO vector_collections (id, name, description, metadata, created_at)
                    VALUES ($1, $2, $3, $4, NOW())
                """, collection_id, name, description, json.dumps(metadata or {}))
            
            logger.info(f"Created collection {name} with ID {collection_id}")
            return collection_id
            
        except Exception as e:
            logger.error(f"Failed to create collection {name}: {e}")
            raise VectorStoreError(f"Collection creation failed: {e}")
    
    async def add_document_to_collection(self, document_id: str, collection_id: str):
        """Add a document to a collection"""
        try:
            async with self.pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO document_collections (document_id, collection_id, added_at)
                    VALUES ($1, $2, NOW())
                    ON CONFLICT (document_id, collection_id) DO NOTHING
                """, document_id, collection_id)
            
            logger.debug(f"Added document {document_id} to collection {collection_id}")
            
        except Exception as e:
            logger.error(f"Failed to add document to collection: {e}")
            raise VectorStoreError(f"Collection assignment failed: {e}")
    
    async def get_collection_documents(
        self, 
        collection_id: str, 
        limit: int = 100, 
        offset: int = 0
    ) -> List[VectorDocument]:
        """Get documents in a collection"""
        try:
            async with self.pool.acquire() as conn:
                rows = await conn.fetch("""
                    SELECT vd.id, vd.content, vd.embedding, vd.metadata, vd.created_at, vd.updated_at
                    FROM vector_documents vd
                    JOIN document_collections dc ON vd.id = dc.document_id
                    WHERE dc.collection_id = $1
                    ORDER BY dc.added_at DESC
                    LIMIT $2 OFFSET $3
                """, collection_id, limit, offset)
            
            documents = []
            for row in rows:
                doc = VectorDocument(
                    id=row['id'],
                    content=row['content'],
                    embedding=list(row['embedding']),
                    metadata=json.loads(row['metadata']) if row['metadata'] else {},
                    created_at=row['created_at'],
                    updated_at=row['updated_at']
                )
                documents.append(doc)
            
            logger.debug(f"Retrieved {len(documents)} documents from collection {collection_id}")
            return documents
            
        except Exception as e:
            logger.error(f"Failed to get collection documents: {e}")
            raise VectorStoreError(f"Collection document retrieval failed: {e}")
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get database statistics"""
        try:
            async with self.pool.acquire() as conn:
                stats = await conn.fetchrow("""
                    SELECT 
                        COUNT(*) as total_documents,
                        AVG(LENGTH(content)) as avg_content_length,
                        MIN(created_at) as oldest_document,
                        MAX(created_at) as newest_document
                    FROM vector_documents
                """)
                
                collection_stats = await conn.fetchrow("""
                    SELECT COUNT(*) as total_collections
                    FROM vector_collections
                """)
            
            return {
                'total_documents': stats['total_documents'],
                'total_collections': collection_stats['total_collections'],
                'avg_content_length': float(stats['avg_content_length']) if stats['avg_content_length'] else 0,
                'oldest_document': stats['oldest_document'].isoformat() if stats['oldest_document'] else None,
                'newest_document': stats['newest_document'].isoformat() if stats['newest_document'] else None
            }
            
        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            raise VectorStoreError(f"Stats retrieval failed: {e}")
    
    async def close(self):
        """Close database connections"""
        try:
            if self.pool:
                await self.pool.close()
            logger.info("PgVector client closed successfully")
        except Exception as e:
            logger.error(f"Error closing PgVector client: {e}")


# Example usage and testing
async def main():
    """Example usage of PgVectorClient"""
    from .config import VectorStoreConfig
    
    config = VectorStoreConfig()
    client = PgVectorClient(config)
    
    try:
        await client.initialize()
        
        # Example document insertion
        embedding = np.random.rand(768).tolist()  # Random embedding for testing
        doc_id = await client.insert_document(
            content="This is a sample financial document about loan policies.",
            embedding=embedding,
            metadata={"type": "policy", "category": "loans"}
        )
        
        print(f"Inserted document: {doc_id}")
        
        # Example search
        query_embedding = np.random.rand(768).tolist()
        results = await client.search_similar(
            query_embedding=query_embedding,
            limit=5,
            similarity_threshold=0.5
        )
        
        print(f"Found {len(results)} similar documents")
        for result in results:
            print(f"- {result.id}: {result.similarity:.3f}")
        
        # Get stats
        stats = await client.get_stats()
        print(f"Database stats: {stats}")
        
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
