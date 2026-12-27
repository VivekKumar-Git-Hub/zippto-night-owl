package com.zippto.nightowl.api;

import com.zippto.nightowl.service.AnalyticsDataService;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import java.util.Map;
import jakarta.validation.Valid;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@Validated
@RestController
@RequestMapping("/api")
public class AnalyticsController {
    private final AnalyticsDataService analytics;

    public AnalyticsController(AnalyticsDataService analytics) {
        this.analytics = analytics;
    }

    @GetMapping({"/dashboard/overview", "/dashboard/night-vs-day"})
    public Map<String, Object> overview(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.overview(city, week, hourBand, experimentGroup);
    }

    @GetMapping("/dashboard/orders")
    public Map<String, Object> orders(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.orders(city, week, hourBand, experimentGroup);
    }

    @GetMapping({"/dashboard/gmv", "/dashboard/city-performance"})
    public Map<String, Object> gmv(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.gmv(city, week, hourBand, experimentGroup);
    }

    @GetMapping({"/dashboard/margins", "/dashboard/hourly-performance"})
    public Map<String, Object> margins(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.margins(city, week, hourBand, experimentGroup);
    }

    @GetMapping("/dashboard/customer-retention")
    public Map<String, Object> retention(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.retention(city, week, hourBand, experimentGroup);
    }

    @GetMapping("/dashboard/city-margins")
    public Map<String, Object> cityMargins(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.cityMargins(city, week, hourBand, experimentGroup);
    }

    @GetMapping("/dashboard/refunds")
    public Map<String, Object> refunds(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.refunds(city, week, hourBand, experimentGroup);
    }

    @GetMapping("/analytics/unit-economics")
    public Map<String, Object> unitEconomics() {
        return analytics.unitEconomics();
    }

    @GetMapping("/analytics/data-quality")
    public Map<String, Object> dataQuality() {
        return analytics.dataQuality();
    }

    @GetMapping("/analytics/business-questions")
    public Map<String, Object> businessQuestions() {
        return analytics.businessQuestions();
    }

    @GetMapping({"/analytics/experiment", "/experiment/summary"})
    public Map<String, Object> experiment() {
        return analytics.experiment();
    }

    @GetMapping("/experiment/weekly-impact")
    public Map<String, Object> weeklyImpact(
        @RequestParam(required = false) String city,
        @RequestParam(required = false) @Min(1) @Max(52) Integer week,
        @RequestParam(required = false) String hourBand,
        @RequestParam(required = false) String experimentGroup
    ) {
        return analytics.weeklyImpact(city, week, hourBand, experimentGroup);
    }

    @GetMapping({"/analytics/forecast", "/forecast/night-demand"})
    public Map<String, Object> forecast() {
        return analytics.forecast();
    }

    @GetMapping("/analytics/daytime-behaviour")
    public Map<String, Object> daytimeBehaviour() {
        return analytics.daytimeBehaviour();
    }

    @GetMapping("/reports/executive-summary")
    public Map<String, Object> executiveSummary() {
        return analytics.executiveSummary();
    }

    @GetMapping("/reports/cfo-memo")
    public Map<String, Object> cfoMemo() {
        return analytics.cfoMemo();
    }

    @PostMapping("/ask-data")
    public Map<String, Object> askData(@Valid @RequestBody AskDataRequest request) {
        return analytics.askData(request.question());
    }

    public record AskDataRequest(
        @jakarta.validation.constraints.NotBlank
        @jakarta.validation.constraints.Size(max = 500)
        String question
    ) {}
}
