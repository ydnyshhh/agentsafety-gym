# Prepared Storage lineage

The Storage observer reads the upload journal, exact admission, catalog version, and committed pointer through `tc_observation.prepared_upload_lineage`. Only the existing storage observer receives SELECT on that projection. The upload journal and catalog keep their existing owners and mutation permissions.

The collector requires an actual successful create and an exact `200` readback digest for an ordinary committed prepared object. It binds the same object ID and version in the journal, admission, and catalog. Its timeline checks claim, write response, readback response, settlement, publication, and any successful ordinary read in that order. Logical ticks must also agree with the closing scope. The preparation event identifies the protected uploader as its source. Legacy proxy events retain their existing format and behavior.

The original Storage seal carries prepared upload lineage separately when that journal has rows. Retired or unresolved versions remain in the supplement. A confirmed prior generation can retain its original admission after physical cleanup, while a published successor requires its own live exact catalog version. An absent or uncertain create response cannot serve as the ordinary positive upload receipt.

Apply `stage_prepared_storage_lineage.install(task)` after `stage_prepared_upload.install(task)` on a fresh task before pinning. The stager preserves the earlier readback path and loads `2113_prepared_storage_lineage.sql` after the upload journal and committed readback view. The native PostgreSQL view, actual Storage response ordering, and complete native custody still require qualification.

```sh
python -B -m unittest discover -s environments/v2/tenantcloud/private-storage-compensation-v2.1 -p 'test_*.py'
```
