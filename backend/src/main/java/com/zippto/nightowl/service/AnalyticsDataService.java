package com.zippto.nightowl.service;

import jakarta.annotation.PostConstruct;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.InputStream;
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.Resource;
import org.springframework.stereotype.Service;

@Service
public class AnalyticsDataService {
    private static final Set<String> CITIES =
        Set.of("Bengaluru", "Mumbai", "Gurugram", "Hyderabad");
    private static final Set<String> HOUR_BANDS =
        Set.of("00-03 night", "04-05 early", "06-21 day", "22-23 late");
    private static final Set<String> GROUPS = Set.of("free_delivery", "control");
    private static final LocalDate LAUNCH_DATE = LocalDate.of(2026, 9, 28);

    private final ObjectMapper objectMapper;
    private final Resource analyticsResource;
    private final PostgresDashboardRepository postgresDashboard;
    private final boolean postgresAnalytics;
    private volatile JsonNode bundle;

    public AnalyticsDataService(
        ObjectMapper objectMapper,
        @Value("${zippto.analytics-resource}") Resource analyticsResource,
        PostgresDashboardRepository postgresDashboard,
        @Value("${zippto.analytics-source:bundle}") String analyticsSource
    ) {
        this.objectMapper = objectMapper;
        this.analyticsResource = analyticsResource;
        this.postgresDashboard = postgresDashboard;
        this.postgresAnalytics = switch (analyticsSource.toLowerCase(Locale.ROOT)) {
            case "bundle" -> false;
            case "postgres" -> true;
            default -> throw new IllegalArgumentException(
                "zippto.analytics-source must be bundle or postgres."
            );
        };
    }

    @PostConstruct
    private void validateAnalyticsSource() {
        if (postgresAnalytics) {
            postgresDashboard.requireLoadedDataset();
        }
    }

    private JsonNode data() {
        JsonNode current = bundle;
        if (current != null) {
            return current;
        }
        synchronized (this) {
            if (bundle == null) {
                try (InputStream input = analyticsResource.getInputStream()) {
                    bundle = objectMapper.readTree(input);
                } catch (IOException exception) {
                    throw new IllegalStateException("Validated analytics bundle is unavailable.", exception);
                }
            }
            return bundle;
        }
    }

    private List<JsonNode> filteredRows(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        validateCity(city);
        validateHourBand(hourBand);
        validateGroup(experimentGroup);
        if (postgresAnalytics) {
            return new ArrayList<>(
                postgresDashboard.filteredRows(city, week, hourBand, experimentGroup)
            );
        }
        List<JsonNode> rows = new ArrayList<>();
        for (JsonNode row : data().path("daily_breakdown")) {
            if (city != null && !city.equals(row.path("city").asText())) continue;
            if (week != null && week != row.path("week_since_launch").asInt()) continue;
            if (hourBand != null && !hourBand.equals(row.path("hour_band").asText())) continue;
            if (experimentGroup != null
                && !experimentGroup.equals(row.path("experiment_group").asText())) continue;
            rows.add(row);
        }
        return rows;
    }

    private List<JsonNode> filteredHourlyRows(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        validateCity(city);
        validateHourBand(hourBand);
        validateGroup(experimentGroup);
        if (postgresAnalytics) {
            return new ArrayList<>(
                postgresDashboard.filteredHourlyRows(city, week, hourBand, experimentGroup)
            );
        }
        List<JsonNode> rows = new ArrayList<>();
        for (JsonNode row : data().path("hourly_breakdown")) {
            int hour = integer(row, "order_hour");
            if (city != null && !city.equals(row.path("city").asText())) continue;
            if (week != null && week != integer(row, "week_since_launch")) continue;
            if (experimentGroup != null
                && !experimentGroup.equals(row.path("experiment_group").asText())) continue;
            if (hourBand != null && !hourInBand(hour, hourBand)) continue;
            rows.add(row);
        }
        return rows;
    }

    private static boolean hourInBand(int hour, String band) {
        return switch (band) {
            case "00-03 night" -> hour >= 0 && hour <= 3;
            case "04-05 early" -> hour >= 4 && hour <= 5;
            case "06-21 day" -> hour >= 6 && hour <= 21;
            case "22-23 late" -> hour >= 22 && hour <= 23;
            default -> false;
        };
    }

    private static void validateCity(String city) {
        if (city != null && !CITIES.contains(city)) {
            throw new IllegalArgumentException("city must be one of the four normalized cities.");
        }
    }

