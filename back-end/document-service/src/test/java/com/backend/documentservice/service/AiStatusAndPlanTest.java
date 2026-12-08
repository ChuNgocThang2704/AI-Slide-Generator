package com.backend.documentservice.service;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** Tên gói gửi ai-service và trạng thái task trả giao diện chỉ có một cách gọi cho mỗi giá trị. */
class AiStatusAndPlanTest {

    @Test
    void planRolesMapToAiPlanNames() {
        assertEquals("free", AiService.resolveAiPlan("USER_FREE"));
        assertEquals("pro", AiService.resolveAiPlan("USER_PRO"));
        assertEquals("ultra", AiService.resolveAiPlan("USER_ULTRA"));
    }

    @Test
    void rolesWithoutPlanCountAsFree() {
        assertEquals("free", AiService.resolveAiPlan(null));
        assertEquals("free", AiService.resolveAiPlan(""));
        assertEquals("free", AiService.resolveAiPlan("USER"));
        assertEquals("free", AiService.resolveAiPlan("ADMIN"));
    }

    @Test
    void aiErrorIsReportedAsFailed() {
        assertEquals("failed", ProjectService.progressStatus("error"));
        assertEquals("completed", ProjectService.progressStatus("completed"));
        assertEquals("processing", ProjectService.progressStatus("processing"));
        assertEquals("pending", ProjectService.progressStatus("pending"));
        assertEquals("cancelled", ProjectService.progressStatus("cancelled"));
    }
}
