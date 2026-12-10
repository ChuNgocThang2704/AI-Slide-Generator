package com.backend.statisticservice.controller;

import com.backend.statisticservice.config.SecurityConfig;
import com.backend.statisticservice.service.StatisticExportService;
import com.backend.statisticservice.service.StatisticService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Thống kê quản trị cần quyền STATISTIC_VIEW; thống kê cá nhân (/dashboard/me) chỉ cần đăng nhập. */
@WebMvcTest
@ContextConfiguration(classes = {StatisticController.class, SecurityConfig.class})
@TestPropertySource(properties = "jwt.signerKey=test-signer-key-test-signer-key-test-signer-key-0123456789")
class StatisticViewPermissionTest {

    @Autowired MockMvc mockMvc;

    @MockBean StatisticService statisticService;
    @MockBean StatisticExportService statisticExportService;

    @Test
    void adminDashboardNeedsStatisticView() throws Exception {
        mockMvc.perform(get("/dashboard/users").with(jwt().authorities(new SimpleGrantedAuthority("STATISTIC_VIEW"))))
                .andExpect(status().isOk());
        mockMvc.perform(get("/dashboard/users").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_ADMIN"))))
                .andExpect(status().isForbidden());
    }

    @Test
    void personalDashboardOnlyNeedsALogin() throws Exception {
        mockMvc.perform(get("/dashboard/me").with(jwt().jwt(token -> token.subject(UUID.randomUUID().toString()))
                        .authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isOk());
    }
}
