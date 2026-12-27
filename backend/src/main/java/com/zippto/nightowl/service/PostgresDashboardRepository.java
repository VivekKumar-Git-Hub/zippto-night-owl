package com.zippto.nightowl.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.sql.Date;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class PostgresDashboardRepository {
    private static final LocalDate LAUNCH_DATE = LocalDate.of(2026, 9, 28);

    private final JdbcTemplate jdbcTemplate;
    private final ObjectMapper objectMapper;

    public PostgresDashboardRepository(
        JdbcTemplate jdbcTemplate,
        ObjectMapper objectMapper
    ) {
        this.jdbcTemplate = jdbcTemplate;
        this.objectMapper = objectMapper;
    }

    public void requireLoadedDataset() {
        Integer runs = jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM analytics.dataset_runs", Integer.class
        );
        if (runs == null || runs == 0) {
            throw new IllegalStateException(
                "PostgreSQL analytics is enabled, but no dataset has been ingested."
            );
        }
        Integer orders = jdbcTemplate.queryForObject(
            "SELECT COUNT(*) FROM analytics.clean_orders_delivered", Integer.class
        );
        if (orders == null || orders == 0) {
            throw new IllegalStateException(
                "The PostgreSQL dataset run contains no delivered orders."
            );
        }
    }

    public List<ObjectNode> filteredRows(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<Object> parameters = new ArrayList<>();
        StringBuilder sql = new StringBuilder("""
            SELECT o.order_date, o.city,
                CASE
                    WHEN o.order_hour BETWEEN 0 AND 3 THEN '00-03 night'
                    WHEN o.order_hour BETWEEN 4 AND 5 THEN '04-05 early'
                    WHEN o.order_hour BETWEEN 6 AND 21 THEN '06-21 day'
                    ELSE '22-23 late'
                END AS hour_band,
                COALESCE(a.experiment_group, 'unassigned') AS experiment_group,
                COUNT(*) AS delivered_orders,
                SUM(CASE WHEN o.is_night THEN 1 ELSE 0 END) AS night_orders,
                SUM(o.gmv) AS gmv_inr,
                SUM(o.discount) AS discounts_inr,
                SUM(o.refund_gmv) AS refund_gmv_inr,
                SUM(o.net_revenue) AS net_revenue_inr,
                SUM(o.rider_cost) AS rider_cost_inr,
                SUM(o.packaging_cost) AS packaging_cost_inr,
                SUM(o.variable_contribution) AS variable_contribution_inr,
                SUM(CASE WHEN o.delivered_minutes <= o.promised_minutes THEN 1 ELSE 0 END)
                    AS on_time_orders
            FROM analytics.clean_orders_delivered o
            LEFT JOIN analytics.dim_experiment_assignment a
                ON a.customer_id = o.customer_id
            WHERE 1 = 1
            """);
        appendFilters(sql, parameters, city, week, hourBand, experimentGroup);
        sql.append("""
            GROUP BY 1, 2, 3, 4
            ORDER BY 1, 2, 3, 4
            """);
        return jdbcTemplate.query(
            sql.toString(), this::mapDailyRow, parameters.toArray()
        );
    }

    public List<ObjectNode> filteredHourlyRows(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<Object> parameters = new ArrayList<>();
        StringBuilder sql = new StringBuilder("""
            SELECT o.order_date, o.city, o.order_hour,
                COALESCE(a.experiment_group, 'unassigned') AS experiment_group,
                COUNT(*) AS delivered_orders,
                SUM(o.variable_contribution) AS variable_contribution_inr,
                SUM(o.rider_cost) AS rider_cost_inr,
                SUM(o.packaging_cost) AS packaging_cost_inr
            FROM analytics.clean_orders_delivered o
            LEFT JOIN analytics.dim_experiment_assignment a
                ON a.customer_id = o.customer_id
            WHERE 1 = 1
            """);
        appendFilters(sql, parameters, city, week, hourBand, experimentGroup);
        sql.append("""
            GROUP BY 1, 2, 3, 4
            ORDER BY 1, 2, 3, 4
            """);
        return jdbcTemplate.query(
            sql.toString(), this::mapHourlyRow, parameters.toArray()
        );
    }

    public double fixedStoreCost(String city, Integer week) {
        List<Object> parameters = new ArrayList<>();
        StringBuilder sql = new StringBuilder("""
            SELECT COALESCE(SUM(fixed_store_cost), 0)
            FROM analytics.clean_store_nights
            WHERE 1 = 1
            """);
        appendCityAndWeek(sql, parameters, "city", "night_date", city, week);
        Double total = jdbcTemplate.queryForObject(
            sql.toString(), Double.class, parameters.toArray()
        );
        return total == null ? 0 : total;
    }

    public NightRepeatSummary nightRepeat(
        String city, Integer week, String experimentGroup
    ) {
        List<Object> parameters = new ArrayList<>();
        StringBuilder sql = new StringBuilder("""
            SELECT COUNT(*) AS night_customers,
                COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers
            FROM (
                SELECT o.customer_id, COUNT(*) AS night_orders
                FROM analytics.clean_orders_delivered o
                LEFT JOIN analytics.dim_experiment_assignment a
                    ON a.customer_id = o.customer_id
                WHERE o.is_night
            """);
        appendFilters(sql, parameters, city, week, "00-03 night", experimentGroup);
        sql.append("""
                GROUP BY o.customer_id
            ) customer_night_orders
            """);
        return jdbcTemplate.queryForObject(sql.toString(), (result, rowNumber) ->
            new NightRepeatSummary(
                result.getLong("night_customers"),
                result.getLong("repeat_customers")
            ), parameters.toArray());
    }

    public Map<String, Long> assignedCounts(String city) {
        String sql = """
            SELECT a.experiment_group, COUNT(*) AS assigned_users
            FROM analytics.dim_experiment_assignment a
            JOIN analytics.dim_customers c ON c.customer_id = a.customer_id
            """ + (city == null ? "" : "WHERE c.city = ? ")
            + "GROUP BY a.experiment_group";
        Map<String, Long> counts = new TreeMap<>();
        List<Map<String, Object>> rows = city == null
            ? jdbcTemplate.queryForList(sql)
            : jdbcTemplate.queryForList(sql, city);
        for (Map<String, Object> row : rows) {
            counts.put(
                (String) row.get("experiment_group"),
                ((Number) row.get("assigned_users")).longValue()
            );
        }
        return counts;
    }

    private void appendFilters(
        StringBuilder sql,
        List<Object> parameters,
        String city,
        Integer week,
        String hourBand,
        String experimentGroup
    ) {
        appendCityAndWeek(sql, parameters, "o.city", "o.order_date", city, week);
        if (hourBand != null) {
            int[] range = hourRange(hourBand);
            sql.append(" AND o.order_hour BETWEEN ? AND ?");
            parameters.add(range[0]);
            parameters.add(range[1]);
        }
        if (experimentGroup != null) {
            sql.append(" AND a.experiment_group = ?");
            parameters.add(experimentGroup);
        }
    }

    private static void appendCityAndWeek(
        StringBuilder sql,
        List<Object> parameters,
        String cityColumn,
        String dateColumn,
        String city,
        Integer week
    ) {
        LocalDate launchWeekStart = LAUNCH_DATE;
        if (city != null) {
            sql.append(" AND ").append(cityColumn).append(" = ?");
            parameters.add(city);
        }
        if (week != null) {
            launchWeekStart = LAUNCH_DATE.plusWeeks(week - 1L);
            sql.append(" AND ").append(dateColumn).append(" >= ? AND ")
                .append(dateColumn).append(" < ?");
            parameters.add(Date.valueOf(launchWeekStart));
            parameters.add(Date.valueOf(launchWeekStart.plusWeeks(1)));
        } else {
            sql.append(" AND ").append(dateColumn).append(" >= ?");
            parameters.add(Date.valueOf(launchWeekStart));
        }
    }

    private static int[] hourRange(String hourBand) {
        return switch (hourBand) {
            case "00-03 night" -> new int[] {0, 3};
            case "04-05 early" -> new int[] {4, 5};
            case "06-21 day" -> new int[] {6, 21};
            case "22-23 late" -> new int[] {22, 23};
            default -> throw new IllegalArgumentException("Unsupported hour band.");
        };
    }

    private ObjectNode mapDailyRow(ResultSet result, int rowNumber) throws SQLException {
        ObjectNode row = objectMapper.createObjectNode();
        LocalDate date = result.getDate("order_date").toLocalDate();
        row.put("order_date", date.toString());
        row.put("city", result.getString("city"));
        row.put("hour_band", result.getString("hour_band"));
        row.put("experiment_group", result.getString("experiment_group"));
        row.put("week_since_launch", (int) ChronoUnit.DAYS.between(LAUNCH_DATE, date) / 7 + 1);
        row.put("delivered_orders", result.getLong("delivered_orders"));
        row.put("night_orders", result.getLong("night_orders"));
        putNumber(row, result, "gmv_inr");
        putNumber(row, result, "discounts_inr");
        putNumber(row, result, "refund_gmv_inr");
        putNumber(row, result, "net_revenue_inr");
        putNumber(row, result, "rider_cost_inr");
        putNumber(row, result, "packaging_cost_inr");
        putNumber(row, result, "variable_contribution_inr");
        row.put("on_time_orders", result.getLong("on_time_orders"));
        return row;
    }

    private ObjectNode mapHourlyRow(ResultSet result, int rowNumber) throws SQLException {
        ObjectNode row = objectMapper.createObjectNode();
        LocalDate date = result.getDate("order_date").toLocalDate();
        row.put("order_hour", result.getInt("order_hour"));
        row.put("city", result.getString("city"));
        row.put("week_since_launch", (int) ChronoUnit.DAYS.between(LAUNCH_DATE, date) / 7 + 1);
        row.put("experiment_group", result.getString("experiment_group"));
        row.put("delivered_orders", result.getLong("delivered_orders"));
        putNumber(row, result, "variable_contribution_inr");
        putNumber(row, result, "rider_cost_inr");
        putNumber(row, result, "packaging_cost_inr");
        return row;
    }

    private static void putNumber(ObjectNode row, ResultSet result, String field)
        throws SQLException {
        var value = result.getBigDecimal(field);
        row.put(field, value == null ? 0 : value.doubleValue());
    }

    public record NightRepeatSummary(long customers, long repeatCustomers) {}
}
