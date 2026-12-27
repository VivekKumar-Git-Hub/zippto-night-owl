package com.zippto.nightowl.service;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.math.BigDecimal;
import java.sql.Date;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

class PostgresDashboardRepositoryTest {
    private static final LocalDate LAUNCH_DATE = LocalDate.of(2026, 9, 28);
    private JdbcTemplate jdbcTemplate;
    private PostgresDashboardRepository repository;

    @BeforeEach
    void setUp() {
        DriverManagerDataSource dataSource = new DriverManagerDataSource(
            "jdbc:h2:mem:" + UUID.randomUUID() + ";MODE=PostgreSQL;DB_CLOSE_DELAY=-1",
            "sa",
            ""
        );
        jdbcTemplate = new JdbcTemplate(dataSource);
        jdbcTemplate.execute("CREATE SCHEMA analytics");
        jdbcTemplate.execute("""
            CREATE TABLE analytics.dataset_runs (
                dataset_fingerprint VARCHAR(64) PRIMARY KEY
            )
            """);
        jdbcTemplate.execute("""
            CREATE TABLE analytics.dim_customers (
                customer_id VARCHAR(40) PRIMARY KEY,
                city VARCHAR(40) NOT NULL
            )
            """);
        jdbcTemplate.execute("""
            CREATE TABLE analytics.dim_experiment_assignment (
                customer_id VARCHAR(40) PRIMARY KEY,
                experiment_group VARCHAR(40) NOT NULL
            )
            """);
        jdbcTemplate.execute("""
            CREATE TABLE analytics.clean_orders_delivered (
                order_id VARCHAR(40) PRIMARY KEY,
                customer_id VARCHAR(40) NOT NULL,
                city VARCHAR(40) NOT NULL,
                order_date DATE NOT NULL,
                order_hour SMALLINT NOT NULL,
                is_night BOOLEAN NOT NULL,
                gmv NUMERIC(14, 2) NOT NULL,
                discount NUMERIC(14, 2) NOT NULL,
                refund_gmv NUMERIC(14, 2) NOT NULL,
                net_revenue NUMERIC(14, 2) NOT NULL,
                rider_cost NUMERIC(10, 2) NOT NULL,
                packaging_cost NUMERIC(10, 2) NOT NULL,
                variable_contribution NUMERIC(14, 2) NOT NULL,
                delivered_minutes NUMERIC(8, 2) NOT NULL,
                promised_minutes INTEGER NOT NULL
            )
            """);
        jdbcTemplate.execute("""
            CREATE TABLE analytics.clean_store_nights (
                city VARCHAR(40) NOT NULL,
                night_date DATE NOT NULL,
                fixed_store_cost NUMERIC(14, 2) NOT NULL
            )
            """);
        jdbcTemplate.update(
            "INSERT INTO analytics.dataset_runs VALUES (?)", "test-fingerprint"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_customers VALUES (?, ?)",
            "treatment-customer", "Hyderabad"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_customers VALUES (?, ?)",
            "control-customer", "Hyderabad"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_customers VALUES (?, ?)",
            "prelaunch-customer", "Hyderabad"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_experiment_assignment VALUES (?, ?)",
            "treatment-customer", "free_delivery"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_experiment_assignment VALUES (?, ?)",
            "control-customer", "control"
        );
        jdbcTemplate.update(
            "INSERT INTO analytics.dim_experiment_assignment VALUES (?, ?)",
            "prelaunch-customer", "free_delivery"
        );
        insertOrder("treatment-1", "treatment-customer", LAUNCH_DATE, 0,
            true, "100.00", "20.00", "6.00", 8);
        insertOrder("treatment-2", "treatment-customer", LAUNCH_DATE, 2,
            true, "120.00", "22.00", "6.00", 8);
        insertOrder("control-1", "control-customer", LAUNCH_DATE, 12,
            false, "80.00", "18.00", "7.00", 9);
        insertOrder("control-2", "control-customer", LAUNCH_DATE.plusWeeks(1), 1,
            true, "90.00", "19.00", "7.00", 9);
        insertOrder("prelaunch-1", "prelaunch-customer", LAUNCH_DATE.minusDays(1), 2,
            true, "110.00", "21.00", "6.00", 8);
        jdbcTemplate.update("""
            INSERT INTO analytics.clean_store_nights (city, night_date, fixed_store_cost)
            VALUES (?, ?, ?)
            """, "Hyderabad", Date.valueOf(LAUNCH_DATE), new BigDecimal("50.00"));
        repository = new PostgresDashboardRepository(jdbcTemplate, new ObjectMapper());
    }

