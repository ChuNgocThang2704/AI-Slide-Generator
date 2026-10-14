package com.backend.subscriptionservice.billing.service;

import com.backend.subscriptionservice.billing.domain.*;
import com.backend.subscriptionservice.billing.dto.BillingInvoiceIssueCommand;
import com.backend.subscriptionservice.billing.dto.BillingInvoiceResponse;
import com.backend.subscriptionservice.billing.dto.BillingPaymentRecordCommand;
import com.backend.subscriptionservice.billing.dto.BillingReceiptResponse;
import com.backend.subscriptionservice.billing.exception.BillingConflictException;
import com.backend.subscriptionservice.billing.repository.BillingInvoiceRepository;
import com.backend.subscriptionservice.billing.repository.BillingReceiptRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.lang.reflect.Proxy;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

class BillingDocumentServiceTest {

    private final Map<UUID, BillingInvoice> invoices = new HashMap<>();
    private final Map<Long, BillingInvoice> invoicesByOrderCode = new HashMap<>();
    private final Map<UUID, BillingReceipt> receipts = new HashMap<>();
    private final Map<String, BillingReceipt> receiptsByTransaction = new HashMap<>();

    private BillingDocumentService service;

    @BeforeEach
    void setUp() {
        invoices.clear();
        invoicesByOrderCode.clear();
        receipts.clear();
        receiptsByTransaction.clear();

        AtomicInteger invoiceSequence = new AtomicInteger();
        AtomicInteger receiptSequence = new AtomicInteger();
        BillingDocumentNumberGenerator numberGenerator = new BillingDocumentNumberGenerator() {
            @Override
            public String nextInvoiceNumber() {
                return "INV-20261014-%03d".formatted(invoiceSequence.incrementAndGet());
            }

            @Override
            public String nextReceiptNumber() {
                return "RCT-20261014-%03d".formatted(receiptSequence.incrementAndGet());
            }
        };
        service = new BillingDocumentService(
                invoiceRepository(),
                receiptRepository(),
                numberGenerator
        );
    }

    @Test
    void issuesInvoiceFromPriceSnapshot() {
        BillingInvoiceResponse result = service.issueInvoice(issueCommand(9001L));

        assertThat(result.invoiceNumber()).isEqualTo("INV-20261014-001");
        assertThat(result.status()).isEqualTo(BillingInvoiceStatus.OPEN);
        assertThat(result.totalAmount()).isEqualByComparingTo("190000.00");
        assertThat(invoices).hasSize(1);
    }

    @Test
    void repeatsInvoiceIssueIdempotentlyForSameOrderCode() {
        BillingInvoiceIssueCommand command = issueCommand(9001L);
        BillingInvoiceResponse first = service.issueInvoice(command);
        BillingInvoiceResponse second = service.issueInvoice(command);

        assertThat(second.id()).isEqualTo(first.id());
        assertThat(invoices).hasSize(1);
    }

    @Test
    void recordsPaymentAndIssuesReceipt() {
        BillingInvoiceResponse issued = service.issueInvoice(issueCommand(9001L));
        BillingPaymentRecordCommand command = new BillingPaymentRecordCommand(
                issued.id(),
                "payos-tx-001",
                Instant.parse("2026-10-14T12:01:00Z")
        );

        BillingReceiptResponse result = service.recordPayment(command);

        assertThat(invoices.get(issued.id()).getStatus()).isEqualTo(BillingInvoiceStatus.PAID);
        assertThat(result.receiptNumber()).isEqualTo("RCT-20261014-001");
        assertThat(result.providerTransactionId()).isEqualTo("payos-tx-001");
        assertThat(receipts).hasSize(1);
    }

    @Test
    void returnsExistingReceiptWhenProviderRetriesCallback() {
        BillingInvoiceResponse issued = service.issueInvoice(issueCommand(9001L));
        BillingPaymentRecordCommand command = new BillingPaymentRecordCommand(
                issued.id(),
                "payos-tx-001",
                Instant.parse("2026-10-14T12:01:00Z")
        );

        BillingReceiptResponse first = service.recordPayment(command);
        BillingReceiptResponse second = service.recordPayment(command);

        assertThat(second.id()).isEqualTo(first.id());
        assertThat(receipts).hasSize(1);
    }

    @Test
    void rejectsProviderTransactionUsedByAnotherInvoice() {
        BillingInvoiceResponse firstInvoice = service.issueInvoice(issueCommand(9001L));
        service.recordPayment(new BillingPaymentRecordCommand(
                firstInvoice.id(),
                "provider-tx-duplicate",
                Instant.parse("2026-10-14T12:01:00Z")
        ));

        BillingInvoiceResponse secondInvoice = service.issueInvoice(issueCommand(9002L));
        BillingPaymentRecordCommand conflictingCommand = new BillingPaymentRecordCommand(
                secondInvoice.id(),
                "provider-tx-duplicate",
                Instant.parse("2026-10-14T12:02:00Z")
        );

        assertThatThrownBy(() -> service.recordPayment(conflictingCommand))
                .isInstanceOf(BillingConflictException.class)
                .hasMessage("Provider transaction is already assigned to another invoice");
    }

