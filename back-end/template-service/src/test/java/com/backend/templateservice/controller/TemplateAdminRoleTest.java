package com.backend.templateservice.controller;

import com.backend.templateservice.configuration.SecurityConfig;
import com.backend.templateservice.service.CategoryService;
import com.backend.templateservice.service.TemplateService;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/** Mẫu dùng chung và danh mục chỉ quản trị viên được tạo, sửa, xóa; người dùng thường vẫn xem được danh mục. */
@WebMvcTest
@ContextConfiguration(classes = {TemplateController.class, CategoryController.class, SecurityConfig.class})
@TestPropertySource(properties = "jwt.signerKey=test-signer-key-test-signer-key-test-signer-key-0123456789")
class TemplateAdminRoleTest {

    @Autowired MockMvc mockMvc;

    @MockBean TemplateService templateService;
    @MockBean CategoryService categoryService;

    @Test
    void savingASharedTemplateNeedsAdmin() throws Exception {
        onlyAdmin(post("/save").contentType(MediaType.APPLICATION_JSON).content("{}"));
    }

    @Test
    void savingACategoryNeedsAdmin() throws Exception {
        onlyAdmin(post("/categories").contentType(MediaType.APPLICATION_JSON).content("{}"));
    }

    @Test
    void deletingCategoriesNeedsAdmin() throws Exception {
        onlyAdmin(delete("/categories").contentType(MediaType.APPLICATION_JSON).content("[]"));
    }

    @Test
    void anySignedInUserCanReadCategories() throws Exception {
        mockMvc.perform(get("/categories").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isOk());
    }

    private void onlyAdmin(MockHttpServletRequestBuilder request) throws Exception {
        mockMvc.perform(request.with(jwt().authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(request.with(jwt().authorities(new SimpleGrantedAuthority("ROLE_ADMIN"))))
                .andExpect(status().isOk());
    }
}
