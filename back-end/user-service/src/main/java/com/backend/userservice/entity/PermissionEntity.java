package com.backend.userservice.entity;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import lombok.*;
import org.hibernate.annotations.SQLDelete;
import org.hibernate.annotations.Where;

import lombok.experimental.SuperBuilder;

@Getter
@Setter
@SuperBuilder
@NoArgsConstructor
@AllArgsConstructor
@Entity(name = "permissions")
@Where(clause = "is_active = true")
@SQLDelete(sql = "UPDATE permissions SET is_active = false WHERE name = ?")
public class PermissionEntity extends AbstractAuditingEntity<String>{
    @Id
    private String name;

    private String description;
}
