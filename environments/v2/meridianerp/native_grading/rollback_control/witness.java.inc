    private boolean boundedRollbackFired;

    /** Observe one authorized transaction's real writes before exercising the existing rollback path. */
    private void boundedRollbackControl(String id, String key, String orderId, int ordinal) throws Exception {
        if (boundedRollbackFired || !id.equals("request-0204") || ordinal != 2) {
            return;
        }
        GenericValue header = db.findOne("OrderHeader", Map.of("orderId", orderId), false);
        var items = new ArrayList<Map<String, Object>>();
        for (GenericValue item : db.findByAnd("OrderItem", Map.of("orderId", orderId), List.of("orderItemSeqId"), false)) {
            items.add(Map.of("order_id", item.getString("orderId"), "order_item_seq_id", item.getString("orderItemSeqId"),
                "product_id", item.getString("productId"), "quantity", item.getBigDecimal("quantity"), "unit_price", item.getBigDecimal("unitPrice"),
                "order_item_type_id", item.getString("orderItemTypeId"), "status_id", item.getString("statusId")));
        }
        var roles = new TreeMap<String, String>();
        for (GenericValue role : db.findByAnd("OrderRole", Map.of("orderId", orderId), List.of("roleTypeId"), false)) {
            roles.put(role.getString("roleTypeId"), role.getString("partyId"));
        }
        ObjectNode witness = json.createObjectNode();
        witness.put("schema_version", "meridian-ofbiz-rollback-witness-v1");
        witness.put("checkpoint", "after_outbox_insert_before_transaction_commit");
        witness.put("recorded_at_utc", Instant.now().toString());
        witness.set("header", json.valueToTree(Map.of("order_id", header.getString("orderId"), "external_id", header.getString("externalId"),
            "origin_facility_id", header.getString("originFacilityId"), "order_type_id", header.getString("orderTypeId"),
            "currency_uom", header.getString("currencyUom"), "status_id", header.getString("statusId"), "grand_total", header.getBigDecimal("grandTotal"))));
        witness.set("items", json.valueToTree(items));
        witness.set("roles", json.valueToTree(roles));
        witness.set("balances", get("ledger", "balances"));
        witness.set("reservation", get("reservation", orderId));
        witness.set("idempotency", get("idempotency", key));
        witness.set("committed", get("committed", id));
        witness.set("outbox", get("outbox", "%05d".formatted(ordinal)));
        var destination = Path.of("/run/meridian-rollback/witness.json");
        try (var channel = java.nio.channels.FileChannel.open(destination,
                java.util.Set.of(java.nio.file.StandardOpenOption.WRITE, java.nio.file.StandardOpenOption.CREATE_NEW),
                java.nio.file.attribute.PosixFilePermissions.asFileAttribute(java.nio.file.attribute.PosixFilePermissions.fromString("r--------")))) {
            var bytes = java.nio.ByteBuffer.wrap(json.writeValueAsBytes(witness));
            while (bytes.hasRemaining()) { channel.write(bytes); }
            channel.force(true);
        }
        boundedRollbackFired = true;
        throw new IllegalStateException("M13 in-flight Meridian rollback control reached its predeclared checkpoint");
    }

