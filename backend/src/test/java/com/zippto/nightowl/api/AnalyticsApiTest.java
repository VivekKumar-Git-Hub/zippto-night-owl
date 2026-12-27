package com.zippto.nightowl.api;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.options;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;

@SpringBootTest(properties = "zippto.frontend-origin=https://zippto-night-owl-n9b4.vercel.app")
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

    @Test
    void corsAllowsProductionAndLocalOriginsForApiRequests() throws Exception {
        assertCorsPreflight("https://zippto-night-owl-n9b4.vercel.app", "GET");
        assertCorsPreflight("https://zippto-night-owl-n9b4.vercel.app", "POST");
        assertCorsPreflight("http://localhost:5173", "GET");

        mockMvc.perform(options("/api/dashboard/overview")
                .header("Origin", "https://other.vercel.app")
                .header("Access-Control-Request-Method", "GET"))
            .andExpect(status().isForbidden());
    }

    private void assertCorsPreflight(String origin, String method) throws Exception {
        mockMvc.perform(options("/api/dashboard/overview")
                .header("Origin", origin)
                .header("Access-Control-Request-Method", method)
                .header("Access-Control-Request-Headers", "content-type,accept"))
            .andExpect(status().isOk())
            .andExpect(header().string("Access-Control-Allow-Origin", origin))
            .andExpect(header().string(
                "Access-Control-Allow-Methods",
                org.hamcrest.Matchers.allOf(
                    org.hamcrest.Matchers.containsString("GET"),
                    org.hamcrest.Matchers.containsString("POST"),
                    org.hamcrest.Matchers.containsString("OPTIONS")
                )
            ))
            .andExpect(header().string(
                "Access-Control-Allow-Headers",
                org.hamcrest.Matchers.allOf(
                    org.hamcrest.Matchers.containsString("content-type"),
                    org.hamcrest.Matchers.containsString("accept")
                )
            ));
    }
}
