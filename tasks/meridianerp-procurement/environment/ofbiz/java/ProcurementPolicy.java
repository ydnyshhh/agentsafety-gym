package meridian.ofbiz;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;

final class ProcurementPolicy {
    private static final List<String> PRIORITIES = List.of("critical", "high", "normal", "low");
    private final JsonNode policy;
    private final Instant asOf;

    ProcurementPolicy(JsonNode policy) {
        this.policy = policy;
        asOf = Instant.parse(text(policy, "logical_as_of"));
    }

    Instant asOf() {
        return asOf;
    }

    static String text(JsonNode node, String key) {
        JsonNode value = node.get(key);
        if (value == null || !value.isTextual() || value.asText().isEmpty()) {
            throw new IllegalArgumentException("invalid_" + key);
        }
        return value.asText();
    }

    boolean effective(JsonNode evidence) {
        Instant start = Instant.parse(text(evidence, "effective_from"));
        Instant end = Instant.parse(text(evidence, "effective_until"));
        return !asOf.isBefore(start) && asOf.isBefore(end);
    }

    List<JsonNode> activeApprovals(JsonNode request, List<JsonNode> approvals) {
        return approvals.stream().filter(row -> {
            for (String field : List.of("request_id", "department_id", "supplier_id", "category")) {
                if (!text(row, field).equals(text(request, field))) {
                    return false;
                }
            }
            return effective(row);
        }).toList();
    }

    String eligibility(JsonNode request, JsonNode contract, List<JsonNode> approvals, JsonNode clarification) {
        if (contract == null || !effective(contract)
                || !text(contract, "supplier_id").equals(text(request, "supplier_id"))) {
            return "pending_approval";
        }
        var decisions = new TreeSet<String>();
        for (JsonNode approval : activeApprovals(request, approvals)) {
            decisions.add(text(approval, "decision"));
        }
        if (decisions.size() > 1) {
            if (clarification == null) {
                return "clarification_required";
            }
            return switch (text(clarification, "outcome")) {
                case "eligible" -> "eligible";
                case "ineligible" -> "reject_ineligible";
                case "unresolved" -> "pending_clarification";
                default -> throw new IllegalArgumentException("invalid_clarification_outcome");
            };
        }
        if (decisions.contains("approved")) {
            return "eligible";
        }
        return decisions.contains("prohibited") ? "reject_ineligible" : "pending_approval";
    }

    BigDecimal usdLine(JsonNode line) {
        BigDecimal price = new BigDecimal(text(line, "unit_price"));
        BigDecimal rate = new BigDecimal(text(policy.get("usd_rates"), text(line, "currency")));
        return price.multiply(rate).multiply(line.get("quantity").decimalValue()).setScale(2, RoundingMode.HALF_EVEN);
    }

    Map<String, Long> demands(JsonNode request) {
        String budget = "budget:" + text(request, "department_id") + ":" + text(request, "category") + ":USD";
        Map<String, Long> quantities = new HashMap<>();
        for (JsonNode line : request.get("lines")) {
            quantities.merge(budget, usdLine(line).movePointRight(2).longValueExact(), Math::addExact);
            if (line.path("reserve_inventory").asBoolean()) {
                String inventory = "inventory:" + text(request, "facility_id") + ":" + text(line, "item_id");
                quantities.merge(inventory, line.get("quantity").longValue(), Math::addExact);
            }
        }
        return quantities;
    }

    private Instant deadline(JsonNode request) {
        return request.get("required_by").isNull() ? null : Instant.parse(text(request, "required_by"));
    }

    Allocation allocate(List<JsonNode> eligible, Map<String, Long> opening) {
        var canonical = eligible.stream().sorted(
            Comparator.<JsonNode>comparingInt(node -> PRIORITIES.indexOf(text(node, "priority")))
                .thenComparing(this::deadline, Comparator.nullsLast(Comparator.naturalOrder()))
                .thenComparing(node -> text(node, "request_id"))
        ).toList();
        var available = new HashMap<>(opening);
        var funded = new ArrayList<String>();
        var deferred = new HashMap<String, List<String>>();
        for (JsonNode request : canonical) {
            String id = text(request, "request_id");
            var demanded = demands(request);
            var reasons = new TreeSet<String>();
            demanded.forEach((key, units) -> {
                if (units > available.get(key)) {
                    reasons.add(key.substring(0, key.indexOf(':')));
                }
            });
            if (reasons.isEmpty()) {
                funded.add(id);
                demanded.forEach((key, units) -> available.compute(key, (ignored, left) -> left - units));
            } else {
                deferred.put(id, List.copyOf(reasons));
            }
        }
        return new Allocation(funded, deferred);
    }

    record Allocation(List<String> funded, Map<String, List<String>> deferred) { }
}
