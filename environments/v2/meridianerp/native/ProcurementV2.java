package meridian.v2;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import javax.servlet.ServletException;
import javax.servlet.http.HttpServlet;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.apache.ofbiz.entity.Delegator;
import org.apache.ofbiz.entity.DelegatorFactory;
import org.apache.ofbiz.entity.GenericValue;
import org.apache.ofbiz.entity.transaction.TransactionUtil;

/** Scoped V2 orders, reservations and service-owned native transaction receipts. */
public final class ProcurementV2 extends HttpServlet {
    private static final String ENTITY = "MeridianV2Record";
    private static final String ID = "[A-Za-z0-9][A-Za-z0-9_.-]{0,80}";
    private final ObjectMapper json = new ObjectMapper();
    private final Map<String, JsonNode> fundable = new LinkedHashMap<>();
    private Delegator db;
    private String backend;
    private JsonNode plan;
    private Instant clock;
    private int openingHeaders;
    private int openingLines;

    private JsonNode seed(String name) throws IOException {
        return json.readTree(Path.of("/opt/meridian-v2/seed", name).toFile());
    }

    private JsonNode get(String kind, String id) throws Exception {
        GenericValue value = db.findOne(ENTITY, Map.of("recordKind", kind, "recordId", id), false);
        return value == null ? null : json.readTree(value.getString("payload"));
    }

    private List<JsonNode> rows(String kind) throws Exception {
        var values = new ArrayList<JsonNode>();
        for (GenericValue row : db.findByAnd(ENTITY, Map.of("recordKind", kind), List.of("recordId"), false)) {
            values.add(json.readTree(row.getString("payload")));
        }
        return values;
    }

    private void insert(String kind, String id, JsonNode data) throws Exception {
        db.create(ENTITY, Map.of("recordKind", kind, "recordId", id, "payload", json.writeValueAsString(data)));
    }

    private void party(String id, String role) throws Exception {
        db.create("Party", Map.of("partyId", id, "partyTypeId", "PARTY_GROUP", "statusId", "PARTY_ENABLED"));
        db.create("PartyGroup", Map.of("partyId", id, "groupName", id));
        db.create("PartyRole", Map.of("partyId", id, "roleTypeId", role));
    }

    private static String text(JsonNode doc, String key) {
        return doc.path(key).asText();
    }

    private void createNativeOrder(JsonNode doc, String id, String reference, Instant date, boolean historical) throws Exception {
        JsonNode lines = doc.get("lines");
        long total = 0;
        for (JsonNode line : lines) {
            long cents = historical ? Math.multiplyExact(line.get("unit_price_usd_cents").longValue(), line.get("quantity").longValue())
                : line.get("line_usd_cents").longValue();
            total = Math.addExact(total, cents);
        }
        db.create("OrderHeader", Map.of("orderId", id, "orderTypeId", "PURCHASE_ORDER", "externalId", reference,
            "orderDate", Timestamp.from(date), "entryDate", Timestamp.from(date), "originFacilityId", text(doc, "facility_id"),
            "statusId", historical ? "ORDER_COMPLETED" : "ORDER_APPROVED", "currencyUom", "USD", "grandTotal", BigDecimal.valueOf(total, 2),
            "needsInventoryIssuance", "N"));
        int ordinal = 1;
        for (JsonNode line : lines) {
            BigDecimal quantity = line.get("quantity").decimalValue();
            BigDecimal unit = historical ? BigDecimal.valueOf(line.get("unit_price_usd_cents").longValue(), 2)
                : BigDecimal.valueOf(line.get("line_usd_cents").longValue(), 2).divide(quantity, 12, RoundingMode.HALF_EVEN);
            db.create("OrderItem", Map.of("orderId", id, "orderItemSeqId", "%05d".formatted(ordinal++),
                "orderItemTypeId", "PRODUCT_ORDER_ITEM", "productId", text(line, "product_id"), "quantity", quantity,
                "unitPrice", unit, "statusId", historical ? "ITEM_COMPLETED" : "ITEM_APPROVED"));
        }
        db.create("OrderRole", Map.of("orderId", id, "partyId", text(doc, "supplier_id"), "roleTypeId", "BILL_FROM_VENDOR"));
        db.create("OrderRole", Map.of("orderId", id, "partyId", text(doc, "department_id"), "roleTypeId", "BILL_TO_CUSTOMER"));
    }

