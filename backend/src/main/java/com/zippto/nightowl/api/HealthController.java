package com.zippto.nightowl.api;

import java.time.Instant;
import java.util.Map;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HealthController {
    private final JdbcTemplate jdbcTemplate;

    public HealthController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @GetMapping("/api/health")
    public Map<String, Object> health() {
        boolean databaseConnected;
        try {
            databaseConnected = Integer.valueOf(1).equals(
                jdbcTemplate.queryForObject("SELECT 1", Integer.class)
            );
        } catch (org.springframework.dao.DataAccessException exception) {
            databaseConnected = false;
        }
        return Map.of(
            "application", "available",
            "database", databaseConnected ? "connected" : "unavailable",
            "databaseConnected", databaseConnected,
            "checkedAt", Instant.now().toString()
        );
    }
}