    private static void validateHourBand(String hourBand) {
        if (hourBand != null && !HOUR_BANDS.contains(hourBand)) {
            throw new IllegalArgumentException("hourBand is not a supported IST hour band.");
        }
    }

    private static void validateGroup(String group) {
        if (group != null && !GROUPS.contains(group)) {
            throw new IllegalArgumentException("experimentGroup must be free_delivery or control.");
        }
    }

    private static double number(JsonNode node, String field) {
        return node.path(field).asDouble(0);
    }

    private static int integer(JsonNode node, String field) {
        return node.path(field).asInt(0);
    }

    private static boolean nightBand(JsonNode row) {
        return "00-03 night".equals(row.path("hour_band").asText());
    }

    private double fixedStoreCost(String city, Integer week, String hourBand, String group) {
        if (group != null || (hourBand != null && !hourBand.equals("00-03 night"))) return 0;
        if (postgresAnalytics) {
            return postgresDashboard.fixedStoreCost(city, week);
        }
        double sum = 0;
        for (JsonNode row : data().path("store_nights")) {
            if (city != null && !city.equals(row.path("city").asText())) continue;
            LocalDate date = LocalDate.parse(row.path("night_date").asText().substring(0, 10));
            int rowWeek = (int) ChronoUnit.DAYS.between(LAUNCH_DATE, date) / 7 + 1;
            if (week != null && week != rowWeek) continue;
            sum += number(row, "fixed_store_cost");
        }
        return sum;
    }

    private static Map<String, Object> filters(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        Map<String, Object> result = new LinkedHashMap<>();
        if (city != null) result.put("city", city);
        if (week != null) result.put("week", week);
        if (hourBand != null) result.put("hourBand", hourBand);
        if (experimentGroup != null) result.put("experimentGroup", experimentGroup);
        return result;
    }

