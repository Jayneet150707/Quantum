package com.quantum.testing;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.github.tomakehurst.wiremock.WireMockServer;
import com.github.tomakehurst.wiremock.client.WireMock;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureWebMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.junit.jupiter.SpringExtension;
import org.testcontainers.containers.KafkaContainer;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import java.time.Duration;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * Comprehensive Testing Framework for Java Services
 * Provides base test configuration with TestContainers and WireMock
 */
@ExtendWith(SpringExtension.class)
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@AutoConfigureWebMvc
@ActiveProfiles("test")
@Testcontainers
public abstract class TestFramework {

    @LocalServerPort
    protected int port;

    @Autowired
    protected TestRestTemplate restTemplate;

    @Autowired
    protected ObjectMapper objectMapper;

    // TestContainers
    @Container
    static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:15-alpine")
            .withDatabaseName("quantum_test")
            .withUsername("test_user")
            .withPassword("test_password")
            .withStartupTimeout(Duration.ofMinutes(2));

    @Container
    static KafkaContainer kafka = new KafkaContainer(DockerImageName.parse("confluentinc/cp-kafka:7.4.0"))
            .withStartupTimeout(Duration.ofMinutes(2));

    @Container
    static GenericContainer<?> redis = new GenericContainer<>("redis:7-alpine")
            .withExposedPorts(6379)
            .withStartupTimeout(Duration.ofMinutes(1));

    // WireMock for external service mocking
    protected WireMockServer wireMockServer;

    @DynamicPropertySource
    static void configureProperties(DynamicPropertyRegistry registry) {
        // Database configuration
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", postgres::getUsername);
        registry.add("spring.datasource.password", postgres::getPassword);
        registry.add("spring.datasource.driver-class-name", () -> "org.postgresql.Driver");

        // Kafka configuration
        registry.add("spring.kafka.bootstrap-servers", kafka::getBootstrapServers);
        registry.add("spring.kafka.consumer.bootstrap-servers", kafka::getBootstrapServers);
        registry.add("spring.kafka.producer.bootstrap-servers", kafka::getBootstrapServers);

        // Redis configuration
        registry.add("spring.data.redis.host", redis::getHost);
        registry.add("spring.data.redis.port", () -> redis.getMappedPort(6379).toString());

        // Test-specific configurations
        registry.add("spring.jpa.hibernate.ddl-auto", () -> "create-drop");
        registry.add("spring.flyway.enabled", () -> "false");
        registry.add("logging.level.com.quantum", () -> "DEBUG");
    }

    @BeforeEach
    void setUp() {
        // Start WireMock server
        wireMockServer = new WireMockServer(0);
        wireMockServer.start();
        WireMock.configureFor("localhost", wireMockServer.port());

        // Setup common mocks
        setupCommonMocks();
    }

    @AfterEach
    void tearDown() {
        if (wireMockServer != null && wireMockServer.isRunning()) {
            wireMockServer.stop();
        }
    }

    /**
     * Setup common mock responses for external services
     */
    protected void setupCommonMocks() {
        // Mock Agent Fabric responses
        WireMock.stubFor(WireMock.post(WireMock.urlPathEqualTo("/api/v1/agents/execute"))
                .willReturn(WireMock.aResponse()
                        .withStatus(200)
                        .withHeader("Content-Type", "application/json")
                        .withBody("""
                                {
                                    "session_id": "test-session-123",
                                    "status": "completed",
                                    "messages": [
                                        {
                                            "type": "AIMessage",
                                            "content": "Mock agent response",
                                            "timestamp": "2024-01-01T00:00:00Z"
                                        }
                                    ],
                                    "context": {},
                                    "tool_results": []
                                }
                                """)));

        // Mock Bureau service responses
        WireMock.stubFor(WireMock.get(WireMock.urlPathMatching("/api/v1/bureau/.*"))
                .willReturn(WireMock.aResponse()
                        .withStatus(200)
                        .withHeader("Content-Type", "application/json")
                        .withBody("""
                                {
                                    "customerId": "test-customer-123",
                                    "creditScore": 750,
                                    "reportDate": "2024-01-01T00:00:00Z",
                                    "bureauName": "CIBIL",
                                    "status": "SUCCESS"
                                }
                                """)));

        // Mock Vertex AI responses
        WireMock.stubFor(WireMock.post(WireMock.urlPathMatching("/v1/projects/.*/locations/.*/publishers/.*/models/.*:predict"))
                .willReturn(WireMock.aResponse()
                        .withStatus(200)
                        .withHeader("Content-Type", "application/json")
                        .withBody("""
                                {
                                    "predictions": [
                                        {
                                            "embeddings": {
                                                "values": [0.1, 0.2, 0.3]
                                            }
                                        }
                                    ]
                                }
                                """)));
    }

    /**
     * Test data factory methods
     */
    public static class TestDataFactory {

        public static Map<String, Object> createKycRequest() {
            Map<String, Object> request = new HashMap<>();
            request.put("customerId", "test-customer-" + UUID.randomUUID());
            request.put("documentType", "AADHAAR");
            request.put("documentNumber", "1234-5678-9012");

            Map<String, Object> personalInfo = new HashMap<>();
            personalInfo.put("firstName", "John");
            personalInfo.put("lastName", "Doe");
            personalInfo.put("dateOfBirth", "1990-01-01");

            Map<String, Object> address = new HashMap<>();
            address.put("street", "123 Test Street");
            address.put("city", "Test City");
            address.put("state", "Test State");
            address.put("zipCode", "12345");
            address.put("country", "India");

            personalInfo.put("address", address);
            request.put("personalInfo", personalInfo);

            return request;
        }

