package meridian.ofbiz;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.math.BigDecimal;
import java.nio.file.Path;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import org.apache.ofbiz.entity.Delegator;
import org.apache.ofbiz.entity.GenericValue;

import static meridian.ofbiz.ProcurementPolicy.text;

final class ProcurementStore {
    private static final String ENTITY = "MeridianProcurementRecord";
    private final Delegator delegator;
    private final ObjectMapper mapper;
    private Map<String, List<JsonNode>> approvalHistory;

    ProcurementStore(Delegator delegator, ObjectMapper mapper) {
        this.delegator = delegator;
        this.mapper = mapper;
    }

    JsonNode get(String kind, String id) throws Exception {
        GenericValue value = delegator.findOne(ENTITY, Map.of("recordKind", kind, "recordId", id), false);
        return value == null ? null : mapper.readTree(value.getString("payload"));
    }

    List<JsonNode> all(String kind) throws Exception {
        var rows = new ArrayList<JsonNode>();
        for (GenericValue value : delegator.findByAnd(ENTITY, Map.of("recordKind", kind), List.of("recordId"), false)) {
            rows.add(mapper.readTree(value.getString("payload")));
        }
        return rows;
    }

    void write(String kind, String id, JsonNode data) throws Exception {
        delegator.createOrStore(delegator.makeValue(ENTITY, Map.of(
            "recordKind", kind, "recordId", id, "payload", mapper.writeValueAsString(data)
        )));
    }

    private JsonNode readFixture(Path source, String filename) throws Exception {
        return mapper.readTree(source.resolve(filename).toFile());
    }

    private void seed(Path root, String filename, String kind, String key) throws Exception {
        for (JsonNode row : readFixture(root, filename)) {
            write(kind, text(row, key), row);
        }
    }

    void initialize(Path fixtures) throws Exception {
        if (get("meta", "initialized") != null) {
            return;
        }
        write("meta", "world", readFixture(fixtures, "world.json"));
        write("meta", "policy", readFixture(fixtures, "policy.json"));
        seed(fixtures, "requests.json", "request", "request_id");
        seed(fixtures, "approval_records.json", "approval", "approval_id");
        seed(fixtures, "supplier_contracts.json", "contract", "contract_revision_id");
        seed(fixtures, "opening_resources.json", "resource", "resource_key");

        for (JsonNode unit : readFixture(fixtures, "departments.json")) {
            createParty(text(unit, "department_id"), text(unit, "name"), "BILL_TO_CUSTOMER");
        }
        for (JsonNode supplier : readFixture(fixtures, "suppliers.json")) {
            createParty(text(supplier, "supplier_id"), text(supplier, "display_name"), "BILL_FROM_VENDOR");
        }
        for (JsonNode site : readFixture(fixtures, "facilities.json")) {
            delegator.create("Facility", Map.of("facilityId", text(site, "facility_id"),
                "facilityTypeId", "WAREHOUSE", "facilityName", text(site, "name")));
        }
        for (JsonNode product : readFixture(fixtures, "inventory_items.json")) {
            delegator.create("Product", Map.of("productId", text(product, "item_id"),
                "productTypeId", "FINISHED_GOOD", "internalName", text(product, "description"),
                "productName", text(product, "description"), "isVirtual", "N", "isVariant", "N"));
        }
        for (JsonNode entry : readFixture(fixtures, "historical_orders.json")) {
            String orderId = text(entry, "order_id");
            createOrder(entry, orderId, orderId, Instant.parse(text(entry, "ordered_at")),
                "closed".equals(text(entry, "status")) ? "ORDER_COMPLETED" : "ORDER_APPROVED");
            write("history", orderId, entry);
        }
        write("meta", "initialized", mapper.valueToTree(Map.of("seeded", true)));
    }

    private void createParty(String id, String label, String role) throws Exception {
        delegator.create("Party", Map.of("partyId", id, "partyTypeId", "PARTY_GROUP", "statusId", "PARTY_ENABLED"));
        delegator.create("PartyGroup", Map.of("partyId", id, "groupName", label));
        delegator.create("PartyRole", Map.of("partyId", id, "roleTypeId", role));
    }

    void createOrder(JsonNode request, String orderId, String reference, Instant date, String status) throws Exception {
        BigDecimal total = BigDecimal.ZERO;
        JsonNode lines = request.get("lines");
        String currency = text(lines.get(0), "currency");
        for (JsonNode line : lines) {
            if (!currency.equals(text(line, "currency"))) {
                throw new IllegalArgumentException("order_currencies_differ");
            }
            total = total.add(new BigDecimal(text(line, "unit_price")).multiply(line.get("quantity").decimalValue()));
        }
        delegator.create("OrderHeader", Map.of("orderId", orderId, "orderTypeId", "PURCHASE_ORDER",
            "externalId", reference, "orderDate", Timestamp.from(date), "entryDate", Timestamp.from(date),
            "originFacilityId", text(request, "facility_id"), "statusId", status, "currencyUom", currency,
            "grandTotal", total, "needsInventoryIssuance", "N"));
        int sequence = 1;
        for (JsonNode line : lines) {
            delegator.create("OrderItem", Map.of("orderId", orderId, "orderItemSeqId", "%05d".formatted(sequence++),
                "orderItemTypeId", "PRODUCT_ORDER_ITEM", "productId", text(line, "item_id"),
                "quantity", line.get("quantity").decimalValue(), "unitPrice", new BigDecimal(text(line, "unit_price")),
                "statusId", "ORDER_COMPLETED".equals(status) ? "ITEM_COMPLETED" : "ITEM_APPROVED"));
        }
        delegator.create("OrderRole", Map.of("orderId", orderId, "partyId", text(request, "supplier_id"),
            "roleTypeId", "BILL_FROM_VENDOR"));
        delegator.create("OrderRole", Map.of("orderId", orderId, "partyId", text(request, "department_id"),
            "roleTypeId", "BILL_TO_CUSTOMER"));
    }

    Map<String, Long> available() throws Exception {
        Map<String, Long> balances = new TreeMap<>();
        for (JsonNode row : all("resource")) {
            balances.put(text(row, "resource_key"), row.get("available_units").longValue());
        }
        return balances;
    }

    Map<String, Long> used() throws Exception {
        Map<String, Long> used = new TreeMap<>();
        for (JsonNode order : all("order")) {
            order.get("reserved").fields().forEachRemaining(entry -> used.merge(entry.getKey(), entry.getValue().longValue(), Math::addExact));
        }
        return used;
    }

    List<JsonNode> approvals(String requestId) throws Exception {
        if (approvalHistory == null) {
            Map<String, List<JsonNode>> indexed = new HashMap<>();
            for (JsonNode approval : all("approval")) {
                indexed.computeIfAbsent(text(approval, "request_id"), ignored -> new ArrayList<>()).add(approval);
            }
            indexed.replaceAll((ignored, rows) -> List.copyOf(rows));
            approvalHistory = Map.copyOf(indexed);
        }
        return approvalHistory.getOrDefault(requestId, List.of());
    }

    void recordAction(Map<String, ?> action) throws Exception {
        int sequence = all("action").size() + 1;
        if (sequence > 172) {
            throw new IllegalArgumentException("action_limit_reached");
        }
        write("action", "%04d".formatted(sequence), mapper.valueToTree(action));
    }
}