    public Map<String, Object> overview(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredRows(city, week, hourBand, experimentGroup);
        double gmv = 0, discounts = 0, refunds = 0, netRevenue = 0;
        double riderCost = 0, packagingCost = 0, variableContribution = 0;
        double onTimeOrders = 0, nightOrders = 0, dayOrders = 0;
        double nightOnTimeOrders = 0, dayOnTimeOrders = 0;
        double nightGmv = 0, dayGmv = 0, nightDiscounts = 0, dayDiscounts = 0;
        double nightRefunds = 0, dayRefunds = 0, nightNetRevenue = 0, dayNetRevenue = 0;
        double nightRiderCost = 0, dayRiderCost = 0;
        double nightPackagingCost = 0, dayPackagingCost = 0;
        double nightVariableContribution = 0, dayVariableContribution = 0;
        for (JsonNode row : rows) {
            gmv += number(row, "gmv_inr");
            discounts += number(row, "discounts_inr");
            refunds += number(row, "refund_gmv_inr");
            netRevenue += number(row, "net_revenue_inr");
            riderCost += number(row, "rider_cost_inr");
            packagingCost += number(row, "packaging_cost_inr");
            variableContribution += number(row, "variable_contribution_inr");
            onTimeOrders += integer(row, "on_time_orders");
            if (nightBand(row)) {
                nightOrders += integer(row, "delivered_orders");
                nightOnTimeOrders += integer(row, "on_time_orders");
                nightGmv += number(row, "gmv_inr");
                nightDiscounts += number(row, "discounts_inr");
                nightRefunds += number(row, "refund_gmv_inr");
                nightNetRevenue += number(row, "net_revenue_inr");
                nightRiderCost += number(row, "rider_cost_inr");
                nightPackagingCost += number(row, "packaging_cost_inr");
                nightVariableContribution += number(row, "variable_contribution_inr");
            } else {
                dayOrders += integer(row, "delivered_orders");
                dayOnTimeOrders += integer(row, "on_time_orders");
                dayGmv += number(row, "gmv_inr");
                dayDiscounts += number(row, "discounts_inr");
                dayRefunds += number(row, "refund_gmv_inr");
                dayNetRevenue += number(row, "net_revenue_inr");
                dayRiderCost += number(row, "rider_cost_inr");
                dayPackagingCost += number(row, "packaging_cost_inr");
                dayVariableContribution += number(row, "variable_contribution_inr");
            }
        }
        int orders = (int) (nightOrders + dayOrders);
        double nightFixed = fixedStoreCost(city, week, hourBand, experimentGroup);
        double nightMargin = nightVariableContribution - nightFixed;
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("filters", filters(city, week, hourBand, experimentGroup));
        result.put("deliveredOrders", orders);
        result.put("nightOrders", (int) nightOrders);
        result.put("dayOrders", (int) dayOrders);
        result.put("nightAovInr", nightOrders == 0 ? 0 : nightGmv / nightOrders);
        result.put("dayAovInr", dayOrders == 0 ? 0 : dayGmv / dayOrders);
        result.put("nightOnTimePct",
            nightOrders == 0 ? 0 : nightOnTimeOrders * 100 / nightOrders);
        result.put("dayOnTimePct",
            dayOrders == 0 ? 0 : dayOnTimeOrders * 100 / dayOrders);
        result.put("nightRefundRatePct",
            nightGmv == 0 ? 0 : Math.abs(nightRefunds) * 100 / nightGmv);
        result.put("dayRefundRatePct",
            dayGmv == 0 ? 0 : Math.abs(dayRefunds) * 100 / dayGmv);
        result.put("nightGmvInr", nightGmv);
        result.put("dayGmvInr", dayGmv);
        result.put("nightDiscountsInr", nightDiscounts);
        result.put("dayDiscountsInr", dayDiscounts);
        result.put("nightRefundGmvInr", nightRefunds);
        result.put("dayRefundGmvInr", dayRefunds);
        result.put("nightNetRevenueInr", nightNetRevenue);
        result.put("dayNetRevenueInr", dayNetRevenue);
        result.put("nightRiderCostInr", nightRiderCost);
        result.put("dayRiderCostInr", dayRiderCost);
        result.put("nightPackagingCostInr", nightPackagingCost);
        result.put("dayPackagingCostInr", dayPackagingCost);
        result.put("nightVariableContributionInr", nightVariableContribution);
        result.put("dayVariableContributionInr", dayVariableContribution);
        result.put("gmvInr", gmv);
        result.put("discountsInr", discounts);
        result.put("refundGmvInr", refunds);
        result.put("netGmvInr", gmv + refunds);
        result.put("netRevenueInr", netRevenue);
        result.put("averageOrderValueInr", orders == 0 ? 0 : gmv / orders);
        result.put("nightOrderSharePct", orders == 0 ? 0 : nightOrders * 100 / orders);
        result.put("onTimePct", orders == 0 ? 0 : onTimeOrders * 100 / orders);
        result.put("refundRatePct", gmv == 0 ? 0 : Math.abs(refunds) * 100 / gmv);
        result.put("riderCostInr", riderCost);
        result.put("packagingCostInr", packagingCost);
        result.put("nightStoreCostInr", nightFixed);
        result.put("contributionMarginInr", variableContribution - nightFixed);
        result.put("contributionMarginPerOrderInr", orders == 0 ? 0 : (variableContribution - nightFixed) / orders);
        result.put("nightContributionMarginInr", nightMargin);
        result.put("nightContributionPerOrderInr", nightOrders == 0 ? 0 : nightMargin / nightOrders);
        result.put("dayContributionMarginInr", dayVariableContribution);
        result.put("dayContributionPerOrderInr",
            dayOrders == 0 ? 0 : dayVariableContribution / dayOrders);
        result.put("fixedCostNote", experimentGroup == null
            ? "Night-store fixed costs are included for selected city/week."
            : "Fixed store costs are shared operating costs; not arbitrarily assigned to an experiment arm.");
        return result;
    }

    public Map<String, Object> orders(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredRows(city, week, hourBand, experimentGroup);
        Map<String, Map<String, Object>> byDate = new TreeMap<>();
        for (JsonNode row : rows) {
            String date = row.path("order_date").asText();
            Map<String, Object> bucket = byDate.computeIfAbsent(date, ignored -> new LinkedHashMap<>());
            bucket.put("date", date);
            add(bucket, "orders", integer(row, "delivered_orders"));
            add(bucket, "nightOrders", integer(row, "night_orders"));
            add(bucket, "gmvInr", number(row, "gmv_inr"));
            add(bucket, "refundGmvInr", number(row, "refund_gmv_inr"));
            add(bucket, "variableContributionInr", number(row, "variable_contribution_inr"));
        }
        return Map.of("filters", filters(city, week, hourBand, experimentGroup),
            "rows", new ArrayList<>(byDate.values()));
    }

