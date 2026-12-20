package com.autosre.controlplane.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record CreateIncidentRequest(
        @NotBlank(message = "repo_url is required")
        @Size(max = 512)
        String repoUrl,

        @Size(max = 255)
        String branch,

        @NotBlank(message = "exception_type is required")
        @Size(max = 255)
        String exceptionType,

        @NotBlank(message = "raw_stack_trace is required")
        String rawStackTrace
) {
    public String resolvedBranch() {
        return (branch == null || branch.isBlank()) ? "main" : branch.trim();
    }
}
