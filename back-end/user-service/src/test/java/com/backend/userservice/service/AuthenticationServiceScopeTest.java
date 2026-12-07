package com.backend.userservice.service;

import com.backend.userservice.entity.PermissionEntity;
import com.backend.userservice.entity.RoleEntity;
import com.backend.userservice.entity.UserEntity;
import org.junit.jupiter.api.Test;

import java.util.Set;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;

/** Claim scope của JWT mang vai trò (ROLE_...) và quyền hạn của vai trò, để các service kiểm hasAuthority. */
class AuthenticationServiceScopeTest {

    @Test
    void adminScopeCarriesRoleAndItsPermissions() {
        RoleEntity admin = UserFixtures.role("ADMIN");
        admin.setPermissions(Set.of(permission("USER_MANAGE"), permission("STATISTIC_VIEW"),
                permission("ROLE_MANAGE"), permission("PACKAGE_MANAGE")));
        UserEntity user = UserFixtures.user(UUID.randomUUID(), "admin@x.com", admin);

        assertEquals("ROLE_ADMIN PACKAGE_MANAGE ROLE_MANAGE STATISTIC_VIEW USER_MANAGE",
                AuthenticationService.buildScope(user));
    }

    @Test
    void userScopeHasOnlyTheRoleWhenTheRoleHasNoPermissions() {
        UserEntity user = UserFixtures.user(UUID.randomUUID(), "me@x.com", UserFixtures.role("USER"));

        assertEquals("ROLE_USER", AuthenticationService.buildScope(user));
    }

    @Test
    void noRoleGivesAnEmptyScope() {
        UserEntity user = UserFixtures.user(UUID.randomUUID(), "me@x.com");

        assertEquals("", AuthenticationService.buildScope(user));
    }

    private static PermissionEntity permission(String name) {
        return PermissionEntity.builder().name(name).description(name).build();
    }
}