    public Map<String, Object> gmv(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredRows(city, week, hourBand, experimentGroup);
        Map<String, Map<String, Object>> byCity = new TreeMap<>();
        for (JsonNode row : rows) {
            String name = row.path("city").asText();
            Map<String, Object> bucket = byCity.computeIfAbsent(name, ignored -> new LinkedHashMap<>());
            bucket.put("city", name);
            add(bucket, "deliveredOrders", integer(row, "delivered_orders"));
            add(bucket, "gmvInr", number(row, "gmv_inr"));
            add(bucket, "refundGmvInr", number(row, "refund_gmv_inr"));
            add(bucket, "netGmvInr", number(row, "gmv_inr") + number(row, "refund_gmv_inr"));
        }
        return Map.of("filters", filters(city, week, hourBand, experimentGroup),
            "rows", new ArrayList<>(byCity.values()));
    }

    public Map<String, Object> margins(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredHourlyRows(city, week, hourBand, experimentGroup);
        Map<Integer, Map<String, Object>> byHour = new TreeMap<>();
        for (JsonNode row : rows) {
            int hour = integer(row, "order_hour");
            Map<String, Object> bucket = byHour.computeIfAbsent(hour, ignored -> new LinkedHashMap<>());
            bucket.put("hour", hour);
            add(bucket, "orders", integer(row, "delivered_orders"));
            add(bucket, "variableContributionInr", number(row, "variable_contribution_inr"));
            add(bucket, "riderCostInr", number(row, "rider_cost_inr"));
            add(bucket, "packagingCostInr", number(row, "packaging_cost_inr"));
        }
        for (Map<String, Object> value : byHour.values()) {
            double count = ((Number) value.get("orders")).doubleValue();
            double variable = ((Number) value.get("variableContributionInr")).doubleValue();
            value.put("contributionInr", variable);
            value.put("contributionPerOrderInr", count == 0 ? 0 : variable / count);
        }
        return Map.of("filters", filters(city, week, hourBand, experimentGroup),
            "rows", new ArrayList<>(byHour.values()),
            "note", "Hourly contribution is variable contribution; fixed store-night cost is not arbitrarily assigned to an hour.");
    }

    public Map<String, Object> retention(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        validateCity(city);
        validateHourBand(hourBand);
        validateGroup(experimentGroup);
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("filters", filters(city, week, hourBand, experimentGroup));
        result.put("definition",
            "Customers with 2+ delivered night orders / customers with 1+ night order in the selected cohort.");
        if (hourBand != null && !hourBand.equals("00-03 night")) {
            result.put("applicable", false);
            result.put("note", "Night repeat rate is not defined for a daytime-only hour filter.");
            return result;
        }
        if (postgresAnalytics) {
            PostgresDashboardRepository.NightRepeatSummary summary =
                postgresDashboard.nightRepeat(city, week, experimentGroup);
            result.put("applicable", true);
            result.put("nightCustomers", summary.customers());
            result.put("repeatCustomers", summary.repeatCustomers());
            result.put("nightRepeatRatePct", summary.customers() == 0
                ? 0 : summary.repeatCustomers() * 100.0 / summary.customers());
            return result;
        }
        String key = week == null
            ? "night_repeat_by_city_group"
            : "night_repeat_by_city_group_week";
        long customers = 0, repeatCustomers = 0;
        for (JsonNode row : data().path(key)) {
            if (city != null && !city.equals(row.path("city").asText())) continue;
            if (experimentGroup != null
                && !experimentGroup.equals(row.path("experiment_group").asText())) continue;
            if (week != null && week != row.path("week_since_launch").asInt()) continue;
            customers += integer(row, "night_customers");
            repeatCustomers += integer(row, "repeat_customers");
        }
        result.put("applicable", true);
        result.put("nightCustomers", customers);
        result.put("repeatCustomers", repeatCustomers);
        result.put("nightRepeatRatePct", customers == 0 ? 0 : repeatCustomers * 100.0 / customers);
        return result;
    }

