package com.autosre.controlplane.controller;

import static org.mockito.Mockito.verifyNoInteractions;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;

@WebMvcTest(controllers=ConsoleController.class, properties="CONSOLE_KEY=test-reader")
class ConsoleControllerTest {
    @Autowired MockMvc mvc;
    @MockitoBean JdbcTemplate db;

    @Test void rejectsMissingAndInvalidKeyBeforeQuerying() throws Exception {
        mvc.perform(get("/api/v1/console")).andExpect(status().isUnauthorized());
        mvc.perform(get("/api/v1/console").header("X-Key","invalid"))
            .andExpect(status().isUnauthorized());
        verifyNoInteractions(db);
    }

    @Test void authorizedResponsesAreNotCached() throws Exception {
        mvc.perform(get("/api/v1/console").header("X-Key","test-reader"))
            .andExpect(status().isOk())
            .andExpect(header().string("Cache-Control", "no-store"))
            .andExpect(jsonPath("$").isArray());
    }
}
