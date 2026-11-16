package com.backend.userservice.service;

import com.backend.userservice.entity.RoleEntity;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.entity.UserProfileEntity;

import java.util.HashSet;
import java.util.Set;
import java.util.UUID;

/** Dựng nhanh entity cho các bài test của user-service. */
final class UserFixtures {

    private UserFixtures() {
    }

    static RoleEntity role(String name) {
        return RoleEntity.builder().name(name).description(name).build();
    }

    static UserEntity user(UUID id, String email, RoleEntity... roles) {
        UserEntity user = UserEntity.builder()
                .id(id)
                .email(email)
                .username(email.substring(0, email.indexOf('@')))
                .password("encoded")
                .passwordSet(true)
                .status(2)
                .emailVerified(true)
                .roles(new HashSet<>(Set.of(roles)))
                .build();
        user.setProfile(UserProfileEntity.builder().fullName("Người Dùng").build());
        return user;
    }
}