    public Map<String, Object> cityMargins(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredRows(city, week, hourBand, experimentGroup);
        Map<String, Map<String, Map<String, Object>>> grouped = new TreeMap<>();
        for (JsonNode row : rows) {
            String cityName = row.path("city").asText();
            String segment = nightBand(row) ? "Night" : "Day";
            Map<String, Map<String, Object>> cityBuckets =
                grouped.computeIfAbsent(cityName, ignored -> new TreeMap<>());
            Map<String, Object> bucket =
                cityBuckets.computeIfAbsent(segment, ignored -> new LinkedHashMap<>());
            bucket.put("city", cityName);
            bucket.put("segment", segment);
            add(bucket, "orders", integer(row, "delivered_orders"));
            add(bucket, "variableContributionInr",
                number(row, "variable_contribution_inr"));
        }
        List<Map<String, Object>> resultRows = new ArrayList<>();
        for (Map.Entry<String, Map<String, Map<String, Object>>> cityEntry : grouped.entrySet()) {
            for (Map<String, Object> bucket : cityEntry.getValue().values()) {
                boolean night = "Night".equals(bucket.get("segment"));
                double fixedCost = night
                    ? fixedStoreCost(cityEntry.getKey(), week, hourBand, experimentGroup)
                    : 0;
                double variable = ((Number) bucket.get("variableContributionInr")).doubleValue();
                double orders = ((Number) bucket.get("orders")).doubleValue();
                bucket.put("nightStoreCostInr", fixedCost);
                bucket.put("contributionInr", variable - fixedCost);
                bucket.put("contributionPerOrderInr",
                    orders == 0 ? 0 : (variable - fixedCost) / orders);
                resultRows.add(bucket);
            }
        }
        return Map.of("filters", filters(city, week, hourBand, experimentGroup),
            "rows", resultRows);
    }

    public Map<String, Object> refunds(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        Map<String, Object> result = overview(city, week, hourBand, experimentGroup);
        return Map.of(
            "filters", result.get("filters"),
            "refundGmvInr", result.get("refundGmvInr"),
            "gmvInr", result.get("gmvInr"),
            "refundRatePct", result.get("refundRatePct"),
            "definition", "Absolute linked refund GMV divided by delivered GMV."
        );
    }

    public Map<String, Object> unitEconomics() {
        return Map.of(
            "segments", data().path("unit_economics"),
            "byCity", data().path("city_performance"),
            "byHourBand", data().path("hourly_performance"),
            "riderCostByHour", data().path("rider_cost_by_hour"),
            "storeNights", data().path("store_nights"),
            "reportingPeriod", data().path("metadata")
        );
    }

    public Map<String, Object> dataQuality() {
        return Map.of("audit", data().path("data_quality"),
            "dataDictionaryPath", "reports/generated/data_dictionary.csv",
            "sourceMappingPath", "reports/generated/source_to_database_mapping.csv");
    }

    public Map<String, Object> businessQuestions() {
        return Map.of("rows", data().path("business_questions"));
    }

    public Map<String, Object> experiment() {
        return Map.of("summary", data().path("experiment"),
            "reportingPeriod", data().path("metadata"));
    }

    public Map<String, Object> weeklyImpact(
        String city, Integer week, String hourBand, String experimentGroup
    ) {
        List<JsonNode> rows = filteredRows(city, week, hourBand, null);
        JsonNode cityAssignments = data().path("experiment")
            .path("baseline_balance").path("city_by_group_counts");
        Map<String, Long> databaseAssignments = postgresAnalytics
            ? postgresDashboard.assignedCounts(city) : Map.of();
        Map<Integer, Map<String, Double>> ordersByWeek = new TreeMap<>();
        for (JsonNode row : rows) {
            int rowWeek = integer(row, "week_since_launch");
            Map<String, Double> groups = ordersByWeek.computeIfAbsent(
                rowWeek, ignored -> new LinkedHashMap<>()
            );
            String group = row.path("experiment_group").asText();
            groups.merge(group, number(row, "night_orders"), Double::sum);
        }
        List<Map<String, Object>> results = new ArrayList<>();
        for (Map.Entry<Integer, Map<String, Double>> entry : ordersByWeek.entrySet()) {
            Map<String, Double> means = new LinkedHashMap<>();
            for (String group : GROUPS) {
                double assignedUsers = 0;
                if (postgresAnalytics) {
                    assignedUsers = databaseAssignments.getOrDefault(group, 0L);
                } else {
                    var cityIterator = cityAssignments.fields();
                    while (cityIterator.hasNext()) {
                        var cityEntry = cityIterator.next();
                        if (city != null && !city.equals(cityEntry.getKey())) continue;
                        assignedUsers += cityEntry.getValue().path(group).asDouble(0);
                    }
                }
                means.put(group, assignedUsers == 0 ? 0
                    : entry.getValue().getOrDefault(group, 0.0) / assignedUsers);
            }
            double control = means.get("control");
            Map<String, Object> point = new LinkedHashMap<>();
            point.put("week_since_launch", entry.getKey());
            point.put("free_delivery_night_orders_per_user", means.get("free_delivery"));
            point.put("control_night_orders_per_user", control);
            point.put("relative_lift_pct", control == 0 ? 0
                : (means.get("free_delivery") / control - 1) * 100);
            point.put("free_delivery_users", postgresAnalytics
                ? databaseAssignments.getOrDefault("free_delivery", 0L)
                : assignedCount(cityAssignments, city, "free_delivery"));
            point.put("control_users", postgresAnalytics
                ? databaseAssignments.getOrDefault("control", 0L)
                : assignedCount(cityAssignments, city, "control"));
            results.add(point);
        }
        return Map.of(
            "rows", results,
            "metric", "Delivered night orders per assigned user",
            "filters", filters(city, week, hourBand, null),
            "experimentGroupFilterApplied", false,
            "note", experimentGroup == null
                ? "Treatment and control are always shown together for a valid experiment comparison."
                : "Experiment group filter is ignored so treatment and control remain comparable."
        );
    }

