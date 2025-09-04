package com.quantum.kyc.controller;

import com.quantum.kyc.dto.KycRequest;
import com.quantum.kyc.dto.KycResponse;
import com.quantum.kyc.dto.KycStatusResponse;
import com.quantum.kyc.service.KycService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.UUID;

/**
 * KYC Controller
 * REST API endpoints for KYC operations
 */
@RestController
@RequestMapping("/api/v1/kyc")
@RequiredArgsConstructor
@Slf4j
@Tag(name = "KYC", description = "Know Your Customer verification API")
public class KycController {

    private final KycService kycService;

    @PostMapping
    @Operation(summary = "Initiate KYC verification", description = "Start KYC process for a customer")
    public ResponseEntity<KycResponse> initiateKyc(
            @Valid @RequestBody KycRequest request,
            @RequestHeader(value = "X-User-ID", required = false) String userId,
            @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey) {
        
        try {
            log.info("Initiating KYC for customer: {}", request.getCustomerId());
            
            KycResponse response = kycService.initiateKyc(request, userId, idempotencyKey);
            
            log.info("KYC initiated successfully with ID: {}", response.getKycId());
            return ResponseEntity.status(HttpStatus.CREATED).body(response);
            
        } catch (Exception e) {
            log.error("Failed to initiate KYC for customer: {}", request.getCustomerId(), e);
            throw e;
        }
    }

    @GetMapping("/{kycId}")
    @Operation(summary = "Get KYC status", description = "Retrieve KYC verification status")
    public ResponseEntity<KycStatusResponse> getKycStatus(
            @Parameter(description = "KYC ID") @PathVariable UUID kycId) {
        
        try {
            log.debug("Retrieving KYC status for ID: {}", kycId);
            
            KycStatusResponse response = kycService.getKycStatus(kycId);
            
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to retrieve KYC status for ID: {}", kycId, e);
            throw e;
        }
    }

    @PutMapping("/{kycId}/verify")
    @Operation(summary = "Verify KYC documents", description = "Process and verify submitted KYC documents")
    public ResponseEntity<KycResponse> verifyKyc(
            @Parameter(description = "KYC ID") @PathVariable UUID kycId,
            @RequestHeader(value = "X-User-ID", required = false) String userId) {
        
        try {
            log.info("Verifying KYC documents for ID: {}", kycId);
            
            KycResponse response = kycService.verifyKyc(kycId, userId);
            
            log.info("KYC verification completed for ID: {}", kycId);
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to verify KYC for ID: {}", kycId, e);
            throw e;
        }
    }

    @PutMapping("/{kycId}/approve")
    @Operation(summary = "Approve KYC", description = "Approve KYC verification")
    public ResponseEntity<KycResponse> approveKyc(
            @Parameter(description = "KYC ID") @PathVariable UUID kycId,
            @RequestHeader(value = "X-User-ID", required = false) String userId,
            @RequestParam(required = false) String remarks) {
        
        try {
            log.info("Approving KYC for ID: {}", kycId);
            
            KycResponse response = kycService.approveKyc(kycId, userId, remarks);
            
            log.info("KYC approved for ID: {}", kycId);
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to approve KYC for ID: {}", kycId, e);
            throw e;
        }
    }

    @PutMapping("/{kycId}/reject")
    @Operation(summary = "Reject KYC", description = "Reject KYC verification")
    public ResponseEntity<KycResponse> rejectKyc(
            @Parameter(description = "KYC ID") @PathVariable UUID kycId,
            @RequestHeader(value = "X-User-ID", required = false) String userId,
            @RequestParam String reason) {
        
        try {
            log.info("Rejecting KYC for ID: {}", kycId);
            
            KycResponse response = kycService.rejectKyc(kycId, userId, reason);
            
            log.info("KYC rejected for ID: {}", kycId);
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to reject KYC for ID: {}", kycId, e);
            throw e;
        }
    }

    @GetMapping
    @Operation(summary = "List KYC records", description = "Get paginated list of KYC records")
    public ResponseEntity<Page<KycStatusResponse>> listKycRecords(
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String customerId,
            Pageable pageable) {
        
        try {
            log.debug("Listing KYC records with status: {}, customerId: {}", status, customerId);
            
            Page<KycStatusResponse> response = kycService.listKycRecords(status, customerId, pageable);
            
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to list KYC records", e);
            throw e;
        }
    }

    @GetMapping("/customer/{customerId}")
    @Operation(summary = "Get customer KYC history", description = "Retrieve KYC history for a specific customer")
    public ResponseEntity<Page<KycStatusResponse>> getCustomerKycHistory(
            @Parameter(description = "Customer ID") @PathVariable String customerId,
            Pageable pageable) {
        
        try {
            log.debug("Retrieving KYC history for customer: {}", customerId);
            
            Page<KycStatusResponse> response = kycService.getCustomerKycHistory(customerId, pageable);
            
            return ResponseEntity.ok(response);
            
        } catch (Exception e) {
            log.error("Failed to retrieve KYC history for customer: {}", customerId, e);
            throw e;
        }
    }

    @GetMapping("/stats")
    @Operation(summary = "Get KYC statistics", description = "Retrieve KYC processing statistics")
    public ResponseEntity<?> getKycStats() {
        
        try {
            log.debug("Retrieving KYC statistics");
            
            var stats = kycService.getKycStatistics();
            
            return ResponseEntity.ok(stats);
            
        } catch (Exception e) {
            log.error("Failed to retrieve KYC statistics", e);
            throw e;
        }
    }
}