    @Test
    void filtersDailyRowsAndPreservesDashboardAggregateShape() {
        List<ObjectNode> rows = repository.filteredRows(
            "Hyderabad", 1, "00-03 night", "free_delivery"
        );

        assertEquals(1, rows.size());
        assertEquals("00-03 night", rows.get(0).path("hour_band").asText());
        assertEquals(2, rows.get(0).path("delivered_orders").asInt());
        assertEquals(2, rows.get(0).path("night_orders").asInt());
        assertEquals(220.0, rows.get(0).path("gmv_inr").asDouble());
        assertEquals(2, rows.get(0).path("on_time_orders").asInt());
        assertEquals(4, repository.filteredRows(null, null, null, null).stream()
            .mapToInt(row -> row.path("delivered_orders").asInt()).sum());
    }

    @Test
    void computesHourlyRowsRepeatCohortsAndStoreCostsFromDatabase() {
        var hourlyRows = repository.filteredHourlyRows(
            "Hyderabad", 1, "00-03 night", "free_delivery"
        );
        var repeat = repository.nightRepeat("Hyderabad", 1, "free_delivery");

        assertEquals(2, hourlyRows.size());
        assertEquals(1, repeat.customers());
        assertEquals(1, repeat.repeatCustomers());
        assertEquals(50.0, repository.fixedStoreCost("Hyderabad", 1));
        assertEquals(2, repository.assignedCounts("Hyderabad").get("free_delivery"));
    }

    @Test
    void postgresAnalyticsServiceUsesDatabaseFilteredRows() {
        AnalyticsDataService service = new AnalyticsDataService(
            new ObjectMapper(),
            new ClassPathResource("analytics/dashboard_data.json"),
            repository,
            "postgres"
        );
        Map<String, Object> overview = service.overview(
            "Hyderabad", 1, "00-03 night", "free_delivery"
        );
        Map<String, Object> portfolioOverview = service.overview(
            "Hyderabad", 1, "00-03 night", null
        );
        Map<String, Object> weeklyImpact = service.weeklyImpact(
            "Hyderabad", 1, "00-03 night", null
        );

        assertEquals(2, ((Number) overview.get("deliveredOrders")).intValue());
        assertEquals(21.0, ((Number) overview.get("nightContributionPerOrderInr")).doubleValue());
        assertEquals(-4.0,
            ((Number) portfolioOverview.get("nightContributionPerOrderInr")).doubleValue());
        assertEquals(1, ((List<?>) weeklyImpact.get("rows")).size());
        JsonNode point = new ObjectMapper().valueToTree(
            ((List<?>) weeklyImpact.get("rows")).get(0)
        );
        assertEquals(1.0, point.path("free_delivery_night_orders_per_user").asDouble());
    }

    @Test
    void requiresAnIngestedDatasetBeforeServingPostgresAnalytics() {
        repository.requireLoadedDataset();
        jdbcTemplate.update("DELETE FROM analytics.dataset_runs");

        assertThrows(IllegalStateException.class, repository::requireLoadedDataset);
    }

    private void insertOrder(
        String orderId,
        String customerId,
        LocalDate orderDate,
        int hour,
        boolean night,
        String gmv,
        String variableContribution,
        String deliveredMinutes,
        int promisedMinutes
    ) {
        jdbcTemplate.update("""
            INSERT INTO analytics.clean_orders_delivered (
                order_id, customer_id, city, order_date, order_hour, is_night, gmv,
                discount, refund_gmv, net_revenue, rider_cost, packaging_cost,
                variable_contribution, delivered_minutes, promised_minutes
            ) VALUES (?, ?, 'Hyderabad', ?, ?, ?, ?, 0, 0, 0, 0, 0, ?, ?, ?)
            """,
            orderId,
            customerId,
            Date.valueOf(orderDate),
            hour,
            night,
            new BigDecimal(gmv),
            new BigDecimal(variableContribution),
            new BigDecimal(deliveredMinutes),
            promisedMinutes
        );
    }
}