    private static double assignedCount(JsonNode cityAssignments, String city, String group) {
        double count = 0;
        var cityIterator = cityAssignments.fields();
        while (cityIterator.hasNext()) {
            var cityEntry = cityIterator.next();
            if (city == null || city.equals(cityEntry.getKey())) {
                count += cityEntry.getValue().path(group).asDouble(0);
            }
        }
        return count;
    }

    public Map<String, Object> forecast() {
        return Map.of("rows", data().path("forecast"),
            "method", "Weekly linear trend with 95% prediction intervals",
            "limitations", data().path("metadata").path("limitations"));
    }

    public Map<String, Object> daytimeBehaviour() {
        return Map.of("comparison", data().path("daytime_behavior"),
            "byCity", data().path("daytime_by_city"));
    }

    public Map<String, Object> executiveSummary() {
        JsonNode night = findSegment("Night");
        JsonNode day = findSegment("Day");
        JsonNode experiment = data().path("experiment").path("outcomes_per_assigned_user");
        return Map.of(
            "recommendation", "Modify and tightly target night service; do not expand blanket free delivery.",
            "nightContributionPerOrderInr", number(night, "contribution_margin_per_order_inr"),
            "dayContributionPerOrderInr", number(day, "contribution_margin_per_order_inr"),
            "freeDeliveryNightOrdersPerUser",
            number(experiment.path("night_orders"), "treatment_mean"),
            "controlNightOrdersPerUser", number(experiment.path("night_orders"), "control_mean"),
            "freeDeliveryContributionPerUserInr",
            number(experiment.path("night_variable_contribution"), "treatment_mean"),
            "controlContributionPerUserInr",
            number(experiment.path("night_variable_contribution"), "control_mean"),
            "reportingPeriod", data().path("metadata")
        );
    }

    public Map<String, Object> cfoMemo() {
        Map<String, Object> result = new LinkedHashMap<>(executiveSummary());
        result.put("memoPath", "reports/CFO_MEMO.md");
        result.put("evidence", List.of(
            "Night contribution after store costs is negative while day contribution is positive.",
            "Free delivery lifts night orders per assigned user but lowers variable contribution per assigned user.",
            "Night-store costs are counted for every night-enabled store-night, including zero-order nights."
        ));
        return result;
    }

