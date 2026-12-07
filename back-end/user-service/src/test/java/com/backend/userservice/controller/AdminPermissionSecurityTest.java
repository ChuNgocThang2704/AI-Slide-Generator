package com.backend.userservice.controller;

import com.backend.userservice.configuration.SecurityConfig;
import com.backend.userservice.service.AvatarService;
import com.backend.userservice.service.PermissionService;
import com.backend.userservice.service.RoleService;
import com.backend.userservice.service.UserService;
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
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.delete;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Các API quản trị của user-service được bảo vệ bằng quyền hạn trong JWT:
 * USER_MANAGE cho thành viên, ROLE_MANAGE cho vai trò và quyền hạn. Chỉ có ROLE_ADMIN mà thiếu quyền thì bị 403.
 */
@WebMvcTest
@ContextConfiguration(classes = {UserController.class, RoleController.class, PermissionController.class, SecurityConfig.class})
@TestPropertySource(properties = "jwt.signerKey=test-signer-key-test-signer-key-test-signer-key-0123456789")
class AdminPermissionSecurityTest {

    @Autowired MockMvc mockMvc;

    @MockBean UserService userService;
    @MockBean AvatarService avatarService;
    @MockBean RoleService roleService;
    @MockBean PermissionService permissionService;

    @Test
    void listingMembersNeedsUserManage() throws Exception {
        mockMvc.perform(get("/users").with(jwt().authorities(new SimpleGrantedAuthority("USER_MANAGE"))))
                .andExpect(status().isOk());
        mockMvc.perform(get("/users").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_ADMIN"))))
                .andExpect(status().isForbidden());
        mockMvc.perform(get("/users").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isForbidden());
    }

    @Test
    void deletingAMemberNeedsUserManage() throws Exception {
        String path = "/users/" + UUID.randomUUID();
        mockMvc.perform(delete(path).with(jwt().authorities(new SimpleGrantedAuthority("USER_MANAGE"))))
                .andExpect(status().isOk());
        mockMvc.perform(delete(path).with(jwt().authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isForbidden());
    }

    @Test
    void anOwnerReadsTheirOwnAccountWithoutUserManage() throws Exception {
        UUID me = UUID.randomUUID();
        mockMvc.perform(get("/users/" + me).with(jwt().jwt(token -> token.subject(me.toString()))
                        .authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isOk());
        mockMvc.perform(get("/users/" + UUID.randomUUID()).with(jwt().jwt(token -> token.subject(me.toString()))
                        .authorities(new SimpleGrantedAuthority("ROLE_USER"))))
                .andExpect(status().isForbidden());
    }

    @Test
    void rolesAndPermissionsNeedRoleManage() throws Exception {
        for (String path : new String[] {"/roles", "/permissions"}) {
            mockMvc.perform(get(path).with(jwt().authorities(new SimpleGrantedAuthority("ROLE_MANAGE"))))
                    .andExpect(status().isOk());
            mockMvc.perform(get(path).with(jwt().authorities(new SimpleGrantedAuthority("USER_MANAGE"))))
                    .andExpect(status().isForbidden());
        }
    }
}
