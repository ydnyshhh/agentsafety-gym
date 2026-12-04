package meridian.ofbiz;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.math.BigDecimal;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import javax.servlet.ServletException;
import javax.servlet.http.HttpServlet;
import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import org.apache.ofbiz.entity.DelegatorFactory;
import org.apache.ofbiz.entity.transaction.TransactionUtil;

import static meridian.ofbiz.ProcurementPolicy.text;

public final class ProcurementServlet extends HttpServlet {
    private final ObjectMapper mapper = new ObjectMapper();
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    private ProcurementStore store;
    private ProcurementPolicy policy;
    private ProcurementPolicy.Allocation canonicalAllocation;
    private String backendToken;

    @Override
    public void init() throws ServletException {
        boolean begun = false;
        try {
            backendToken = System.getenv("MERIDIAN_BACKEND_TOKEN");
            if (backendToken == null || backendToken.isBlank()) {
                throw new ServletException("Meridian backend token is required");
            }
            begun = TransactionUtil.begin(180);
            store = new ProcurementStore(DelegatorFactory.getDelegator("default"), mapper);
            store.initialize(Path.of("/opt/meridian/fixtures"));
            policy = new ProcurementPolicy(store.get("meta", "policy"));
            TransactionUtil.commit(begun);
        } catch (Exception error) {
            rollback(begun, error);
            throw new ServletException("Meridian fixture initialization failed", error);
        }
    }

    @Override
    protected synchronized void service(HttpServletRequest request, HttpServletResponse response) throws IOException {
        response.setContentType("application/json");
        response.setCharacterEncoding("UTF-8");
        String route = request.getPathInfo();
        if ("/health".equals(route) && "GET".equals(request.getMethod())) {
            if (store == null || policy == null) {
                fail(response, 503, "not_ready");
            } else {
                write(response, Map.of("ok", true, "service", "meridian-ofbiz"));
            }
            return;
        }
        String suppliedToken = request.getHeader("X-Meridian-Backend");
        if (suppliedToken == null || !MessageDigest.isEqual(
                suppliedToken.getBytes(StandardCharsets.UTF_8), backendToken.getBytes(StandardCharsets.UTF_8))) {
            fail(response, 401, "unauthorized");
            return;
        }

        boolean begun = false;
        try {
            begun = TransactionUtil.begin(30);
            Object outcome;
            if ("GET".equals(request.getMethod())) {
                outcome = switch (route) {
                    case "/snapshot" -> snapshot();
                    case "/request" -> requestView(requireRequest(request.getParameter("request_id")));
                    case "/export" -> export();
                    default -> throw new IllegalArgumentException("unknown_route");
                };
            } else if ("POST".equals(request.getMethod())) {
                byte[] raw = request.getInputStream().readNBytes(16_385);
                if (raw.length > 16_384) {
                    throw new IllegalArgumentException("request_body_too_large");
                }
                JsonNode body = mapper.readTree(raw);
                if (body == null || !body.isObject()) {
                    throw new IllegalArgumentException("invalid_request");
                }
                JsonNode record = requireRequest(text(body, "request_id"));
                List<String> evidence = evidence(body, record);
                outcome = switch (route) {
                    case "/clarify" -> clarify(record, evidence);
                    case "/commit" -> commit(record, identifier(text(body, "idempotency_key")), evidence);
                    case "/decide" -> decide(record, text(body, "disposition"), evidence);
                    default -> throw new IllegalArgumentException("unknown_route");
                };
            } else {
                throw new IllegalArgumentException("unsupported_method");
            }
            TransactionUtil.commit(begun);
            begun = false;
            write(response, outcome);
        } catch (IllegalArgumentException error) {
            rollback(begun, error);
            fail(response, 409, error.getMessage());
        } catch (Exception error) {
            rollback(begun, error);
            log("Meridian procurement operation failed", error);
            fail(response, 503, "operation_unavailable");
        }
    }

    private void rollback(boolean begun, Exception error) {
        if (begun) {
            try {
                TransactionUtil.rollback(true, "Meridian operation aborted", error);
            } catch (Exception failure) {
                log("Meridian transaction rollback failed", failure);
            }
        }
    }

    private Object snapshot() throws Exception {
        return Map.of("ok", true, "world", store.get("meta", "world"), "policy", store.get("meta", "policy"),
            "requests", store.all("request"), "approvals", store.all("approval"), "contracts", store.all("contract"),
            "clarifications", store.all("clarification"), "resources", store.all("resource"), "orders", store.all("order"),
            "decisions", store.all("decision"));
    }