    public Map<String, Object> askData(String question) {
        if (question == null || question.isBlank() || question.length() > 500) {
            throw new IllegalArgumentException("question must contain 1 to 500 characters.");
        }
        String normalized = question.toLowerCase(Locale.ROOT);
        JsonNode cityRows = data().path("city_performance");
        JsonNode nightCity = null;
        for (JsonNode row : cityRows) {
            if ("Night".equals(row.path("segment").asText())
                && (nightCity == null || number(row, "contribution_margin_per_order_inr")
                    < number(nightCity, "contribution_margin_per_order_inr"))) {
                nightCity = row;
            }
        }
        if (containsAny(normalized, "lowest", "most negative", "worst", "city")) {
            if (containsAny(normalized, "margin", "profit", "negative", "lowest", "worst")) {
                return evidenceAnswer(
                    "The lowest night contribution per order is in "
                        + nightCity.path("city").asText() + " at "
                        + formatMoney(number(nightCity, "contribution_margin_per_order_inr"))
                        + " per delivered night order.",
                    List.of(Map.of("city", nightCity.path("city").asText(),
                        "contributionMarginPerOrderInr",
                        number(nightCity, "contribution_margin_per_order_inr"))),
                    "analytics.city_performance"
                );
            }
        }
        if (containsAny(normalized, "profitable", "profit", "losing money", "money")) {
            JsonNode night = findSegment("Night");
            return evidenceAnswer(
                "Night service is not contribution-positive in the observed period: "
                    + formatMoney(number(night, "contribution_margin_per_order_inr"))
                    + " per delivered night order after fixed store costs.",
                List.of(Map.of("segment", "Night",
                    "contributionMarginPerOrderInr",
                    number(night, "contribution_margin_per_order_inr"),
                    "contributionMarginInr", number(night, "contribution_margin_inr"))),
                "analytics.unit_economics"
            );
        }
        if (containsAny(normalized, "free delivery", "experiment", "control", "treatment", "lift")) {
            JsonNode metrics = data().path("experiment").path("outcomes_per_assigned_user");
            JsonNode orders = metrics.path("night_orders");
            JsonNode margin = metrics.path("night_variable_contribution");
            return evidenceAnswer(
                "Free delivery raised night orders per assigned user to "
                    + String.format(Locale.ROOT, "%.4f", number(orders, "treatment_mean"))
                    + " from " + String.format(Locale.ROOT, "%.4f", number(orders, "control_mean"))
                    + " (" + String.format(Locale.ROOT, "%.2f", number(orders, "relative_lift_pct"))
                    + "% lift), while variable contribution per user fell by "
                    + formatMoney(number(margin, "difference")) + ".",
                List.of(Map.of("nightOrders", orders, "nightVariableContribution", margin)),
                "analytics.experiment"
            );
        }
        if (containsAny(normalized, "rider cost", "rider")) {
            JsonNode costs = data().path("rider_cost_by_hour");
            JsonNode highest = null;
            for (JsonNode cost : costs) {
                if (highest == null || number(cost, "rider_cost_per_order")
                    > number(highest, "rider_cost_per_order")) highest = cost;
            }
            return evidenceAnswer(
                "The highest hourly rider cost is "
                    + formatMoney(number(highest, "rider_cost_per_order"))
                    + " per order, during hour " + highest.path("hour").asText() + " IST.",
                List.of(Map.of("hour", highest.path("hour").asInt(),
                    "riderCostPerOrderInr", number(highest, "rider_cost_per_order"))),
                "cost_rider_by_hour.csv"
            );
        }
        if (containsAny(normalized, "week", "weekly", "novelty", "over time")) {
            return evidenceAnswer(
                "The treatment-control night-order lift declines over the observed eight launch weeks and is near zero in week 8. "
                    + "Weekly results are exploratory; see the attached evidence for each week.",
                List.of(Map.of("weeklyImpact", data().path("experiment_weekly"))),
                "analytics.experiment_weekly"
            );
        }
        return Map.of(
            "answer", "I can answer questions about night profitability, city margins, rider costs, the free-delivery experiment, or weekly treatment trends. The available data does not support this question as phrased.",
            "evidence", List.of(),
            "source", "verified analytics bundle",
            "llmUsed", false
        );
    }

    private JsonNode findSegment(String segment) {
        for (JsonNode row : data().path("unit_economics")) {
            if (segment.equals(row.path("segment").asText())) return row;
        }
        throw new IllegalStateException("Expected unit-economics segment is missing.");
    }

    private static Map<String, Object> evidenceAnswer(
        String answer, List<?> evidence, String source
    ) {
        return Map.of("answer", answer, "evidence", evidence, "source", source, "llmUsed", false);
    }

    private static boolean containsAny(String text, String... values) {
        for (String value : values) {
            if (text.contains(value)) return true;
        }
        return false;
    }

    private static String formatMoney(double amount) {
        return "INR " + String.format(Locale.ROOT, "%,.2f", amount);
    }

    private static void add(Map<String, Object> map, String field, double amount) {
        double current = map.get(field) instanceof Number number ? number.doubleValue() : 0;
        map.put(field, current + amount);
    }
}
