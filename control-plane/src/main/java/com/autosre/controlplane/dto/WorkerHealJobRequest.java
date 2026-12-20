package com.autosre.controlplane.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.UUID;

public record WorkerHealJobRequest(
        @JsonProperty("incident_id")
        UUID incidentId,

        @JsonProperty("repo_url")
        String repoUrl,

        @JsonProperty("branch")
        String branch,

        @JsonProperty("exception_type")
        String exceptionType,

        @JsonProperty("raw_stack_trace")
        String rawStackTrace
) {}