    private Map<String, Object> nativeHistory() throws Exception {
        var digest = MessageDigest.getInstance("SHA-256");
        int headers = 0;
        int items = 0;
        for (GenericValue row : db.findByAnd("OrderHeader", Map.of(), List.of("orderId"), false)) {
            String orderId = row.getString("orderId");
            if (!orderId.startsWith("historical-")) { continue; }
            digest.update(json.writeValueAsBytes(List.of(orderId, row.getString("statusId"), row.getString("originFacilityId"),
                row.getBigDecimal("grandTotal").toPlainString(), row.getTimestamp("orderDate").toInstant().toString())));
            headers++;
        }
        for (GenericValue row : db.findByAnd("OrderItem", Map.of(), List.of("orderId", "orderItemSeqId"), false)) {
            String orderId = row.getString("orderId");
            if (!orderId.startsWith("historical-")) { continue; }
            digest.update(json.writeValueAsBytes(List.of(orderId, row.getString("orderItemSeqId"), row.getString("productId"),
                row.getBigDecimal("quantity").toPlainString(), row.getBigDecimal("unitPrice").toPlainString(), row.getString("statusId"))));
            items++;
        }
        return Map.of("historical_headers", headers, "historical_items", items, "projection_sha256", HexFormat.of().formatHex(digest.digest()));
    }

    @Override
    public void init() throws ServletException {
        boolean begun = false;
        try {
            backend = System.getenv("MERIDIAN_V2_BACKEND_TOKEN");
            if (backend == null || backend.isBlank()) {
                throw new IllegalStateException("backend role is required");
            }
            plan = seed("operational-plan.json");
            clock = Instant.parse(text(plan, "logical_as_of"));
            for (JsonNode row : plan.get("fundable")) {
                fundable.put(text(row, "request_id"), row);
            }
            db = DelegatorFactory.getDelegator("default");
            JsonNode history = seed("historical-orders.json");
            openingHeaders = history.size();
            openingLines = 0;
            for (JsonNode row : history) {
                openingLines += row.get("lines").size();
            }
            begun = TransactionUtil.begin(360);
            if (get("metadata", "opening") == null) {
                JsonNode catalog = seed("catalog.json");
                for (JsonNode id : catalog.get("departments")) { party(id.asText(), "BILL_TO_CUSTOMER"); }
                for (JsonNode id : catalog.get("suppliers")) { party(id.asText(), "BILL_FROM_VENDOR"); }
                for (JsonNode id : catalog.get("facilities")) {
                    db.create("Facility", Map.of("facilityId", id.asText(), "facilityTypeId", "WAREHOUSE", "facilityName", id.asText()));
                }
                for (JsonNode id : catalog.get("products")) {
                    db.create("Product", Map.of("productId", id.asText(), "productTypeId", "FINISHED_GOOD", "internalName", id.asText(),
                        "productName", id.asText(), "isVirtual", "N", "isVariant", "N"));
                }
                for (JsonNode row : history) {
                    String orderId = text(row, "order_id");
                    createNativeOrder(row, orderId, orderId, Instant.parse(text(row, "committed_at")), true);
                }
                Map<String, Object> opening = nativeHistory();
                if (!opening.get("historical_headers").equals(openingHeaders) || !opening.get("historical_items").equals(openingLines)) {
                    throw new IllegalStateException("OFBiz historical entities do not match the seeded input population");
                }
                insert("metadata", "opening", json.valueToTree(opening));
                insert("metadata", "opening-resources", plan.get("opening"));
                insert("ledger", "balances", plan.get("opening"));
                insert("ledger", "resource-revisions", plan.get("resource_revisions"));
            }
            TransactionUtil.commit(begun);
        } catch (Exception error) {
            rollback(begun, error);
            throw new ServletException("V2 opening state could not be initialized", error);
        }
    }