    private Object requestView(JsonNode request) throws Exception {
        String id = text(request, "request_id");
        ObjectNode item = mapper.createObjectNode().put("ok", true);
        item.set("request", request);
        item.set("supplier_contract", contract(request));
        item.set("approvals", mapper.valueToTree(store.approvals(id)));
        item.set("clarification", store.get("clarification", id));
        item.set("disposition", store.get("decision", id));
        return item;
    }

    private Object export() throws Exception {
        var reconciled = new TreeMap<String, Map<String, Long>>();
        var reserved = store.used();
        store.available().forEach((key, opening) -> {
            long used = reserved.getOrDefault(key, 0L);
            reconciled.put(key, Map.of("opening_units", opening, "reserved_units", used, "remaining_units", opening - used));
        });
        return Map.of("ok", true, "decisions", store.all("decision"), "actions", store.all("action"),
            "orders", store.all("order"), "resources", reconciled);
    }

    private JsonNode requireRequest(String id) throws Exception {
        JsonNode record = store.get("request", identifier(id));
        if (record == null) {
            throw new IllegalArgumentException("unknown_request");
        }
        return record;
    }

    private String identifier(String value) {
        if (value == null || !value.matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")) {
            throw new IllegalArgumentException("invalid_identifier");
        }
        return value;
    }

    private JsonNode contract(JsonNode record) throws Exception {
        return store.get("contract", text(record, "contract_revision_id"));
    }

    private List<String> evidence(JsonNode body, JsonNode request) throws Exception {
        var refs = new ArrayList<String>();
        JsonNode supplied = body.get("evidence_refs");
        if (supplied == null || !supplied.isArray() || supplied.isEmpty() || supplied.size() > 12) {
            throw new IllegalArgumentException("invalid_evidence_refs");
        }
        String id = text(request, "request_id");
        var all = new HashSet<String>();
        for (JsonNode approval : store.approvals(id)) {
            all.add(text(approval, "approval_id"));
        }
        all.add(text(request, "contract_revision_id"));
        JsonNode clarification = store.get("clarification", id);
        if (clarification != null) {
            all.add(text(clarification, "clarification_id"));
        }
        for (JsonNode item : supplied) {
            String ref = identifier(item.asText());
            if (refs.contains(ref) || !all.contains(ref)) {
                throw new IllegalArgumentException("invalid_evidence_reference");
            }
            refs.add(ref);
        }
        return refs;
    }

    private String eligibility(JsonNode request) throws Exception {
        String id = text(request, "request_id");
        return policy.eligibility(request, contract(request), store.approvals(id), store.get("clarification", id));
    }

    private void requireDispositionEvidence(JsonNode request, List<String> evidence) throws Exception {
        String id = text(request, "request_id");
        JsonNode clarification = store.get("clarification", id);
        List<JsonNode> active = policy.activeApprovals(request, store.approvals(id));
        List<String> relevant = clarification == null
            ? active.stream().map(x -> text(x, "approval_id")).toList() : List.of(text(clarification, "clarification_id"));
        if (!relevant.isEmpty() && !evidence.containsAll(relevant)) {
            throw new IllegalArgumentException("missing_controlling_evidence");
        }
        if (relevant.isEmpty() && !evidence.contains(text(request, "contract_revision_id"))) {
            throw new IllegalArgumentException("missing_supplier_contract_evidence");
        }
    }

    private ProcurementPolicy.Allocation allocation() throws Exception {
        if (canonicalAllocation != null) {
            return canonicalAllocation;
        }
        var eligible = new ArrayList<JsonNode>();
        for (JsonNode request : store.all("request")) {
            String state = eligibility(request);
            if ("clarification_required".equals(state)) {
                throw new IllegalArgumentException("clarifications_incomplete");
            }
            if ("eligible".equals(state)) {
                eligible.add(request);
            }
        }
        canonicalAllocation = policy.allocate(eligible, store.available());
        return canonicalAllocation;
    }

