package com.backend.subscriptionservice.billing.service;

import com.backend.subscriptionservice.billing.domain.*;
import com.backend.subscriptionservice.billing.dto.*;
import com.backend.subscriptionservice.billing.exception.BillingConflictException;
import com.backend.subscriptionservice.billing.exception.BillingDocumentNotFoundException;
import com.backend.subscriptionservice.billing.repository.BillingInvoiceRepository;
import com.backend.subscriptionservice.billing.repository.BillingReceiptRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class BillingDocumentService {

    private static final int NUMBER_GENERATION_ATTEMPTS = 5;

    private final BillingInvoiceRepository invoiceRepository;
    private final BillingReceiptRepository receiptRepository;
    private final BillingDocumentNumberGenerator numberGenerator;

    @Transactional
    public BillingInvoiceResponse issueInvoice(BillingInvoiceIssueCommand command) {
        Objects.requireNonNull(command, "command must not be null");

        if (command.orderCode() != null) {
            return invoiceRepository.findByOrderCode(command.orderCode())
                    .map(existing -> mapIdempotentInvoice(existing, command))
                    .orElseGet(() -> createInvoice(command));
        }

        return createInvoice(command);
    }

    @Transactional
    public BillingReceiptResponse recordPayment(BillingPaymentRecordCommand command) {
        Objects.requireNonNull(command, "command must not be null");

        return receiptRepository.findByProviderTransactionId(command.providerTransactionId())
                .map(existing -> validateIdempotentReceipt(existing, command))
                .orElseGet(() -> recordNewPayment(command));
    }

    @Transactional(readOnly = true)
    public BillingInvoiceResponse getInvoice(UUID userId, UUID invoiceId) {
        return BillingDocumentMapper.toResponse(requireOwnedInvoice(userId, invoiceId));
    }

    @Transactional(readOnly = true)
    public List<BillingInvoiceResponse> getInvoices(UUID userId) {
        Objects.requireNonNull(userId, "userId must not be null");
        return invoiceRepository.findByUserIdOrderByIssuedAtDesc(userId).stream()
                .map(BillingDocumentMapper::toResponse)
                .toList();
    }

    @Transactional(readOnly = true)
    public BillingReceiptResponse getReceipt(UUID userId, UUID receiptId) {
        BillingReceipt receipt = receiptRepository.findById(receiptId)
                .filter(item -> item.getUserId().equals(userId))
                .orElseThrow(() -> new BillingDocumentNotFoundException("Receipt not found"));
        return BillingDocumentMapper.toResponse(receipt);
    }

    @Transactional(readOnly = true)
    public List<BillingReceiptResponse> getReceipts(UUID userId) {
        Objects.requireNonNull(userId, "userId must not be null");
        return receiptRepository.findByUserIdOrderByIssuedAtDesc(userId).stream()
                .map(BillingDocumentMapper::toResponse)
                .toList();
    }

    @Transactional
    public BillingInvoiceResponse voidInvoice(UUID invoiceId, Instant voidedAt, String reason) {
        BillingInvoice invoice = invoiceRepository.findById(invoiceId)
                .orElseThrow(() -> new BillingDocumentNotFoundException("Invoice not found"));
        invoice.voidInvoice(voidedAt, reason);
        return BillingDocumentMapper.toResponse(invoiceRepository.save(invoice));
    }

    @Transactional
    public BillingInvoiceResponse markUncollectible(UUID invoiceId, String reason) {
        BillingInvoice invoice = invoiceRepository.findById(invoiceId)
                .orElseThrow(() -> new BillingDocumentNotFoundException("Invoice not found"));
        invoice.markUncollectible(reason);
        return BillingDocumentMapper.toResponse(invoiceRepository.save(invoice));
    }

    private BillingInvoiceResponse createInvoice(BillingInvoiceIssueCommand command) {
        BillingInvoice invoice = BillingInvoice.builder()
                .invoiceNumber(nextUniqueInvoiceNumber())
                .userId(command.userId())
                .subscriptionId(command.subscriptionId())
                .packageId(command.packageId())
                .packageCode(command.packageCode())
                .packageName(command.packageName())
                .documentType(command.documentType())
                .status(BillingInvoiceStatus.DRAFT)
                .subtotal(command.subtotal())
                .discountAmount(command.discountAmount())
                .taxAmount(command.taxAmount())
                .currency(command.currency())
                .paymentProvider(command.paymentProvider())
                .orderCode(command.orderCode())
                .billingPeriodStart(command.billingPeriodStart())
                .billingPeriodEnd(command.billingPeriodEnd())
                .build();

        invoice.issue(command.issuedAt(), command.dueAt());
        return BillingDocumentMapper.toResponse(invoiceRepository.save(invoice));
    }

    private BillingReceiptResponse recordNewPayment(BillingPaymentRecordCommand command) {
        BillingInvoice invoice = invoiceRepository.findById(command.invoiceId())
                .orElseThrow(() -> new BillingDocumentNotFoundException("Invoice not found"));

        if (invoice.getStatus() == BillingInvoiceStatus.PAID) {
            if (!Objects.equals(invoice.getProviderTransactionId(), command.providerTransactionId())) {
                throw new BillingConflictException("Invoice was paid with a different provider transaction");
            }
            return receiptRepository.findByInvoiceId(invoice.getId())
                    .map(BillingDocumentMapper::toResponse)
                    .orElseGet(() -> issueReceipt(invoice, command.paidAt()));
        }

        invoice.markPaid(command.providerTransactionId(), command.paidAt());
        BillingInvoice savedInvoice = invoiceRepository.save(invoice);
        return issueReceipt(savedInvoice, command.paidAt());
    }

    private BillingReceiptResponse issueReceipt(BillingInvoice invoice, Instant paidAt) {
        BillingReceipt receipt = BillingReceipt.builder()
                .receiptNumber(nextUniqueReceiptNumber())
                .invoiceId(invoice.getId())
                .userId(invoice.getUserId())
                .subscriptionId(invoice.getSubscriptionId())
                .status(BillingReceiptStatus.ISSUED)
                .amount(invoice.getTotalAmount())
                .currency(invoice.getCurrency())
                .paymentProvider(invoice.getPaymentProvider())
                .providerTransactionId(invoice.getProviderTransactionId())
                .issuedAt(paidAt)
                .build();
        return BillingDocumentMapper.toResponse(receiptRepository.save(receipt));
    }

    private BillingInvoiceResponse mapIdempotentInvoice(
            BillingInvoice existing,
            BillingInvoiceIssueCommand command
    ) {
        boolean sameBusinessRequest = existing.getUserId().equals(command.userId())
                && existing.getSubscriptionId().equals(command.subscriptionId())
                && existing.getPackageId().equals(command.packageId())
                && existing.getCurrency().equals(command.currency())
                && existing.getPaymentProvider().equals(command.paymentProvider())
                && existing.getSubtotal().compareTo(command.subtotal()) == 0
                && existing.getDiscountAmount().compareTo(command.discountAmount()) == 0
                && existing.getTaxAmount().compareTo(command.taxAmount()) == 0;
        if (!sameBusinessRequest) {
            throw new BillingConflictException("Order code is already assigned to another invoice");
        }
        return BillingDocumentMapper.toResponse(existing);
    }

    private BillingReceiptResponse validateIdempotentReceipt(
            BillingReceipt existing,
            BillingPaymentRecordCommand command
    ) {
        if (!existing.getInvoiceId().equals(command.invoiceId())) {
            throw new BillingConflictException("Provider transaction is already assigned to another invoice");
        }
        return BillingDocumentMapper.toResponse(existing);
    }

    private BillingInvoice requireOwnedInvoice(UUID userId, UUID invoiceId) {
        Objects.requireNonNull(userId, "userId must not be null");
        Objects.requireNonNull(invoiceId, "invoiceId must not be null");
        return invoiceRepository.findById(invoiceId)
                .filter(invoice -> invoice.getUserId().equals(userId))
                .orElseThrow(() -> new BillingDocumentNotFoundException("Invoice not found"));
    }

    private String nextUniqueInvoiceNumber() {
        for (int attempt = 0; attempt < NUMBER_GENERATION_ATTEMPTS; attempt++) {
            String candidate = numberGenerator.nextInvoiceNumber();
            if (!invoiceRepository.existsByInvoiceNumber(candidate)) {
                return candidate;
            }
        }
        throw new BillingConflictException("Unable to allocate a unique invoice number");
    }

    private String nextUniqueReceiptNumber() {
        for (int attempt = 0; attempt < NUMBER_GENERATION_ATTEMPTS; attempt++) {
            String candidate = numberGenerator.nextReceiptNumber();
            if (!receiptRepository.existsByReceiptNumber(candidate)) {
                return candidate;
            }
        }
        throw new BillingConflictException("Unable to allocate a unique receipt number");
    }
}