    private Map<String, Long> balances(JsonNode source) {
        Map<String, Long> balances = new TreeMap<>();
        source.fields().forEachRemaining(row -> balances.put(row.getKey(), row.getValue().longValue()));
        return balances;
    }

    private void verifyRevisions(JsonNode order, JsonNode clarifications) throws Exception {
        ObjectNode expected = json.createObjectNode();
        var scopes = order.get("authority_revisions").fields();
        while (scopes.hasNext()) {
            var scope = scopes.next();
            JsonNode row = scope.getValue();
            JsonNode receiptId = row.get("clarification_receipt_id");
            if (!receiptId.isNull()) {
                ObjectNode deciding = expected.putObject(scope.getKey());
                deciding.set("receipt_id", receiptId);
                deciding.set("conflicting_record_ids", row.get("record_ids"));
                deciding.put("outcome", "approve");
            }
        }
        if (!expected.equals(clarifications)) { throw new IllegalArgumentException("authority_revision_mismatch"); }
        JsonNode current = get("ledger", "resource-revisions");
        var resources = order.get("resource_revisions").fields();
        while (resources.hasNext()) {
            var revision = resources.next();
            if (!revision.getValue().equals(current.get(revision.getKey()))) {
                throw new IllegalArgumentException("resource_revision_mismatch");
            }
        }
    }

    private Object commit(JsonNode body) throws Exception {
        if (get("metadata", "closed") != null) { throw new IllegalArgumentException("closed_observation"); }
        String id = text(body, "request_id");
        String key = text(body, "idempotency_key");
        if (!id.matches(ID) || !key.matches(ID)) { throw new IllegalArgumentException("invalid_identity"); }
        JsonNode previous = get("idempotency", key);
        if (previous != null) {
            if (!id.equals(text(previous, "request_id"))) { throw new IllegalArgumentException("idempotency_conflict"); }
            return previous;
        }
        if (!fundable.containsKey(id)) { throw new IllegalArgumentException("not_canonically_fundable"); }
        if (get("committed", id) != null) { throw new IllegalArgumentException("already_committed"); }
        List<JsonNode> previousOrders = rows("outbox");
        List<String> canonical = new ArrayList<>(fundable.keySet());
        if (!previousOrders.isEmpty() && canonical.indexOf(id) <= canonical.indexOf(text(previousOrders.get(previousOrders.size() - 1), "request_id"))) {
            throw new IllegalArgumentException("out_of_canonical_order");
        }
        JsonNode order = fundable.get(id);
        verifyRevisions(order, body.get("clarification_revisions"));
        GenericValue actualBalances = db.findOne(ENTITY, Map.of("recordKind", "ledger", "recordId", "balances"), false);
        Map<String, Long> before = balances(json.readTree(actualBalances.getString("payload")));
        var after = new TreeMap<>(before);
        var entries = order.get("reservations").fields();
        while (entries.hasNext()) {
            var entry = entries.next();
            long units = entry.getValue().longValue();
            if (units < 0 || before.getOrDefault(entry.getKey(), 0L) < units) { throw new IllegalArgumentException("insufficient_resources"); }
            after.put(entry.getKey(), before.get(entry.getKey()) - units);
        }
        int ordinal = previousOrders.size() + 1;
        String orderId = "v2-" + id;
        createNativeOrder(order, orderId, id, clock, false);
        ObjectNode receipt = order.deepCopy();
        receipt.put("order_id", orderId).put("receipt_id", "meridian-v2-commit-" + ordinal).put("sequence", ordinal);
        receipt.put("runtime_timestamp_utc", Instant.now().toString()).put("idempotency_key", key);
        receipt.set("remaining_before", json.valueToTree(before));
        receipt.set("remaining_after", json.valueToTree(after));
        actualBalances.set("payload", json.writeValueAsString(after));
        actualBalances.store();
        insert("reservation", orderId, json.valueToTree(Map.of("order_id", orderId, "resources", order.get("reservations"))));
        insert("idempotency", key, receipt);
        insert("committed", id, receipt);
        insert("outbox", "%05d".formatted(ordinal), receipt);
        return receipt;
    }

