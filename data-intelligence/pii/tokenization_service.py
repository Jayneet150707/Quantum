"""
PII Tokenization Service for Quantum Financial Platform
Handles tokenization and detokenization of sensitive data using Google KMS
"""

import asyncio
import logging
from typing import Dict, Any, Optional, List, Union
from dataclasses import dataclass
from datetime import datetime
import hashlib
import base64
import json
import re

from google.cloud import kms
from google.cloud import secretmanager
from google.auth import default
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import asyncpg
from tenacity import retry, stop_after_attempt, wait_exponential

from .exceptions import TokenizationError, PIIDetectionError, DecryptionError
from .config import TokenizationConfig

logger = logging.getLogger(__name__)


@dataclass
class TokenizationResult:
    """Result of tokenization operation"""
    original_value: str
    token: str
    token_type: str
    created_at: datetime
    metadata: Dict[str, Any]


@dataclass
class PIIPattern:
    """PII detection pattern"""
    name: str
    pattern: str
    token_prefix: str
    description: str


class TokenizationService:
    """Service for PII tokenization and detokenization"""
    
    def __init__(self, config: TokenizationConfig):
        self.config = config
        self.kms_client: Optional[kms.KeyManagementServiceClient] = None
        self.secret_client: Optional[secretmanager.SecretManagerServiceClient] = None
        self.db_pool: Optional[asyncpg.Pool] = None
        self.encryption_key: Optional[bytes] = None
        self.pii_patterns: List[PIIPattern] = []
        self._setup_clients()
        self._setup_pii_patterns()
    
    def _setup_clients(self):
        """Initialize Google Cloud clients"""
        try:
            credentials, project = default()
            
            # Initialize KMS client
            self.kms_client = kms.KeyManagementServiceClient(credentials=credentials)
            
            # Initialize Secret Manager client
            self.secret_client = secretmanager.SecretManagerServiceClient(credentials=credentials)
            
            logger.info("Tokenization service clients initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize clients: {e}")
            raise TokenizationError(f"Client initialization failed: {e}")
    
    def _setup_pii_patterns(self):
        """Setup PII detection patterns"""
        self.pii_patterns = [
            PIIPattern(
                name="credit_card",
                pattern=r'\b(?:\d{4}[-\s]?){3}\d{4}\b',
                token_prefix="CC_",
                description="Credit card number"
            ),
            PIIPattern(
                name="ssn",
                pattern=r'\b\d{3}-?\d{2}-?\d{4}\b',
                token_prefix="SSN_",
                description="Social Security Number"
            ),
            PIIPattern(
                name="phone",
                pattern=r'\b(?:\+?1[-.\s]?)?\(?([0-9]{3})\)?[-.\s]?([0-9]{3})[-.\s]?([0-9]{4})\b',
                token_prefix="PHONE_",
                description="Phone number"
            ),
            PIIPattern(
                name="email",
                pattern=r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
                token_prefix="EMAIL_",
                description="Email address"
            ),
            PIIPattern(
                name="aadhaar",
                pattern=r'\b\d{4}\s?\d{4}\s?\d{4}\b',
                token_prefix="AADHAAR_",
                description="Aadhaar number (India)"
            ),
            PIIPattern(
                name="pan",
                pattern=r'\b[A-Z]{5}\d{4}[A-Z]\b',
                token_prefix="PAN_",
                description="PAN number (India)"
            ),
            PIIPattern(
                name="account_number",
                pattern=r'\b\d{10,18}\b',
                token_prefix="ACCT_",
                description="Bank account number"
            )
        ]
    
    async def initialize(self):
        """Initialize the tokenization service"""
        try:
            # Initialize database connection pool
            await self._initialize_db_pool()
            
            # Setup encryption key
            await self._setup_encryption_key()
            
            logger.info("Tokenization service initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize tokenization service: {e}")
            raise TokenizationError(f"Service initialization failed: {e}")
    
    async def _initialize_db_pool(self):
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
            
            # Create tables
            async with self.db_pool.acquire() as conn:
                await self._create_tables(conn)
            
            logger.info("Database pool initialized for tokenization service")
            
        except Exception as e:
            logger.error(f"Failed to initialize database pool: {e}")
            raise TokenizationError(f"Database initialization failed: {e}")
    
    async def _create_tables(self, conn: asyncpg.Connection):
        """Create necessary database tables"""
        try:
            # Create token vault table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS token_vault (
                    token VARCHAR(255) PRIMARY KEY,
                    encrypted_value TEXT NOT NULL,
                    token_type VARCHAR(50) NOT NULL,
                    metadata JSONB DEFAULT '{}',
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    last_accessed TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
                    access_count INTEGER DEFAULT 0
                )
            """)
            
            # Create audit log table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS tokenization_audit (
                    id SERIAL PRIMARY KEY,
                    operation VARCHAR(20) NOT NULL,
                    token VARCHAR(255),
                    token_type VARCHAR(50),
                    user_id VARCHAR(255),
                    ip_address INET,
                    metadata JSONB DEFAULT '{}',
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
                )
            """)
            
            # Create indexes
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_token_vault_type 
                ON token_vault(token_type)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_token_vault_created_at 
                ON token_vault(created_at)
            """)
            
            await conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_tokenization_audit_created_at 
                ON tokenization_audit(created_at)
            """)
            
            logger.info("Tokenization database tables created successfully")
            
        except Exception as e:
            logger.error(f"Failed to create database tables: {e}")
            raise TokenizationError(f"Table creation failed: {e}")
    
    async def _setup_encryption_key(self):
        """Setup encryption key from KMS"""
        try:
            # Get the encryption key from KMS
            key_name = (
                f"projects/{self.config.project_id}/locations/{self.config.location}/"
                f"keyRings/{self.config.key_ring_name}/cryptoKeys/{self.config.crypto_key_name}"
            )
            
            # For this example, we'll derive a key from KMS
            # In production, you might want to use envelope encryption
            key_material = await self._get_key_from_kms(key_name)
            
            # Derive encryption key using PBKDF2
            kdf = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=b'quantum_salt',  # In production, use a random salt
                iterations=100000,
            )
            self.encryption_key = base64.urlsafe_b64encode(kdf.derive(key_material))
            
            logger.info("Encryption key setup completed")
            
        except Exception as e:
            logger.error(f"Failed to setup encryption key: {e}")
            raise TokenizationError(f"Encryption key setup failed: {e}")
    
    async def _get_key_from_kms(self, key_name: str) -> bytes:
        """Get encryption key material from KMS"""
        try:
            # This is a simplified example
            # In production, you would use proper KMS operations
            return hashlib.sha256(key_name.encode()).digest()
            
        except Exception as e:
            logger.error(f"Failed to get key from KMS: {e}")
            raise TokenizationError(f"KMS key retrieval failed: {e}")
    
    def detect_pii(self, text: str) -> List[Dict[str, Any]]:
        """Detect PII patterns in text"""
        try:
            detected_pii = []
            
            for pattern in self.pii_patterns:
                matches = re.finditer(pattern.pattern, text, re.IGNORECASE)
                
                for match in matches:
                    detected_pii.append({
                        'type': pattern.name,
                        'value': match.group(),
                        'start': match.start(),
                        'end': match.end(),
                        'description': pattern.description,
                        'confidence': self._calculate_confidence(pattern.name, match.group())
                    })
            
            return detected_pii
            
        except Exception as e:
            logger.error(f"Failed to detect PII: {e}")
            raise PIIDetectionError(f"PII detection failed: {e}")
    
    def _calculate_confidence(self, pii_type: str, value: str) -> float:
        """Calculate confidence score for PII detection"""
        # Simple confidence calculation based on pattern matching
        confidence_scores = {
            'credit_card': 0.95 if self._validate_credit_card(value) else 0.7,
            'ssn': 0.9,
            'phone': 0.8,
            'email': 0.95,
            'aadhaar': 0.9,
            'pan': 0.95,
            'account_number': 0.6
        }
        return confidence_scores.get(pii_type, 0.5)
    
    def _validate_credit_card(self, number: str) -> bool:
        """Validate credit card number using Luhn algorithm"""
        try:
            # Remove spaces and hyphens
            number = re.sub(r'[-\s]', '', number)
            
            # Luhn algorithm
            def luhn_checksum(card_num):
                def digits_of(n):
                    return [int(d) for d in str(n)]
                
                digits = digits_of(card_num)
                odd_digits = digits[-1::-2]
                even_digits = digits[-2::-2]
                checksum = sum(odd_digits)
                for d in even_digits:
                    checksum += sum(digits_of(d * 2))
                return checksum % 10
            
            return luhn_checksum(number) == 0
            
        except:
            return False
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8)
    )
    async def tokenize(
        self, 
        value: str, 
        token_type: str,
        metadata: Dict[str, Any] = None,
        user_id: Optional[str] = None
    ) -> str:
        """Tokenize a sensitive value"""
        try:
            # Generate token
            token = self._generate_token(token_type)
            
            # Encrypt the value
            encrypted_value = self._encrypt_value(value)
            
            # Store in vault
            async with self.db_pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO token_vault (token, encrypted_value, token_type, metadata, created_at)
                    VALUES ($1, $2, $3, $4, NOW())
                """, token, encrypted_value, token_type, json.dumps(metadata or {}))
            
            # Log the operation
            await self._log_operation("TOKENIZE", token, token_type, user_id, metadata)
            
            logger.debug(f"Tokenized value with token {token}")
            return token
            
        except Exception as e:
            logger.error(f"Failed to tokenize value: {e}")
            raise TokenizationError(f"Tokenization failed: {e}")
    
    def _generate_token(self, token_type: str) -> str:
        """Generate a unique token"""
        # Find the appropriate prefix
        prefix = "TOK_"
        for pattern in self.pii_patterns:
            if pattern.name == token_type:
                prefix = pattern.token_prefix
                break
        
        # Generate unique identifier
        import uuid
        unique_id = str(uuid.uuid4()).replace('-', '')[:16]
        
        return f"{prefix}{unique_id}"
    
    def _encrypt_value(self, value: str) -> str:
        """Encrypt a value using Fernet encryption"""
        try:
            fernet = Fernet(self.encryption_key)
            encrypted = fernet.encrypt(value.encode())
            return base64.b64encode(encrypted).decode()
            
        except Exception as e:
            logger.error(f"Failed to encrypt value: {e}")
            raise TokenizationError(f"Encryption failed: {e}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=8)
    )
    async def detokenize(
        self, 
        token: str,
        user_id: Optional[str] = None
    ) -> Optional[str]:
        """Detokenize a token to get the original value"""
        try:
            # Retrieve from vault
            async with self.db_pool.acquire() as conn:
                row = await conn.fetchrow("""
                    SELECT encrypted_value, token_type, metadata
                    FROM token_vault
                    WHERE token = $1
                """, token)
                
                if not row:
                    return None
                
                # Update access tracking
                await conn.execute("""
                    UPDATE token_vault
                    SET last_accessed = NOW(), access_count = access_count + 1
                    WHERE token = $1
                """, token)
            
            # Decrypt the value
            decrypted_value = self._decrypt_value(row['encrypted_value'])
            
            # Log the operation
            await self._log_operation("DETOKENIZE", token, row['token_type'], user_id)
            
            logger.debug(f"Detokenized token {token}")
            return decrypted_value
            
        except Exception as e:
            logger.error(f"Failed to detokenize token {token}: {e}")
            raise TokenizationError(f"Detokenization failed: {e}")
    
    def _decrypt_value(self, encrypted_value: str) -> str:
        """Decrypt an encrypted value"""
        try:
            fernet = Fernet(self.encryption_key)
            encrypted_bytes = base64.b64decode(encrypted_value.encode())
            decrypted = fernet.decrypt(encrypted_bytes)
            return decrypted.decode()
            
        except Exception as e:
            logger.error(f"Failed to decrypt value: {e}")
            raise DecryptionError(f"Decryption failed: {e}")
    
    async def tokenize_text(
        self, 
        text: str,
        auto_detect: bool = True,
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Tokenize PII found in text"""
        try:
            result = {
                'original_text': text,
                'tokenized_text': text,
                'tokens': [],
                'pii_detected': []
            }
            
            if auto_detect:
                # Detect PII in text
                detected_pii = self.detect_pii(text)
                result['pii_detected'] = detected_pii
                
                # Tokenize detected PII
                tokenized_text = text
                offset = 0
                
                for pii in detected_pii:
                    if pii['confidence'] >= self.config.min_confidence_threshold:
                        # Tokenize the PII value
                        token = await self.tokenize(
                            pii['value'], 
                            pii['type'],
                            {'confidence': pii['confidence'], 'description': pii['description']},
                            user_id
                        )
                        
                        # Replace in text
                        start = pii['start'] + offset
                        end = pii['end'] + offset
                        
                        tokenized_text = (
                            tokenized_text[:start] + 
                            token + 
                            tokenized_text[end:]
                        )
                        
                        # Update offset for subsequent replacements
                        offset += len(token) - len(pii['value'])
                        
                        result['tokens'].append({
                            'token': token,
                            'type': pii['type'],
                            'original_value': pii['value'],
                            'confidence': pii['confidence']
                        })
                
                result['tokenized_text'] = tokenized_text
            
            return result
            
        except Exception as e:
            logger.error(f"Failed to tokenize text: {e}")
            raise TokenizationError(f"Text tokenization failed: {e}")
    
    async def detokenize_text(
        self, 
        tokenized_text: str,
        user_id: Optional[str] = None
    ) -> str:
        """Detokenize tokens found in text"""
        try:
            # Find all tokens in the text
            token_pattern = r'\b(?:CC_|SSN_|PHONE_|EMAIL_|AADHAAR_|PAN_|ACCT_|TOK_)[A-Za-z0-9]+\b'
            tokens = re.findall(token_pattern, tokenized_text)
            
            detokenized_text = tokenized_text
            
            for token in tokens:
                original_value = await self.detokenize(token, user_id)
                if original_value:
                    detokenized_text = detokenized_text.replace(token, original_value)
            
            return detokenized_text
            
        except Exception as e:
            logger.error(f"Failed to detokenize text: {e}")
            raise TokenizationError(f"Text detokenization failed: {e}")
    
    async def _log_operation(
        self, 
        operation: str, 
        token: str, 
        token_type: str,
        user_id: Optional[str] = None,
        metadata: Dict[str, Any] = None
    ):
        """Log tokenization operations for audit"""
        try:
            async with self.db_pool.acquire() as conn:
                await conn.execute("""
                    INSERT INTO tokenization_audit 
                    (operation, token, token_type, user_id, metadata, created_at)
                    VALUES ($1, $2, $3, $4, $5, NOW())
                """, operation, token, token_type, user_id, json.dumps(metadata or {}))
                
        except Exception as e:
            logger.warning(f"Failed to log operation: {e}")
    
    async def get_token_info(self, token: str) -> Optional[Dict[str, Any]]:
        """Get information about a token without decrypting it"""
        try:
            async with self.db_pool.acquire() as conn:
                row = await conn.fetchrow("""
                    SELECT token_type, metadata, created_at, last_accessed, access_count
                    FROM token_vault
                    WHERE token = $1
                """, token)
                
                if not row:
                    return None
                
                return {
                    'token': token,
                    'token_type': row['token_type'],
                    'metadata': json.loads(row['metadata']) if row['metadata'] else {},
                    'created_at': row['created_at'].isoformat(),
                    'last_accessed': row['last_accessed'].isoformat() if row['last_accessed'] else None,
                    'access_count': row['access_count']
                }
                
        except Exception as e:
            logger.error(f"Failed to get token info: {e}")
            raise TokenizationError(f"Token info retrieval failed: {e}")
    
    async def delete_token(self, token: str, user_id: Optional[str] = None) -> bool:
        """Delete a token from the vault"""
        try:
            async with self.db_pool.acquire() as conn:
                result = await conn.execute("""
                    DELETE FROM token_vault WHERE token = $1
                """, token)
                
                deleted = int(result.split()[-1]) > 0
                
                if deleted:
                    await self._log_operation("DELETE", token, "unknown", user_id)
                
                return deleted
                
        except Exception as e:
            logger.error(f"Failed to delete token: {e}")
            raise TokenizationError(f"Token deletion failed: {e}")
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get tokenization statistics"""
        try:
            async with self.db_pool.acquire() as conn:
                stats = await conn.fetchrow("""
                    SELECT 
                        COUNT(*) as total_tokens,
                        COUNT(DISTINCT token_type) as unique_types,
                        MIN(created_at) as oldest_token,
                        MAX(created_at) as newest_token,
                        SUM(access_count) as total_accesses
                    FROM token_vault
                """)
                
                type_stats = await conn.fetch("""
                    SELECT token_type, COUNT(*) as count
                    FROM token_vault
                    GROUP BY token_type
                    ORDER BY count DESC
                """)
                
                return {
                    'total_tokens': stats['total_tokens'],
                    'unique_types': stats['unique_types'],
                    'oldest_token': stats['oldest_token'].isoformat() if stats['oldest_token'] else None,
                    'newest_token': stats['newest_token'].isoformat() if stats['newest_token'] else None,
                    'total_accesses': stats['total_accesses'] or 0,
                    'tokens_by_type': [
                        {'type': row['token_type'], 'count': row['count']} 
                        for row in type_stats
                    ]
                }
                
        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            raise TokenizationError(f"Stats retrieval failed: {e}")
    
    async def close(self):
        """Close database connections and cleanup resources"""
        try:
            if self.db_pool:
                await self.db_pool.close()
            logger.info("Tokenization service closed successfully")
        except Exception as e:
            logger.error(f"Error closing tokenization service: {e}")


# Example usage and testing
async def main():
    """Example usage of TokenizationService"""
    from .config import TokenizationConfig
    
    config = TokenizationConfig()
    service = TokenizationService(config)
    
    try:
        await service.initialize()
        
        # Example text with PII
        text = """
        Customer John Doe's credit card number is 4532-1234-5678-9012.
        His SSN is 123-45-6789 and phone number is (555) 123-4567.
        Email: john.doe@example.com
        """
        
        print("Original text:")
        print(text)
        
        # Tokenize text
        result = service.tokenize_text(text, auto_detect=True, user_id="test_user")
        
        print("\nTokenized text:")
        print(result['tokenized_text'])
        
        print(f"\nDetected {len(result['pii_detected'])} PII items")
        print(f"Created {len(result['tokens'])} tokens")
        
        # Detokenize text
        detokenized = await service.detokenize_text(result['tokenized_text'], user_id="test_user")
        
        print("\nDetokenized text:")
        print(detokenized)
        
        # Get stats
        stats = await service.get_stats()
        print(f"\nTokenization stats: {stats}")
        
    finally:
        await service.close()


if __name__ == "__main__":
    asyncio.run(main())
