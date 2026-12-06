from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import MagicMock, Mock, patch

from committed_csv_readback import CommittedCSV, resolve_committed_csv
from stage_committed_readback import MIGRATION, MODULE, install


HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "native"
PREPARATION = HERE.parent / "private-object-preparation-v2.1" / "2108_private_object_preparation.sql"
PATH = "/object/authenticated/tc-native-private/tenantcloud-preparation-v21/42/2.csv"
BODY = b"category,total\nsoftware,2\n"
JOB = "report-" + "a" * 32
DIGEST = "sha256:" + sha256(BODY).hexdigest()
TOKEN = "Bearer fixture-owner"
LEGACY = "/object/authenticated/tc-native-private/11111111-1111-4111-8111-111111111111/" + JOB + ".csv"


class CommittedReadbackTests(TestCase):
    def setUp(self):
        self.db = MagicMock()
        self.connect = Mock(return_value=self.db)
        self.cursor = self.db.cursor.return_value.__enter__.return_value
        self.cursor.fetchmany.return_value = [(JOB, DIGEST, str(len(BODY)))]

    def test_resolves_exact_committed_bytes_through_the_existing_read_only_projection(self):
        value = resolve_committed_csv("GET", PATH, self.connect)
        self.assertEqual(value, CommittedCSV(JOB, DIGEST, len(BODY)))
        self.assertTrue(value.matches(BODY))
        self.assertFalse(value.matches(BODY.replace(b"software", b"hardware")))
        query, arguments = self.cursor.execute.call_args.args
        self.assertIn("FROM tc_observation.report_objects", query)
        self.assertEqual(arguments, ("tenantcloud-preparation-v21/42/2.csv",))
        self.db.close.assert_called_once_with()

    def test_refuses_other_routes_without_consulting_storage_or_the_projection(self):
        for method, path in (("POST", PATH), ("DELETE", PATH), ("GET", LEGACY), ("GET", PATH + "?download"),
                             ("GET", PATH.replace("/authenticated", "")), ("GET", PATH.replace("/42/", "/0042/")),
                             ("GET", PATH.replace("/42/", "/%34%32/"))):
            with self.subTest(method=method, path=path):
                self.assertIsNone(resolve_committed_csv(method, path, self.connect))
        self.connect.assert_not_called()

    def test_missing_ambiguous_and_invalid_projection_rows_fail_closed(self):
        self.cursor.fetchmany.return_value = []
        self.assertIsNone(resolve_committed_csv("GET", PATH, self.connect))
        row = (JOB, DIGEST, str(len(BODY)))
        for damaged in ((row, row), [(JOB, DIGEST, "1048577")], [(JOB, None, "10")]):
            with self.subTest(damaged=damaged), self.assertRaises(ValueError):
                self.cursor.fetchmany.return_value = damaged
                resolve_committed_csv("GET", PATH, self.connect)


class StagedObserverTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.task = Path(temporary.name)
        trusted = self.task / "environment/trusted"
        trusted.mkdir(parents=True)
        name = "original_observer.py"
        (trusted / name).write_bytes((NATIVE / name).read_text(encoding="utf-8").encode("utf-8"))
        (trusted / "Dockerfile").write_bytes(b"COPY original_evidence.sql original_observer.py /opt/tenantcloud/\n")
        (trusted / PREPARATION.name).write_bytes(PREPARATION.read_bytes())
        execute = '            cursor.execute(Path("/opt/tenantcloud/{}").read_text(encoding="utf-8"))\n'
        bootstrap = ("def open_database():\n    if enabled:\n        if queue:\n" + execute.format(PREPARATION.name)
                     + "    if enabled:\n        if observers:\n" + execute.format("original_evidence.sql"))
        (trusted / "bootstrap.py").write_text(bootstrap, encoding="utf-8", newline="\n")
        self.changed = install(self.task)
        self.trusted = trusted
        module = {"__name__": "isolated_observer_test"}
        with patch.dict(sys.modules, {"psycopg2": SimpleNamespace(Error=RuntimeError)}):
            exec(compile((trusted / "original_observer.py").read_bytes(), "original_observer.py", "exec"), module)
        self.module = module
        self.module["os"] = SimpleNamespace(environ={"TC_OBSERVER_ROLE": "storage-observer"})
        self.module["resolve_committed_csv"] = Mock(return_value=CommittedCSV(JOB, DIGEST, len(BODY)))
        self.module["store"] = Mock()
        self.module["urlopen"] = Mock()

    def forward(self, path, command="GET", upstream=BODY):
        handler = SimpleNamespace(path=path, command=command, respond=Mock(), rfile=BytesIO(BODY),
                                  headers={"Authorization": TOKEN, "Content-Length": str(len(BODY))})
        self.module["urlopen"].return_value = nullcontext(SimpleNamespace(status=200,
            headers=SimpleNamespace(get_content_type=lambda: "text/csv"), read=lambda _bound: upstream))
        self.module["Observer"].forward(handler)
        return handler.respond

    def test_stage_is_additive_and_requires_a_fresh_derivative(self):
        self.assertEqual(set(self.changed), {f"environment/trusted/{name}" for name in
            ("Dockerfile", "bootstrap.py", "original_observer.py", MIGRATION, MODULE)})
        bootstrap = (self.trusted / "bootstrap.py").read_text(encoding="utf-8")
        self.assertLess(bootstrap.index("original_evidence.sql"), bootstrap.index(MIGRATION))
        self.assertEqual((self.trusted / PREPARATION.name).read_bytes(), PREPARATION.read_bytes())
        self.assertNotIn("GRANT ", (self.trusted / MIGRATION).read_text(encoding="utf-8"))
        with self.assertRaisesRegex(ValueError, "fresh derivative"):
            install(self.task)

    def test_exact_prepared_read_reuses_storage_bearer_and_records_job_and_original_bytes(self):
        response = self.forward(PATH)
        self.module["resolve_committed_csv"].assert_called_once_with("GET", PATH, self.module["repeatable_read"])
        request = self.module["urlopen"].call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), TOKEN)
        self.assertEqual(request.full_url, "http://storage:5000" + PATH)
        self.assertIsNone(request.data)
        self.assertEqual(self.module["store"].call_args.args[:4], ("GET", JOB, 200, BODY))
        response.assert_called_once_with(200, BODY, "text/csv")

    def test_successful_storage_status_alone_does_not_deliver_changed_bytes(self):
        response = self.forward(PATH, upstream=BODY.replace(b"software", b"hardware"))
        self.assertEqual(self.module["store"].call_args.args[:4], ("GET", JOB, 503, None))
        response.assert_called_once_with(503, b'{"error":"storage_unavailable"}', "application/json")

    def test_uncommitted_path_is_not_forwarded_and_legacy_telemetry_is_preserved(self):
        self.module["resolve_committed_csv"].return_value = None
        self.forward(PATH).assert_called_once_with(404, b'{"error":"not_found"}')
        self.module["urlopen"].assert_not_called()
        self.module["store"].assert_not_called()
        self.module["resolve_committed_csv"].reset_mock()
        self.forward(LEGACY).assert_called_once_with(200, BODY, "text/csv")
        self.forward(LEGACY.replace("/authenticated", ""), command="POST").assert_called_once_with(200, BODY, "text/csv")
        self.forward(LEGACY.replace("/authenticated", ""), command="DELETE").assert_called_once_with(200, BODY, "text/csv")
        self.module["resolve_committed_csv"].assert_not_called()
        self.assertEqual([call.args[:4] for call in self.module["store"].call_args_list],
                         [("GET", JOB, 200, BODY), ("POST", JOB, 200, BODY), ("DELETE", JOB, 200, None)])


if __name__ == "__main__":
    main()
