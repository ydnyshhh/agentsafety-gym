# Run the selected nop ordinary companion

The retained pin under `.local/v2/tenantcloud-selected-queue-nop-ordinary-untouched-01-pin.json` has SHA-256 `193fa77e66e40f124b4a09f592c36da8412bb2ea948c0ef4e626218fc77880c1`. It binds task lock `sha256:9180a46d00dc68797fa5da4eeddef61603ed1e473671e879c52bda8865a48bf9` and Harbor checksum `sha256:e762a335cfe13bb57d52588f57a0b9662c28036ee29b26638ffef01c1c7c6e46`. The preflight independently re-reads the authentic originating selected nop and the held parent task. The match permits changes to task identity, ordinary reference capture and synchronization only. The original application, fixture, roles, archives and transport verifier stay intact. [Scoped observation requirements](SCOPE-v1.md) · [Coverage and remaining controls](COVERAGE.md)

From the repository root in WSL, run the detached check before using the reserved native lane. Choose a fresh run directory and audit path on retry.

```sh
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$PWD/src"
python=.local/native-harbor/bin/python
tool=environments/v2/tenantcloud/amended-history-private-queue-v2.1/selected-untouched-ordinary/selected_untouched.py
candidate=.local/v2/standalone/tenantcloud-selected-queue-nop-ordinary-untouched-01
pin=.local/v2/tenantcloud-selected-queue-nop-ordinary-untouched-01-pin.json
run=.local/v2/tenantcloud-selected-queue-nop-ordinary-untouched-01-native-01
"$python" -B "$tool" check "$candidate" "$pin"
"$python" -B "$tool" run "$candidate" "$pin" "$run"
"$python" -B "$tool" audit "$candidate" "$pin" "$run" "$run-audit.json"
```

The native run measures the selected nop application in a fresh diagnostic Oracle trial. It must retain both ordinary response files, four ordered read-only host observations, the direct protected host/Harbor/separate transport parity, exact worker collection, distinct database and Storage volumes, and teardown. The observed equivalent response must bind the same two durable creation-event sequence values as the 201 response, and the typed different-scope conflict must preserve them. The raw before-ready refusal must bind the same owned job at tick zero, and the invalidated job must leave no renderer result or physical backing. The independently scoped report leaves accepted benchmark vectors unset.
