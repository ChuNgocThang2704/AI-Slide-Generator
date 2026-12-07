package com.backend.subscriptionservice.controller;

import com.backend.subscriptionservice.configuration.SecurityConfig;
import com.backend.subscriptionservice.service.SubscriptionPackageService;
import com.backend.subscriptionservice.service.UserSubscriptionService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.util.UUID;

import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Quản lý gói dịch vụ cần quyền PACKAGE_MANAGE trong JWT; chỉ có ROLE_ADMIN mà thiếu quyền thì bị 403. */
@WebMvcTest
@ContextConfiguration(classes = {AdminSubscriptionController.class, UserSubscriptionController.class, SecurityConfig.class})
@TestPropertySource(properties = "jwt.signerKey=test-signer-key-test-signer-key-test-signer-key-0123456789")
class PackageManagePermissionTest {

    @Autowired MockMvc mockMvc;

    @MockBean SubscriptionPackageService packageService;
    @MockBean UserSubscriptionService subscriptionService;

    @Test
    void deletingAPackageNeedsPackageManage() throws Exception {
        String path = "/admin/packages/" + UUID.randomUUID();
        mockMvc.perform(delete(path).with(jwt().authorities(new SimpleGrantedAuthority("PACKAGE_MANAGE"))))
                .andExpect(status().isOk());
        mockMvc.perform(delete(path).with(jwt().authorities(new SimpleGrantedAuthority("ROLE_ADMIN"))))
                .andExpect(status().isForbidden());
    }

    @Test
    void readingMembersPackageCodesNeedsPackageManage() throws Exception {
        mockMvc.perform(post("/users/admin/package-codes").contentType(MediaType.APPLICATION_JSON).content("[]")
                        .with(jwt().authorities(new SimpleGrantedAuthority("PACKAGE_MANAGE"))))
                .andExpect(status().isOk());
        mockMvc.perform(post("/users/admin/package-codes").contentType(MediaType.APPLICATION_JSON).content("[]")
                        .with(jwt().authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isForbidden());
    }
}
