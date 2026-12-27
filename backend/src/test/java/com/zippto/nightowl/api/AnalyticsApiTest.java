package com.zippto.nightowl.api;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest
@AutoConfigureMockMvc
class AnalyticsApiTest {
    @Autowired
    private MockMvc mockMvc;

    @Test
    void healthSeparatesApplicationAndDatabaseState() throws Exception {
        mockMvc.perform(get("/api/health"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.application").value("available"))
            .andExpect(jsonPath("$.database").value("connected"));
    }

    @Test
    void overviewReturnsGeneratedMetricsAndRejectsUnknownCity() throws Exception {
        mockMvc.perform(get("/api/dashboard/overview"))
            .andExpect(status().isOk())
            .andExpect(jsonPath("$.deliveredOrders").isNumber())
            .andExpect(jsonPath("$.nightContributionPerOrderInr").isNumber());

        mockMvc.perform(get("/api/dashboard/overview").param("city", "Not A City"))
            .andExpect(status().isBadRequest())
            .andExpect(jsonPath("$.error").value("invalid_request"));
    }

    @Test
    void askDataRejectsBlankPrompt() throws Exception {
        mockMvc.perform(post("/api/ask-data")
                .contentType(MediaType.APPLICATION_JSON)
                .content("{\"question\":\" \"}"))
            .andExpect(status().isBadRequest());
    }
}
