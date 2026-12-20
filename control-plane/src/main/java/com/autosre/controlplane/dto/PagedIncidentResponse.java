package com.autosre.controlplane.dto;

import java.util.List;

public record PagedIncidentResponse(
        List<IncidentResponse> content,
        int page,
        int size,
        long totalElements,
        int totalPages
) {}
