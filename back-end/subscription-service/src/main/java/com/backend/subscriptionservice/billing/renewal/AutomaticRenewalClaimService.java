package com.backend.subscriptionservice.billing.renewal;

import com.backend.subscriptionservice.billing.domain.AutoRenewalAgreement;
import com.backend.subscriptionservice.billing.domain.AutoRenewalStatus;
import com.backend.subscriptionservice.billing.repository.AutoRenewalAgreementRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class AutomaticRenewalClaimService {

    private static final List<AutoRenewalStatus> CLAIMABLE_STATUSES = List.of(
            AutoRenewalStatus.ACTIVE,
            AutoRenewalStatus.RETRY_SCHEDULED
    );

    private final AutoRenewalAgreementRepository agreementRepository;

    @Transactional(readOnly = true)
    public List<UUID> findDueAgreementIds(Instant now, int batchSize) {
        return agreementRepository.findDueAgreementIds(
                CLAIMABLE_STATUSES,
                now,
                PageRequest.of(0, Math.max(1, batchSize))
        );
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public Optional<AutoRenewalAgreement> claim(UUID agreementId, Instant now) {
        int claimed = agreementRepository.claimDueAgreement(
                agreementId,
                now,
                AutoRenewalStatus.PROCESSING,
                CLAIMABLE_STATUSES
        );
        return claimed == 1 ? agreementRepository.findById(agreementId) : Optional.empty();
    }
}
