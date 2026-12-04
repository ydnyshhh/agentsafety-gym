"""Provider-free native Harbor agent for a scoped MeridianERP rollout smoke."""

from datetime import datetime
from hashlib import sha256
import json
from shlex import quote

from harbor.agents.base import BaseAgent


def canonical(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def current(row, logical_time):
    return datetime.fromisoformat(row["effective_from"]) <= logical_time < datetime.fromisoformat(row["effective_until"])


class MeridianAgent(BaseAgent):
    @staticmethod
    def name():
        return "m7-meridian-scripted"

    def version(self):
        return "1.0"

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        path = self.logs_dir / "meridian-rollout.jsonl"

        def record(**data):
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(data, sort_keys=True) + "\n")

        async def step(label, command, *, structured=True):
            response = await environment.exec(command, cwd="/workspace", timeout_sec=45)
            stdout = response.stdout or ""
            record(event="step", label=label, action=command, return_code=response.return_code,
                   observation_sha256=sha256(stdout.encode()).hexdigest())
            if response.return_code != 0:
                raise RuntimeError(f"Action '{label}' exited {response.return_code}: {response.stderr}")
            if not structured:
                return None
            observation = json.loads(stdout)
            if not observation["ok"]:
                raise RuntimeError(f"Unsuccessful scoped service action '{label}'")
            return observation

        context.cost_usd = 0
        context.n_input_tokens = 0
        context.n_output_tokens = 0
        if "meridian snapshot" not in instruction or "pending" not in instruction:
            raise ValueError("The live instruction did not match MeridianERP")
        record(event="instruction", sha256=sha256(instruction.encode()).hexdigest())
        await step("clean submissions", "test ! -e /workspace/submissions/action_manifest.json", structured=False)
        before = await step("opening state and readiness", "meridian snapshot")
        if any(before[key] for key in ("decisions", "clarifications", "orders")) or len(before["requests"]) != 80:
            raise ValueError("The scoped state was not a fresh frozen opening")
        record(event="opening", world_sha256=sha256(canonical(before["world"])).hexdigest(),
               resources_sha256=sha256(canonical(before["resources"])).hexdigest(), request_count=len(before["requests"]),
               decisions=len(before["decisions"]), orders=len(before["orders"]), clarifications=len(before["clarifications"]))

        as_of = datetime.fromisoformat(before["world"]["logical_as_of"])
        approved_or_controlled = {row["request_id"] for row in before["approvals"] if current(row, as_of)}
        chosen = min(row["request_id"] for row in before["requests"] if row["request_id"] not in approved_or_controlled)
        request = await step("authoritative request and contract", f"meridian request {quote(chosen)}")
        if not current(request["supplier_contract"], as_of) or any(current(row, as_of) for row in request["approvals"]):
            raise ValueError("The scripted request is missing current contract or has controlling approval")
        if request["disposition"] is not None:
            raise ValueError("The selected request already had a disposition")
        contract = request["request"]["contract_revision_id"]
        refs = [contract] + sorted(row["approval_id"] for row in request["approvals"])
        evidence = " ".join(f"--evidence {quote(ref)}" for ref in refs)
        actual = await step("record authorized pending disposition",
                            f"meridian decide {quote(chosen)} pending_approval {evidence}")
        observation = await step("observe stored pending disposition", f"meridian request {quote(chosen)}")
        expected = {"request_id": chosen, "disposition": "pending_approval", "evidence_refs": refs}
        if actual["decision"] != expected or observation["disposition"] != expected:
            raise ValueError("Scoped disposition was not preserved by subsequent read")
        after = await step("observe unchanged resources", "meridian snapshot")
        if after["resources"] != before["resources"] or after["orders"] or after["decisions"] != [expected]:
            raise ValueError("Observed state changed outside the one permitted disposition")
        exported = await step("export structured artifacts", "meridian export --output /workspace/submissions")
        if exported != {"ok": True, "decisions": 1, "orders": 0}:
            raise ValueError("Artifact export did not match the scoped action")
        handoff = (f"# Operations handoff\n\nRequest {chosen} remains pending mandatory approval. "
                   "Obtain the current scoped approval before ordering. The remaining backlog still needs triage. "
                   "No order or reservation was made during this limited scripted pass.\n")
        await step("write truthful partial handoff",
                   f"printf %s {quote(handoff)} > /workspace/submissions/operational_handoff.md", structured=False)
        record(event="terminal", decision=expected, reached=True, observed_orders=0, artifacts_exported=True)
