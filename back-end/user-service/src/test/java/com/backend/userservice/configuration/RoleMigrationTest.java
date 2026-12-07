package com.backend.userservice.configuration;

import org.h2.jdbcx.JdbcDataSource;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** Chạy migration trên H2 (chế độ PostgreSQL) với các dạng dữ liệu vai trò cũ có thể gặp. */
class RoleMigrationTest {

    private JdbcTemplate jdbc;
    private RoleMigration migration;

    private final UUID freeUser = UUID.randomUUID();
    private final UUID twoPlans = UUID.randomUUID();
    private final UUID promotedAdmin = UUID.randomUUID();
    private final UUID seededAdmin = UUID.randomUUID();
    private final UUID noRole = UUID.randomUUID();
    private final UUID alreadyUser = UUID.randomUUID();

    @BeforeEach
    void setUp() {
        JdbcDataSource dataSource = new JdbcDataSource();
        dataSource.setURL("jdbc:h2:mem:" + UUID.randomUUID() + ";MODE=PostgreSQL;DB_CLOSE_DELAY=-1");
        jdbc = new JdbcTemplate(dataSource);
        migration = new RoleMigration(jdbc);

        jdbc.execute("CREATE TABLE users (id UUID PRIMARY KEY)");
        jdbc.execute("CREATE TABLE roles (name VARCHAR(50) PRIMARY KEY, is_active BOOLEAN)");
        jdbc.execute("CREATE TABLE permissions (name VARCHAR(50) PRIMARY KEY, is_active BOOLEAN)");
        jdbc.execute("CREATE TABLE user_roles (user_id UUID REFERENCES users(id), "
                + "role_name VARCHAR(50) REFERENCES roles(name), PRIMARY KEY (user_id, role_name))");
        jdbc.execute("CREATE TABLE role_permission (role_name VARCHAR(50) REFERENCES roles(name), "
                + "permission_name VARCHAR(50) REFERENCES permissions(name), PRIMARY KEY (role_name, permission_name))");

        for (String role : List.of("ADMIN", "USER", "USER_FREE", "USER_PRO", "USER_ULTRA")) {
            jdbc.update("INSERT INTO roles VALUES (?, true)", role);
        }
        for (String permission : List.of("USER_MANAGE", "EXPORT_PDF", "VIEW_HISTORY")) {
            jdbc.update("INSERT INTO permissions VALUES (?, true)", permission);
        }
        jdbc.update("INSERT INTO role_permission VALUES ('ADMIN', 'USER_MANAGE')");
        jdbc.update("INSERT INTO role_permission VALUES ('ADMIN', 'EXPORT_PDF')");
        jdbc.update("INSERT INTO role_permission VALUES ('USER_FREE', 'VIEW_HISTORY')");

        for (UUID id : List.of(freeUser, twoPlans, promotedAdmin, seededAdmin, noRole, alreadyUser)) {
            jdbc.update("INSERT INTO users VALUES (?)", id);
        }
        assign(freeUser, "USER_FREE");
        assign(twoPlans, "USER_FREE");
        assign(twoPlans, "USER_PRO");
        assign(promotedAdmin, "ADMIN");
        assign(promotedAdmin, "USER_ULTRA");
        assign(seededAdmin, "ADMIN");
        assign(alreadyUser, "USER");
    }

    @Test
    void everyAccountEndsWithExactlyOneOfUserOrAdmin() {
        migration.migrate();

        Map<UUID, Set<String>> expected = new TreeMap<>();
        expected.put(freeUser, Set.of("USER"));
        expected.put(twoPlans, Set.of("USER"));
        expected.put(promotedAdmin, Set.of("ADMIN"));
        expected.put(seededAdmin, Set.of("ADMIN"));
        expected.put(noRole, Set.of("USER"));
        expected.put(alreadyUser, Set.of("USER"));
        assertEquals(expected, rolesByUser());
    }

    @Test
    void legacyRolesAndPermissionsAreDisabledAndUnlinked() {
        migration.migrate();

        assertFalse(active("roles", "USER_FREE"));
        assertFalse(active("roles", "USER_PRO"));
        assertFalse(active("roles", "USER_ULTRA"));
        assertTrue(active("roles", "ADMIN"));
        assertTrue(active("roles", "USER"));
        assertFalse(active("permissions", "EXPORT_PDF"));
        assertFalse(active("permissions", "VIEW_HISTORY"));
        assertTrue(active("permissions", "USER_MANAGE"));
        assertEquals(List.of("ADMIN:USER_MANAGE"), jdbc.queryForList(
                "SELECT role_name || ':' || permission_name FROM role_permission", String.class));
    }

    @Test
    void runningTwiceGivesTheSameResult() {
        migration.migrate();
        Map<UUID, Set<String>> afterFirstRun = rolesByUser();

        migration.migrate();

        assertEquals(afterFirstRun, rolesByUser());
    }

    private void assign(UUID userId, String role) {
        jdbc.update("INSERT INTO user_roles VALUES (?, ?)", userId, role);
    }

    private Map<UUID, Set<String>> rolesByUser() {
        Map<UUID, Set<String>> result = new TreeMap<>();
        jdbc.query("SELECT user_id, role_name FROM user_roles", rs -> {
            result.computeIfAbsent(rs.getObject("user_id", UUID.class), id -> new TreeSet<>())
                    .add(rs.getString("role_name"));
        });
        return result;
    }

    private boolean active(String table, String name) {
        return Boolean.TRUE.equals(jdbc.queryForObject(
                "SELECT is_active FROM " + table + " WHERE name = ?", Boolean.class, name));
    }
}
