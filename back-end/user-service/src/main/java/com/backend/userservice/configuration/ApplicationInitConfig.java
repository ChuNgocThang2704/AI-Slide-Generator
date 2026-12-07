package com.backend.userservice.configuration;

import com.backend.userservice.constant.PermissionEnum;
import com.backend.userservice.constant.RoleEnum;
import com.backend.userservice.entity.PermissionEntity;
import com.backend.userservice.entity.RoleEntity;
import com.backend.userservice.entity.UserEntity;
import com.backend.userservice.entity.UserProfileEntity;
import com.backend.userservice.repository.PermissionRepository;
import com.backend.userservice.repository.RoleRepository;
import com.backend.userservice.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.experimental.NonFinal;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.HashSet;
import java.util.Set;

@Configuration
@RequiredArgsConstructor
@Slf4j
public class ApplicationInitConfig {

    private final PasswordEncoder passwordEncoder;
    private final PermissionRepository permissionRepository;
    private final RoleMigration roleMigration;
    @NonFinal
    static final String ADMIN_USER_NAME = "admin";

    @NonFinal
    static final String ADMIN_PASSWORD = "admin123";

    @Bean
    ApplicationRunner applicationRunner(UserRepository userRepository, RoleRepository roleRepository){
        log.info("Start initializing application... ");
        return args -> {
            // 1. Quyền hạn: bốn quyền quản trị, đều cấp cho vai trò ADMIN.
            Set<PermissionEntity> adminPermissions = new HashSet<>();
            for (PermissionEnum permission : PermissionEnum.values()) {
                adminPermissions.add(createPermissionIfNotExist(permission.name(), permission.getDescription()));
            }

            // 2. Hai vai trò: ADMIN (quản trị) và USER (người dùng). Gói cước không còn là vai trò.
            RoleEntity adminRole = roleRepository.findByName(RoleEnum.ADMIN.name()).orElseGet(() ->
                    RoleEntity.builder()
                            .name(RoleEnum.ADMIN.name())
                            .description("Quản trị viên hệ thống")
                            .build());
            adminRole.setPermissions(adminPermissions);
            adminRole = roleRepository.save(adminRole);

            roleRepository.findByName(RoleEnum.USER.name()).orElseGet(() ->
                    roleRepository.save(RoleEntity.builder()
                            .name(RoleEnum.USER.name())
                            .description("Người dùng")
                            .permissions(new HashSet<>())
                            .build()));

            roleMigration.migrate();

            // 3. Khởi tạo tài khoản Admin mẫu
            String adminEmail = "admin@aislide.com";
            if (userRepository.findByEmail(adminEmail).isEmpty()) {
                UserEntity admin = UserEntity.builder()
                        .email(adminEmail)
                        .username(ADMIN_USER_NAME)
                        .password(passwordEncoder.encode(ADMIN_PASSWORD))
                        .emailVerified(true)
                        .roles(Set.of(adminRole))
                        .build();

                admin.setProfile(UserProfileEntity.builder()
                        .fullName("System Administrator")
                        .build());

                userRepository.save(admin);
                log.warn(">>> ADMIN ACCOUNT CREATED: admin@aislide.com / admin123");
            }

            log.info("System data initialization completed successfully.");
        };
    }

    private PermissionEntity createPermissionIfNotExist(String name, String desc) {
        return permissionRepository.findById(name)
                .orElseGet(() -> permissionRepository.save(
                        PermissionEntity.builder().name(name).description(desc).build()
                ));
    }
}
