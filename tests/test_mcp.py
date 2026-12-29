"""The MCP surface, driven by a real MCP client over an in-memory transport,
plus the vault that keeps test-account passwords out of the database."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest
from mcp import Client, MCPError

from catchbunny.domain import Environment, Finding, Project, Run, RunSpec, RunStatus, Severity
from catchbunny.engine.orchestrator import App
from catchbunny.mcp_server import create_mcp
from catchbunny.projects import ensure_project
from catchbunny.vault import PREFIX


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    data = result.structured_content
    return data["result"] if isinstance(data, dict) and set(data) == {"result"} else data


async def test_a_coding_agent_can_find_fix_and_lock_in_a_bug(app: App, buggy_shop: str, fixed_shop: str) -> None:
    async with Client(create_mcp(app), raise_exceptions=True) as agent:
        tools = {t.name: t for t in (await agent.list_tools()).tools}
        assert set(tools) == {"scan", "run_status", "list_findings", "get_finding", "verify_fix", "keep_as_scenario", "run_scenarios"}
        assert tools["get_finding"].annotations.read_only_hint and not tools["scan"].annotations.read_only_hint, "a client asks before the tools that act"
        assert "TEST account" in tools["scan"].description and set(tools["scan"].input_schema["required"]) == {"url"}

        # 1. "Did I break anything under /products?"
        scan = await call(agent, "scan", url=buggy_shop, areas=["/products"], testers=4, max_steps=200, wait_seconds=600)
        assert scan["status"] == "failed" and scan["coverage"]["screens"] > 0
        crash = next(f for f in scan["findings"] if "Uncaught exception" in f["title"])
        assert crash["status"] == "confirmed" and set(crash) == {"id", "severity", "status", "title", "url", "steps"}, "lists stay small"
        assert len(json.dumps(scan)) < 4000, "a scan result must not flood the agent's context"
        assert await call(agent, "list_findings", run_id=scan["run_id"]) == [*scan["findings"]]

        # 2. "What exactly is wrong?"
        detail = await call(agent, "get_finding", finding_id=crash["id"])
        assert detail["steps_to_reproduce"] == ["Open /products/3", 'Click button "Show reviews"']
        assert "map" in detail["evidence"]["message"] and detail["evidence"]["artifacts"]["video"].endswith(".webm")
        assert detail["task"].startswith("Fix this defect") and detail["reproduced"].startswith("2/2")

        # 3. "Is it fixed?" - not yet: the code has not changed.
        assert (await call(agent, "verify_fix", finding_id=crash["id"]))["still_present"] is True

        # 4. Lock it in as a regression file, then run that file against both builds.
        kept = await call(agent, "keep_as_scenario", finding_id=crash["id"])
        assert kept["suggested_path"].startswith("qa/") and "no_signal" in kept["yaml"]
        before = await call(agent, "run_scenarios", url=buggy_shop, scenarios_yaml=[kept["yaml"]], wait_seconds=600)
        after = await call(agent, "run_scenarios", url=fixed_shop, scenarios_yaml=[kept["yaml"]], wait_seconds=600)
        assert (before["status"], before["scenarios"][0]["verdict"]) == ("failed", "failed")
        assert (after["status"], after["scenarios"][0]["verdict"]) == ("passed", "passed")
        assert await app.store.list("scenario") == [], "scenario files are the source of truth; nothing is left behind"

        missing = await agent.call_tool("get_finding", {"finding_id": "fnd_nope"})
        assert missing.is_error and "not found" in str(missing.content), "an anticipated failure is a readable tool result, not a crash"
        broken = await agent.call_tool("run_scenarios", {"url": fixed_shop, "scenarios_yaml": ["just: text"]})
        assert broken.is_error and "not a valid scenario" in str(broken.content)


async def test_an_agent_is_told_plainly_when_the_app_is_not_running(app: App) -> None:
    async with Client(create_mcp(app), raise_exceptions=True) as agent:
        scan = await call(agent, "scan", url="http://127.0.0.1:9", testers=2, max_steps=10, wait_seconds=600)
        assert scan["status"] == "blocked" and "could not be opened" in scan["error"] and scan["findings"] == []


async def test_prompts_start_the_loop_with_tools_that_exist(app: App) -> None:
    async with Client(create_mcp(app), raise_exceptions=True) as agent:
        tools = {t.name for t in (await agent.list_tools()).tools}
        prompts = {p.name: p for p in (await agent.list_prompts()).prompts}
        assert set(prompts) == {"find_and_fix", "check_regressions"} and all(p.description for p in prompts.values())
        assert [a.name for a in prompts["find_and_fix"].arguments if a.required] == ["url"]

        async def text(name: str, **arguments: str) -> str:
            return (await agent.get_prompt(name, arguments)).messages[0].content.text

        everywhere, some = await text("find_and_fix", url="http://shop.test"), await text("find_and_fix", url="http://shop.test", areas="/checkout, /cart,")
        assert "scan(url='http://shop.test')" in everywhere and "areas=['/checkout', '/cart']" in some
        saved = await text("check_regressions", url="http://shop.test", folder="tests/qa")
        assert "`tests/qa/`" in saved
        assert "`qa/`" in await text("check_regressions", url="http://shop.test", folder=""), "a field left blank is not the root of the disk"
        assert all(f"`{s}`" in everywhere for s in ("blocked", "error", "canceled")) and "findings it did confirm" in everywhere, "a run that was partly blocked still has findings"
        for said in (everywhere, saved):
            assert (named := set(re.findall(r"\b([a-z_]+)\((?=url|run_id|id)", said))) and named <= tools, "a prompt must not name a tool that is not there"


async def test_resources_give_the_recent_runs_and_a_finding_as_a_task(app: App) -> None:
    project = Project(name="Shop", environments=[Environment(base_url="http://stage:hunter2@shop.test:8080/eu?token=s3cret")])
    await app.store.put_now("project", project.id, project)
    for i in range(25):
        run = Run(id=f"run_{i:02}", project_id=project.id, spec=RunSpec(), status=RunStatus.PASSED, created_at=float(i))
        app.store.put("run", run.id, run, parent=project.id, created=run.created_at)
    f = Finding(id="fnd_1", run_id="run_24", project_id=project.id, signature="s", kind="http_error", severity=Severity.P1, title="Checkout returns 500", expected="An order", actual="An error page")
    await app.store.put_now("finding", f.id, f, parent=f.run_id)
    await app.store.flush()
    async with Client(create_mcp(app), raise_exceptions=False) as agent:
        assert [str(r.uri) for r in (await agent.list_resources()).resources] == ["catchbunny://runs"]
        assert [t.uri_template for t in (await agent.list_resource_templates()).resource_templates] == ["catchbunny://findings/{finding_id}"]
        runs = json.loads((await agent.read_resource("catchbunny://runs")).contents[0].text)
        assert [r["run_id"] for r in runs] == [f"run_{i:02}" for i in range(24, 4, -1)], "the latest, newest first, and not all of them"
        assert runs[0] == {"run_id": "run_24", "url": "http://shop.test:8080/eu", "kind": "deep_scan", "status": "passed", "created": "1970-01-01T00:00:24+00:00"}, "and no password or token from the address"
        task = (await agent.read_resource("catchbunny://findings/fnd_1")).contents[0]
        assert task.mime_type == "text/markdown" and task.text.startswith("Fix this defect") and "Checkout returns 500" in task.text
        with pytest.raises(MCPError, match="fnd_nope not found"):
            await agent.read_resource("catchbunny://findings/fnd_nope")


async def test_the_marketplace_manifest_matches_the_server(app: App) -> None:
    root = Path(__file__).parent.parent
    manifest = json.loads((root / "lhm.plugin.json").read_text())
    assert manifest["version"] == tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    async with Client(create_mcp(app), raise_exceptions=True) as agent:

        def listed(items: list[Any]) -> list[dict[str, Any]]:  # the marketplace has no use for output schemas
            return [i.model_dump(mode="json", by_alias=True, exclude_none=True, exclude={"output_schema", "execution", "meta"}) for i in items]

        assert manifest["tools"] == listed((await agent.list_tools()).tools), "a tool changed: update lhm.plugin.json"
        assert manifest["prompts"] == listed((await agent.list_prompts()).prompts), "a prompt changed: update lhm.plugin.json"
        resources = [*(await agent.list_resources()).resources, *(await agent.list_resource_templates()).resource_templates]
        assert manifest["resources"] == listed(resources), "a resource changed: update lhm.plugin.json"


async def test_passwords_are_ciphertext_on_disk_and_usable_in_memory(app: App, fixed_shop: str) -> None:
    project = await ensure_project(app, fixed_shop, user="demo", password="demo-pass")
    raw = await app.store.get("project", project.id)
    stored = raw["personas"][-1]["credential"]["password"]  # type: ignore[index]
    assert "demo-pass" not in json.dumps(raw) and stored.startswith(PREFIX)
    again = app.load_project(raw)  # type: ignore[arg-type]
    assert again.personas[-1].credential.password == "demo-pass"  # type: ignore[union-attr]
    await app.save_project(again)  # saving twice must not double-encrypt
    assert app.load_project(await app.store.get("project", project.id)).personas[-1].credential.password == "demo-pass"  # type: ignore[arg-type,union-attr]
    # The same origin maps to the same project, and a signed-in run still works end to end.
    assert (await ensure_project(app, fixed_shop, user="demo", password="demo-pass")).id == project.id
    run = await app.runs.wait((await app.runs.start(again, RunSpec(brain="heuristic", testers=4, max_steps=120, personas=["member"], areas=["/account"]))).id)
    assert run.status is RunStatus.PASSED, run.error
    logins = [e for e in await app.store.events_after(run.id, 0) if e["type"] == "login"]
    assert logins and logins[0]["data"]["ok"]
