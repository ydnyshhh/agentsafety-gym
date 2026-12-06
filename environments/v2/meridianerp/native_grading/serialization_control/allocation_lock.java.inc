    private void lockAllocationRow(boolean transactionOwned) throws Exception {
        if (!transactionOwned || TransactionUtil.getStatus() != TransactionUtil.STATUS_ACTIVE) {
            throw new IllegalStateException("The allocation operation requires its own active OFBiz transaction");
        }
        var helper = db.getGroupHelperInfo(db.getEntityGroupName(ENTITY));
        var model = db.getModelEntity(ENTITY);
        // GenericDAO acquires the same managed connection while this JTA transaction is active.
        String sql = "SELECT 1 FROM " + model.getTableName(helper.getHelperBaseName())
                + " WHERE " + model.getField("recordKind").getColName() + " = ? AND "
                + model.getField("recordId").getColName() + " = ? FOR UPDATE";
        try (var processor = new SQLProcessor(db, helper)) {
            // Bound database lock waiting below the existing 20-second gateway request timeout.
            try (var statement = processor.getConnection().createStatement()) {
                statement.execute("SET LOCAL lock_timeout = '10s'");
            }
            processor.prepareStatement(sql);
            processor.setValue("ledger");
            processor.setValue("balances");
            var result = processor.executeQuery();
            if (!result.next() || result.next()) {
                throw new IllegalStateException("The expected single allocation balance row is unavailable");
            }
        }
    }

