package com.backend.userservice.dto.request;

import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@NoArgsConstructor
public class UserSearchRequest {
    private int page = 0;
    private int size = 10;
    private String search;
    private Integer status;
    private String role;
}