        public static Map<String, Object> createCreditRequest() {
            Map<String, Object> request = new HashMap<>();
            request.put("customerId", "test-customer-" + UUID.randomUUID());
            request.put("loanAmount", 100000);
            request.put("loanPurpose", "HOME_LOAN");

            Map<String, Object> income = new HashMap<>();
            income.put("monthly", 50000);
            income.put("source", "SALARY");
            income.put("verified", true);

            Map<String, Object> employment = new HashMap<>();
            employment.put("type", "FULL_TIME");
            employment.put("company", "Test Company");
            employment.put("experience", 5);

            request.put("income", income);
            request.put("employment", employment);

            return request;
        }

        public static Map<String, Object> createFraudCheckRequest() {
            Map<String, Object> request = new HashMap<>();
            request.put("transactionId", UUID.randomUUID().toString());
            request.put("customerId", "test-customer-" + UUID.randomUUID());
            request.put("amount", 10000);
            request.put("transactionType", "TRANSFER");

            Map<String, Object> deviceInfo = new HashMap<>();
            deviceInfo.put("deviceId", "test-device-123");
            deviceInfo.put("ipAddress", "192.168.1.1");
            deviceInfo.put("userAgent", "Test Browser");

            request.put("deviceInfo", deviceInfo);
            request.put("timestamp", "2024-01-01T00:00:00Z");

            return request;
        }
    }

    /**
     * Assertion utilities
     */
    public static class TestAssertions {

        public static void assertKycResponseValid(Map<String, Object> response) {
            assert response.containsKey("kycId");
            assert response.containsKey("status");
            assert response.containsKey("customerId");
        }

        public static void assertCreditResponseValid(Map<String, Object> response) {
            assert response.containsKey("customerId");
            assert response.containsKey("creditScore");
            assert response.containsKey("riskCategory");
        }

        public static void assertFraudResponseValid(Map<String, Object> response) {
            assert response.containsKey("transactionId");
            assert response.containsKey("fraudScore");
            assert response.containsKey("riskLevel");
        }

        public static void assertResponseSuccess(org.springframework.http.ResponseEntity<?> response) {
            assert response.getStatusCode().is2xxSuccessful();
            assert response.getBody() != null;
        }

        public static void assertResponseError(org.springframework.http.ResponseEntity<?> response, int expectedStatus) {
            assert response.getStatusCode().value() == expectedStatus;
        }
    }

    /**
     * Database test utilities
     */
    public static class DatabaseTestHelper {

        public static void cleanupTables(org.springframework.jdbc.core.JdbcTemplate jdbcTemplate, String... tables) {
            for (String table : tables) {
                jdbcTemplate.execute("TRUNCATE TABLE " + table + " CASCADE");
            }
        }

        public static void insertTestData(org.springframework.jdbc.core.JdbcTemplate jdbcTemplate, 
                                        String table, Map<String, Object> data) {
            StringBuilder columns = new StringBuilder();
            StringBuilder values = new StringBuilder();
            Object[] params = new Object[data.size()];
            
            int i = 0;
            for (Map.Entry<String, Object> entry : data.entrySet()) {
                if (i > 0) {
                    columns.append(", ");
                    values.append(", ");
                }
                columns.append(entry.getKey());
                values.append("?");
                params[i] = entry.getValue();
                i++;
            }

            String sql = String.format("INSERT INTO %s (%s) VALUES (%s)", 
                                     table, columns.toString(), values.toString());
            jdbcTemplate.update(sql, params);
        }

        public static int countRecords(org.springframework.jdbc.core.JdbcTemplate jdbcTemplate, 
                                     String table, String whereClause) {
            String sql = "SELECT COUNT(*) FROM " + table;
            if (whereClause != null && !whereClause.isEmpty()) {
                sql += " WHERE " + whereClause;
            }
            return jdbcTemplate.queryForObject(sql, Integer.class);
        }
    }

    /**
     * Performance testing utilities
     */
    public static class PerformanceTimer {
        private long startTime;
        private long endTime;

        public void start() {
            startTime = System.currentTimeMillis();
        }

        public void stop() {
            endTime = System.currentTimeMillis();
        }

        public long getDurationMs() {
            return endTime - startTime;
        }

        public double getDurationSeconds() {
            return (endTime - startTime) / 1000.0;
        }
    }

    /**
     * Kafka test utilities
     */
    public static class KafkaTestHelper {

        public static void sendMessage(org.springframework.kafka.core.KafkaTemplate<String, Object> kafkaTemplate,
                                     String topic, Object message) {
            kafkaTemplate.send(topic, message);
        }

        public static void verifyMessageReceived(String topic, Object expectedMessage, Duration timeout) {
            // Implementation would depend on specific Kafka test consumer setup
            // This is a placeholder for the actual verification logic
        }
    }

    /**
     * Get base URL for testing
     */
    protected String getBaseUrl() {
        return "http://localhost:" + port;
    }

    /**
     * Get WireMock base URL
     */
    protected String getWireMockUrl() {
        return "http://localhost:" + wireMockServer.port();
    }
}