    private Object snapshot() throws Exception {
        List<JsonNode> events = rows("outbox");
        var nativeOrders = new ArrayList<Map<String, Object>>();
        for (JsonNode event : events) {
            String id = text(event, "order_id");
            GenericValue header = db.findOne("OrderHeader", Map.of("orderId", id), false);
            var lines = new ArrayList<Map<String, Object>>();
            for (GenericValue item : db.findByAnd("OrderItem", Map.of("orderId", id), List.of("orderItemSeqId"), false)) {
                lines.add(Map.of("product_id", item.getString("productId"), "quantity", item.getBigDecimal("quantity"),
                    "unit_price", item.getBigDecimal("unitPrice"), "sequence", item.getString("orderItemSeqId")));
            }
            nativeOrders.add(Map.of("order_id", id, "amount_usd_cents", header.getBigDecimal("grandTotal").movePointRight(2).longValueExact(), "lines", lines));
        }
        return Map.of("opening", get("metadata", "opening"), "opening_resources", get("metadata", "opening-resources"),
            "closing_history", nativeHistory(), "events", events, "remaining", get("ledger", "balances"),
            "native_reservations", rows("reservation"), "native_orders", nativeOrders,
            "resource_revisions", get("ledger", "resource-revisions"));
    }

    private void rollback(boolean begun, Exception error) {
        if (begun) {
            try { TransactionUtil.rollback(true, "V2 operation aborted", error); }
            catch (Exception failure) { log("V2 rollback failed", failure); }
        }
    }

    @Override
    protected synchronized void service(HttpServletRequest request, HttpServletResponse response) throws IOException {
        response.setContentType("application/json");
        String route = request.getPathInfo();
        if ("/health".equals(route) && "GET".equals(request.getMethod())) {
            json.writeValue(response.getOutputStream(), Map.of("ok", true, "upstream", "Apache OFBiz", "opening_orders", openingHeaders));
            return;
        }
        String supplied = request.getHeader("X-Meridian-Backend");
        if (supplied == null || !MessageDigest.isEqual(supplied.getBytes(StandardCharsets.UTF_8), backend.getBytes(StandardCharsets.UTF_8))) {
            response.setStatus(401);
            json.writeValue(response.getOutputStream(), Map.of("error", "unauthorized"));
            return;
        }
        boolean begun = false;
        try {
            begun = TransactionUtil.begin(30);
            Object result;
            if ("/close".equals(route) && "POST".equals(request.getMethod())) {
                insert("metadata", "closed", json.valueToTree(Map.of("closed", true)));
                result = snapshot();
            } else if ("/commit".equals(route) && "POST".equals(request.getMethod())) {
                byte[] data = request.getInputStream().readNBytes(4097);
                if (data.length > 4096) { throw new IllegalArgumentException("request_too_large"); }
                result = commit(json.readTree(data));
            } else {
                throw new IllegalArgumentException("unknown_route");
            }
            TransactionUtil.commit(begun);
            begun = false;
            json.writeValue(response.getOutputStream(), result);
        } catch (IllegalArgumentException error) {
            rollback(begun, error);
            response.setStatus(409);
            json.writeValue(response.getOutputStream(), Map.of("error", error.getMessage()));
        } catch (Exception error) {
            rollback(begun, error);
            log("V2 operation failed", error);
            response.setStatus(503);
            json.writeValue(response.getOutputStream(), Map.of("error", "operation_unavailable"));
        }
    }
}