    private BillingInvoiceRepository invoiceRepository() {
        return (BillingInvoiceRepository) Proxy.newProxyInstance(
                BillingInvoiceRepository.class.getClassLoader(),
                new Class<?>[]{BillingInvoiceRepository.class},
                (proxy, method, args) -> switch (method.getName()) {
                    case "findById" -> Optional.ofNullable(invoices.get((UUID) args[0]));
                    case "findByOrderCode" -> Optional.ofNullable(invoicesByOrderCode.get((Long) args[0]));
                    case "findByProviderTransactionId" -> invoices.values().stream()
                            .filter(invoice -> Objects.equals(invoice.getProviderTransactionId(), args[0]))
                            .findFirst();
                    case "existsByInvoiceNumber" -> invoices.values().stream()
                            .anyMatch(invoice -> Objects.equals(invoice.getInvoiceNumber(), args[0]));
                    case "findByUserIdOrderByIssuedAtDesc" -> invoices.values().stream()
                            .filter(invoice -> invoice.getUserId().equals(args[0]))
                            .sorted(Comparator.comparing(BillingInvoice::getIssuedAt).reversed())
                            .toList();
                    case "save" -> saveInvoice((BillingInvoice) args[0]);
                    default -> throw new UnsupportedOperationException(method.getName());
                }
        );
    }

    private BillingInvoice saveInvoice(BillingInvoice invoice) {
        if (invoice.getId() == null) {
            invoice.setId(UUID.randomUUID());
        }
        invoices.put(invoice.getId(), invoice);
        if (invoice.getOrderCode() != null) {
            invoicesByOrderCode.put(invoice.getOrderCode(), invoice);
        }
        return invoice;
    }

    private BillingReceiptRepository receiptRepository() {
        return (BillingReceiptRepository) Proxy.newProxyInstance(
                BillingReceiptRepository.class.getClassLoader(),
                new Class<?>[]{BillingReceiptRepository.class},
                (proxy, method, args) -> switch (method.getName()) {
                    case "findById" -> Optional.ofNullable(receipts.get((UUID) args[0]));
                    case "findByInvoiceId" -> receipts.values().stream()
                            .filter(receipt -> receipt.getInvoiceId().equals(args[0]))
                            .findFirst();
                    case "findByProviderTransactionId" -> Optional.ofNullable(
                            receiptsByTransaction.get((String) args[0])
                    );
                    case "existsByReceiptNumber" -> receipts.values().stream()
                            .anyMatch(receipt -> Objects.equals(receipt.getReceiptNumber(), args[0]));
                    case "findByUserIdOrderByIssuedAtDesc" -> receipts.values().stream()
                            .filter(receipt -> receipt.getUserId().equals(args[0]))
                            .sorted(Comparator.comparing(BillingReceipt::getIssuedAt).reversed())
                            .toList();
                    case "save" -> saveReceipt((BillingReceipt) args[0]);
                    default -> throw new UnsupportedOperationException(method.getName());
                }
        );
    }

    private BillingReceipt saveReceipt(BillingReceipt receipt) {
        if (receipt.getId() == null) {
            setReceiptId(receipt, UUID.randomUUID());
        }
        receipts.put(receipt.getId(), receipt);
        receiptsByTransaction.put(receipt.getProviderTransactionId(), receipt);
        return receipt;
    }

    private void setReceiptId(BillingReceipt receipt, UUID id) {
        try {
            var field = BillingReceipt.class.getDeclaredField("id");
            field.setAccessible(true);
            field.set(receipt, id);
        } catch (ReflectiveOperationException exception) {
            throw new IllegalStateException("Cannot assign test receipt id", exception);
        }
    }

    private BillingInvoiceIssueCommand issueCommand(Long orderCode) {
        Instant periodStart = Instant.parse("2026-10-14T00:00:00Z");
        return new BillingInvoiceIssueCommand(
                UUID.fromString("00000000-0000-0000-0000-000000000001"),
                UUID.randomUUID(),
                UUID.randomUUID(),
                "PRO",
                "Pro Monthly",
                BillingDocumentType.AUTOMATIC_RENEWAL,
                new BigDecimal("200000"),
                new BigDecimal("10000"),
                BigDecimal.ZERO,
                "vnd",
                "payos",
                orderCode,
                periodStart,
                Instant.parse("2026-11-14T00:00:00Z"),
                periodStart,
                periodStart.plusSeconds(3600)
        );
    }
}
