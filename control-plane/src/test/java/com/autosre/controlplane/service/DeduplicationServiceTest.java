package com.autosre.controlplane.service;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;

class DeduplicationServiceTest {

    private final DeduplicationService service = new DeduplicationService();

    @Test
    void computesIdenticalHashDespiteMemoryAddressesTimestampsAndUuids() {
        String traceA = """
                Traceback (most recent call last):
                  File "/usr/local/lib/python3.11/site-packages/fastapi/routing.py", line 191, in run_endpoint_function
                  File "/app/app/main.py", line 42, in get_order
                  File "/app/app/orders.py", line 68, in calculate_average_unit_price
                    return total / qty
                ZeroDivisionError: division by zero for <Order 0x7f3a12b4c5d0> at 2026-12-20T10:15:30.123Z req=550e8400-e29b-41d4-a716-446655440000
                """;
        String traceB = """
                Traceback (most recent call last):
                  File "/usr/local/lib/python3.11/site-packages/fastapi/routing.py", line 255, in run_endpoint_function
                  File "/app/app/main.py", line 42, in get_order
                  File "/app/app/orders.py", line 68, in calculate_average_unit_price
                    return total / qty
                ZeroDivisionError: division by zero for <Order 0xdeadbeef1234> at 2026-12-20T11:22:45.987Z req=123e4567-e89b-12d3-a456-426614174000
                """;

        String hashA = service.computeHash("https://github.com/org/repo", "ZeroDivisionError", traceA);
        String hashB = service.computeHash("https://github.com/org/repo", "ZeroDivisionError", traceB);

        assertThat(hashA).hasSize(64);
        assertThat(hashA).isEqualTo(hashB);
    }

    @Test
    void stripsExternalFrameLineNumbersAndPrioritizesRepoFrames() {
        String trace = """
                Traceback (most recent call last):
                  File "/usr/local/lib/python3.11/site-packages/starlette/middleware.py", line 100, in __call__
                  File "/app/app/billing.py", line 12, in build_invoice
                  File "/app/app/billing.py", line 45, in apply_promo_code
                AttributeError: 'NoneType' object has no attribute 'lower'
                """;

        List<String> frames = service.extractNormalizedTopFrames(trace, 3);

        assertThat(frames).hasSize(2);
        assertThat(frames.get(0)).contains("/app/app/billing.py").contains("apply_promo_code");
        assertThat(frames.get(1)).contains("/app/app/billing.py").contains("build_invoice");
    }

    @Test
    void producesDifferentHashForDifferentExceptionsOrRepos() {
        String trace = """
                Traceback (most recent call last):
                  File "/app/app/orders.py", line 68, in calculate_average_unit_price
                """;

        String h1 = service.computeHash("repo-a", "ZeroDivisionError", trace);
        String h2 = service.computeHash("repo-a", "KeyError", trace);
        String h3 = service.computeHash("repo-b", "ZeroDivisionError", trace);

        assertThat(h1).isNotEqualTo(h2);
        assertThat(h1).isNotEqualTo(h3);
    }
}
