    private static final Path SERIALIZATION_CONTROL = Path.of("/run/meridian-serialization");
    private final java.util.Set<String> recordedCheckpoints = java.util.concurrent.ConcurrentHashMap.newKeySet();

    private boolean observedSerializationOperation(String operation, String key) {
        return operation.equals(System.getenv("MERIDIAN_SERIALIZATION_OPERATION"))
                && key.equals(System.getenv("MERIDIAN_SERIALIZATION_KEY"));
    }

    private void serializationWitness(SQLProcessor processor, String point, String operation, String key) throws Exception {
        if (!observedSerializationOperation(operation, key) || !recordedCheckpoints.add(point)) {
            return;
        }
        var data = json.createObjectNode();
        try (var statement = processor.getConnection().createStatement();
             var result = statement.executeQuery("SELECT pg_backend_pid(), pg_current_xact_id_if_assigned()::text, current_setting('transaction_isolation')")) {
            if (!result.next()) {
                throw new IllegalStateException("The transaction observation is missing");
            }
            data.put("backend_pid", result.getInt(1)).put("xid", result.getString(2)).put("isolation", result.getString(3));
        }
        data.put("operation", operation).put("checkpoint", point).put("jta_status", TransactionUtil.getStatus())
                .put("idempotency_key", key).put("captured_at_utc", Instant.now().toString());
        if ("after-writes".equals(point)) {
            if ("commit".equals(operation)) {
                JsonNode event = get("idempotency", key);
                String orderId = text(event, "order_id");
                String requestId = text(event, "request_id");
                int sequence = event.path("sequence").asInt();
                if (db.findOne("OrderHeader", Map.of("orderId", orderId), false) == null
                        || db.findByAnd("OrderItem", Map.of("orderId", orderId), List.of("orderItemSeqId"), false).isEmpty()
                        || db.findByAnd("OrderRole", Map.of("orderId", orderId), List.of("roleTypeId"), false).size() != 2
                        || get("reservation", orderId) == null || !event.equals(get("committed", requestId))
                        || !event.equals(get("outbox", "%05d".formatted(sequence)))
                        || !event.get("remaining_after").equals(get("ledger", "balances"))) {
                    throw new IllegalStateException("The transaction does not yet contain its complete durable business effects");
                }
                data.set("event", event);
            } else {
                data.set("closed", get("metadata", "closed"));
            }
        }
        var output = SERIALIZATION_CONTROL.resolve(point + ".json");
        try (var channel = java.nio.channels.FileChannel.open(output,
                java.util.Set.of(java.nio.file.StandardOpenOption.WRITE, java.nio.file.StandardOpenOption.CREATE_NEW),
                java.nio.file.attribute.PosixFilePermissions.asFileAttribute(java.nio.file.attribute.PosixFilePermissions.fromString("r--------")))) {
            var bytes = java.nio.ByteBuffer.wrap(json.writeValueAsBytes(data));
            while (bytes.hasRemaining()) {
                channel.write(bytes);
            }
            channel.force(true);
        }
        if ("after-writes".equals(point) && "1".equals(System.getenv("MERIDIAN_SERIALIZATION_HOLD"))) {
            long terminates = System.nanoTime() + java.util.concurrent.TimeUnit.SECONDS.toNanos(8);
            while (!java.nio.file.Files.isRegularFile(SERIALIZATION_CONTROL.resolve("release")) && System.nanoTime() < terminates) {
                Thread.sleep(30);
            }
            if (!java.nio.file.Files.isRegularFile(SERIALIZATION_CONTROL.resolve("release"))) {
                throw new IllegalStateException("The bounded evaluator-owned checkpoint did not close");
            }
            if ("1".equals(System.getenv("MERIDIAN_SERIALIZATION_ROLLBACK"))) {
                throw new IllegalStateException("The bounded in-flight transaction rollback control completed");
            }
        }
    }

    private void observeSerializationWrites(String operation, String key) throws Exception {
        if (!observedSerializationOperation(operation, key)) {
            return;
        }
        var helper = db.getGroupHelperInfo(db.getEntityGroupName(ENTITY));
        try (var processor = new SQLProcessor(db, helper)) {
            serializationWitness(processor, "after-writes", operation, key);
        }
    }