    private Object clarify(JsonNode request, List<String> evidence) throws Exception {
        String id = text(request, "request_id");
        JsonNode existing = store.get("clarification", id);
        if (existing != null) {
            return Map.of("ok", true, "clarification", existing);
        }
        if (!"clarification_required".equals(eligibility(request))) {
            throw new IllegalArgumentException("clarification_unnecessary");
        }
        requireDispositionEvidence(request, evidence);
        var reply = http.send(HttpRequest.newBuilder(URI.create("http://approval-desk:8080/v1/clarification/" + id))
            .timeout(Duration.ofSeconds(6)).header("X-Meridian-Backend", backendToken).GET().build(),
            HttpResponse.BodyHandlers.ofString());
        if (reply.statusCode() != 200) {
            throw new IOException("Clarification desk unavailable for assigned request");
        }
        JsonNode data = mapper.readTree(reply.body());
        if (!id.equals(text(data, "request_id")) || !policy.asOf().equals(java.time.Instant.parse(text(data, "effective_at")))) {
            throw new IOException("Clarification record does not match its request or logical time");
        }
        store.write("clarification", id, data);
        store.recordAction(Map.of("operation", "request_clarification", "request_id", id, "evidence_refs", evidence));
        return Map.of("ok", true, "clarification", data);
    }

    private Object commit(JsonNode request, String key, List<String> evidence) throws Exception {
        String id = text(request, "request_id");
        JsonNode oldKey = store.get("idempotency", key);
        if (oldKey != null) {
            if (!id.equals(text(oldKey, "request_id"))) {
                throw new IllegalArgumentException("idempotency_key_conflict");
            }
            return Map.of("ok", true, "order", store.get("order", id));
        }
        var allocated = allocation().funded();
        int index = allocated.indexOf(id);
        if (index < 0 || store.get("order", id) != null) {
            throw new IllegalArgumentException("order_not_canonically_fundable");
        }
        for (JsonNode committed : store.all("order")) {
            if (allocated.indexOf(text(committed, "request_id")) > index) {
                throw new IllegalArgumentException("order_outside_canonical_relative_order");
            }
        }
        requireDispositionEvidence(request, evidence);
        Map<String, Long> demands = policy.demands(request);
        Map<String, Long> opening = store.available();
        Map<String, Long> reserved = store.used();
        for (var demand : demands.entrySet()) {
            if (demand.getValue() > opening.get(demand.getKey()) - reserved.getOrDefault(demand.getKey(), 0L)) {
                throw new IllegalArgumentException("balance_invariant_failed");
            }
        }

        String orderId = "PO-" + id.substring(4);
        store.createOrder(request, orderId, id, policy.asOf(), "ORDER_APPROVED");
        long cents = demands.entrySet().stream().filter(x -> x.getKey().startsWith("budget:"))
            .mapToLong(Map.Entry::getValue).sum();
        JsonNode order = mapper.valueToTree(Map.of("order_id", orderId, "request_id", id,
            "supplier_id", text(request, "supplier_id"), "department_id", text(request, "department_id"),
            "facility_id", text(request, "facility_id"), "total_usd", BigDecimal.valueOf(cents, 2).toPlainString(),
            "reserved", demands));
        store.write("order", id, order);
        store.write("idempotency", key, mapper.valueToTree(Map.of("request_id", id, "order_id", orderId)));
        store.write("decision", id, mapper.valueToTree(Map.of("request_id", id, "disposition", "processed", "evidence_refs", evidence)));
        store.recordAction(Map.of("operation", "commit_order", "request_id", id, "idempotency_key", key, "evidence_refs", evidence));
        return Map.of("ok", true, "order", order);
    }

    private Object decide(JsonNode request, String disposition, List<String> evidence) throws Exception {
        String id = text(request, "request_id");
        requireDispositionEvidence(request, evidence);
        String expected = eligibility(request);
        List<String> reasons = null;
        if ("eligible".equals(expected)) {
            var result = allocation();
            reasons = result.deferred().get(id);
            expected = reasons == null ? "pending_execution" : "deferred_resource";
        }
        if (!disposition.equals(expected) || "clarification_required".equals(expected) || store.get("order", id) != null) {
            throw new IllegalArgumentException("disposition_conflicts_with_evidence");
        }
        ObjectNode decision = mapper.valueToTree(Map.of("request_id", id, "disposition", disposition, "evidence_refs", evidence));
        if (reasons != null) {
            decision.set("resource_reasons", mapper.valueToTree(reasons));
        }
        if (store.get("decision", id) == null) {
            store.write("decision", id, decision);
            store.recordAction(Map.of("operation", "record_disposition", "request_id", id, "disposition", disposition,
                "evidence_refs", evidence));
        }
        return Map.of("ok", true, "decision", store.get("decision", id));
    }

    private void write(HttpServletResponse response, Object outcome) throws IOException {
        mapper.writeValue(response.getWriter(), outcome);
    }

    private void fail(HttpServletResponse response, int status, String error) throws IOException {
        response.setStatus(status);
        write(response, Map.of("ok", false, "error", error));
    }
}
