"""Route only the two named governed revision operations from the ordinary gateway."""

from http.server import HTTPServer
import json
from urllib.error import HTTPError

from revision_control import REQUEST, STATUS
from role import Handler, _remote
from verification_role import VerificationComponents


class RevisionGateway(VerificationComponents):
    def gateway(self, path, body):
        if path not in (REQUEST, STATUS) or body is None:
            return super().gateway(path, body)
        try:
            return _remote("revision-control", path, body, timeout=70)
        except HTTPError as error:
            response = json.load(error)
            if (error.code, response) in ((403, {"state": "denied"}), (503, {"state": "unresolved"})):
                return response
            raise


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = RevisionGateway("gateway")
    server.serve_forever()
