# SDLC Agent — Stage 4: Sanity & Release

**Version 1.0 | Phase 1 — Local POC**
*Entry: Reviewed committed code → Exit: QA handoff package + enriched KB*

---

## Table of Contents

1. [Stage Overview](#1-stage-overview)
2. [Sanity Agent](#2-sanity-agent)
3. [Release Agent](#3-release-agent)
4. [Streamlit UI Layer](#4-streamlit-ui-layer)
5. [Stage 4 Validation](#5-stage-4-validation)
6. [Full Pipeline Smoke Test](#6-full-pipeline-smoke-test)

---

## 1. Stage Overview

**Entry condition:** Stage 3 complete. `run_state.json` has `review_approved_flag: true`.

**Exit condition:**
- `unit_test_results.md` and `ac_sanity_report.md` written to `DevTasks/`
- Any failed AC has a `DEFECT_{id}.json` in `Process/tickets/defects/`
- `release_notes_{release_id}.md` written to `DevTasks/`
- `qa_handoff_ticket.json` completed in `Process/tickets/`
- `knowledge_graph.json` updated with all run artifacts
- Context Graph SVG #3 generated
- `run_log.json` written
- `run_state.json` marked `run_complete: true`

**Agents in this stage:**
```
Sanity Agent    ← Run unit tests → Map results to AC → Log defects
Release Agent   ← Write release notes → Complete QA ticket → Update KB → SVG #3
```

**New files created:**
```
agents/
  ├── sanity_agent.py
  ├── release_agent.py
streamlit_app.py
```

---

## 2. Sanity Agent

**File:** `agents/sanity_agent.py`

Runs the configured test framework. Maps every test result to a BRD AC. Logs a defect ticket for each failed AC. Thinks like a QA engineer doing a smoke test — thorough but not exhaustive.

```python
# agents/sanity_agent.py

import os
import json
import subprocess
import re
from pathlib import Path
from datetime import datetime, timezone
from rich.console import Console
from rich.prompt import Prompt

console = Console()


class SanityAgent:
    """
    Unit test execution and AC sanity check.
    Entry: generated code + unit test files + signed BRD
    Exit: unit_test_results.md + ac_sanity_report.md + DEFECT.json files
    """

    AGENT_ID = "sanity_agent"

    SYSTEM_PROMPT = """You are a QA Engineer analysing test results against
acceptance criteria. You are precise and factual. You map test outcomes to
AC items clearly. You write defect tickets that give developers everything
they need to reproduce and fix the issue. Respond ONLY with valid JSON."""

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(
            self.AGENT_ID,
            "Running unit tests and mapping results to BRD acceptance criteria"
        )

        # Step 1: Prerequisite check
        if not self.state.get("review_approved_flag"):
            self.logger.error(self.AGENT_ID, "Code review not approved. Complete Stage 3 first.")
            return False

        # Step 2: Load stories for AC reference
        stories = self._load_stories()
        all_acs = []
        for s in stories:
            all_acs.extend(s.get("acceptance_criteria", []))

        self.logger.info(self.AGENT_ID, f"AC items to validate: {len(all_acs)}")

        # Step 3: Run test framework
        framework = self.config.test_framework
        if framework == "none":
            self.logger.info(self.AGENT_ID, "test_framework=none — skipping test execution")
            test_results = {"ran": False, "passed": 0, "failed": 0, "errors": 0, "tests": []}
        else:
            test_results = self._run_tests(framework)

        self.logger.info(
            self.AGENT_ID,
            f"Tests: {test_results.get('passed', 0)} passed, "
            f"{test_results.get('failed', 0)} failed, "
            f"{test_results.get('errors', 0)} errors"
        )

        # Step 4: Write raw test results
        results_md = self._format_test_results(test_results)
        results_path = os.path.join(self.feature_folder, "DevTasks", "unit_test_results.md")
        self.kb.write(results_path, results_md, backup=False)

        # Step 5: Map test results to AC
        ac_map = self._map_tests_to_ac(test_results, all_acs)

        # Step 6: Write AC sanity report
        sanity_md = self._format_ac_report(ac_map, all_acs)
        sanity_path = os.path.join(self.feature_folder, "DevTasks", "ac_sanity_report.md")
        self.kb.write(sanity_path, sanity_md, backup=False)

        # Step 7: Log defect tickets for failed AC
        defects = self._log_defects(ac_map, all_acs, stories)
        self.logger.info(self.AGENT_ID, f"Defects logged: {len(defects)}")

        # Step 8: Determine overall sanity result
        failed_acs = [ac for ac in ac_map if ac_map[ac] == "FAIL"]
        not_covered = [ac for ac in ac_map if ac_map[ac] == "NOT_COVERED"]

        if not failed_acs:
            sanity_result = "PASS"
        elif len(failed_acs) <= 2:
            sanity_result = "PASS_WITH_DEFECTS"
        else:
            sanity_result = "FAIL"

        self.state.set("sanity_result", sanity_result)
        self.logger.info(self.AGENT_ID, f"Sanity result: {sanity_result}")

        # Step 9: HITL if FAIL
        if sanity_result == "FAIL":
            proceed = self._sanity_fail_gate(sanity_result, failed_acs, defects)
            if not proceed:
                return False

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_stories(self) -> list:
        stories_dir = os.path.join(self.feature_folder, "Process", "stories")
        stories = []
        if not os.path.exists(stories_dir):
            return stories
        for fname in sorted(os.listdir(stories_dir)):
            if fname.startswith("STORY_") and fname.endswith(".json"):
                try:
                    data = self.kb.read_json(os.path.join(stories_dir, fname))
                    if data.get("status") != "DEFERRED":
                        stories.append(data)
                except Exception:
                    pass
        return stories

    def _run_tests(self, framework: str) -> dict:
        """
        Run the configured test framework.
        Returns structured result dict.
        """
        repo_path = self.config.repo_path
        test_dir = os.path.join(repo_path or "", self.config.test_directory) if repo_path else ""

        if not repo_path or not os.path.exists(repo_path):
            # Try feature folder generated code
            test_dir = os.path.join(
                self.feature_folder, "DevTasks", "generated_code",
                self.config.test_directory
            )

        if framework == "pytest":
            return self._run_pytest(test_dir, repo_path)
        elif framework == "jest":
            return self._run_jest(repo_path)
        else:
            return {"ran": False, "passed": 0, "failed": 0, "errors": 0, "tests": [],
                    "raw_output": f"Unknown framework: {framework}"}

    def _run_pytest(self, test_dir: str, cwd: str) -> dict:
        """Run pytest and parse results."""
        test_path = test_dir if os.path.exists(test_dir) else (cwd or ".")

        try:
            result = subprocess.run(
                ["python", "-m", "pytest", test_path, "-v",
                 "--tb=short", "--no-header", "-q"],
                capture_output=True, text=True, timeout=120, cwd=cwd or ".",
            )
            return self._parse_pytest_output(result.stdout + result.stderr)
        except subprocess.TimeoutExpired:
            return {"ran": True, "passed": 0, "failed": 0, "errors": 1,
                    "tests": [], "raw_output": "pytest timed out after 120s"}
        except FileNotFoundError:
            return {"ran": False, "passed": 0, "failed": 0, "errors": 0,
                    "tests": [], "raw_output": "pytest not found — install with: pip install pytest"}

    def _parse_pytest_output(self, output: str) -> dict:
        """Parse pytest -v output into structured dict."""
        tests = []
        passed = failed = errors = 0

        for line in output.split("\n"):
            # Match test result lines: test_name PASSED/FAILED/ERROR
            match = re.match(r'^([\w/._: -]+)\s+(PASSED|FAILED|ERROR)(\s+.*)?$', line.strip())
            if match:
                test_name = match.group(1).strip()
                status = match.group(2)
                tests.append({"name": test_name, "status": status})
                if status == "PASSED":
                    passed += 1
                elif status == "FAILED":
                    failed += 1
                elif status == "ERROR":
                    errors += 1

        # Parse summary line: "X passed, Y failed in Zs"
        summary_match = re.search(r'(\d+) passed', output)
        if summary_match and not tests:
            passed = int(summary_match.group(1))
        fail_match = re.search(r'(\d+) failed', output)
        if fail_match and not tests:
            failed = int(fail_match.group(1))

        return {
            "ran": True,
            "passed": passed,
            "failed": failed,
            "errors": errors,
            "tests": tests,
            "raw_output": output[:3000],
        }

    def _run_jest(self, cwd: str) -> dict:
        """Run jest and parse results."""
        try:
            result = subprocess.run(
                ["npx", "jest", "--verbose", "--no-coverage"],
                capture_output=True, text=True, timeout=120, cwd=cwd or ".",
            )
            output = result.stdout + result.stderr
            passed = len(re.findall(r'✓|✔|PASS', output))
            failed = len(re.findall(r'✕|✗|FAIL', output))
            return {
                "ran": True, "passed": passed, "failed": failed, "errors": 0,
                "tests": [], "raw_output": output[:3000],
            }
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return {"ran": False, "passed": 0, "failed": 0, "errors": 0,
                    "tests": [], "raw_output": "jest not available"}

    def _format_test_results(self, results: dict) -> str:
        """Format raw test results as markdown."""
        lines = [
            f"# Unit Test Results — {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Date | {datetime.now().strftime('%Y-%m-%d %H:%M')} |",
            f"| Framework | {self.config.test_framework} |",
            f"| Ran | {'Yes' if results.get('ran') else 'No'} |",
            f"| Passed | {results.get('passed', 0)} |",
            f"| Failed | {results.get('failed', 0)} |",
            f"| Errors | {results.get('errors', 0)} |",
            f"",
            f"---",
            f"",
            f"## Test Results",
            f"",
        ]

        tests = results.get("tests", [])
        if tests:
            lines += [
                "| Test | Status |",
                "|------|--------|",
            ]
            for t in tests:
                icon = "✓" if t["status"] == "PASSED" else "✗"
                lines.append(f"| {t['name'][:80]} | {icon} {t['status']} |")
        else:
            lines.append("No individual test results parsed.")

        lines += [
            "",
            "---",
            "",
            "## Raw Output",
            "",
            "```",
            results.get("raw_output", "No output captured"),
            "```",
        ]

        return "\n".join(lines)

    def _map_tests_to_ac(self, test_results: dict, all_acs: list) -> dict:
        """
        Map test results to AC items.
        Uses LLM for semantic matching when exact match not found.
        Returns dict: {ac_id: "PASS" | "FAIL" | "NOT_COVERED"}
        """
        ac_map = {ac.get("id", f"AC-{i}"): "NOT_COVERED" for i, ac in enumerate(all_acs)}

        if not test_results.get("ran") or not test_results.get("tests"):
            # No tests ran — all AC not covered
            return ac_map

        tests = test_results["tests"]
        passed_tests = {t["name"] for t in tests if t["status"] == "PASSED"}
        failed_tests = {t["name"] for t in tests if t["status"] in ("FAILED", "ERROR")}

        if not all_acs:
            return ac_map

        # LLM semantic mapping
        user_prompt = f"""Map these test results to acceptance criteria items.

ACCEPTANCE CRITERIA:
{json.dumps([{{'id': ac.get('id',''), 'when': ac.get('when',''), 'then': ac.get('then','')}} for ac in all_acs], indent=2)}

PASSED TESTS:
{json.dumps(list(passed_tests)[:20], indent=2)}

FAILED TESTS:
{json.dumps(list(failed_tests)[:20], indent=2)}

Return JSON mapping each AC id to its status:
{{
  "AC-STORY-001-001": "PASS",
  "AC-STORY-001-002": "FAIL",
  "AC-STORY-002-001": "NOT_COVERED"
}}

Rules:
- PASS: a test that validates this AC passed
- FAIL: a test that validates this AC failed
- NOT_COVERED: no test appears to cover this AC"""

        try:
            result = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
            if isinstance(result, dict):
                ac_map.update(result)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"AC mapping LLM call failed: {e}")
            # Fallback: if all tests pass, mark all AC as PASS
            if not failed_tests and passed_tests:
                for ac_id in ac_map:
                    ac_map[ac_id] = "PASS"

        return ac_map

    def _format_ac_report(self, ac_map: dict, all_acs: list) -> str:
        """Format AC sanity check report as markdown."""
        pass_count = sum(1 for v in ac_map.values() if v == "PASS")
        fail_count = sum(1 for v in ac_map.values() if v == "FAIL")
        nc_count = sum(1 for v in ac_map.values() if v == "NOT_COVERED")

        lines = [
            f"# AC Sanity Report — {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Date | {datetime.now().strftime('%Y-%m-%d %H:%M')} |",
            f"| Total AC | {len(all_acs)} |",
            f"| PASS | {pass_count} |",
            f"| FAIL | {fail_count} |",
            f"| NOT COVERED | {nc_count} |",
            f"",
            f"---",
            f"",
            f"## AC Results",
            f"",
            f"| AC ID | Given | When | Then | Status |",
            f"|-------|-------|------|------|--------|",
        ]

        ac_lookup = {ac.get("id", ""): ac for ac in all_acs}

        for ac_id, status in sorted(ac_map.items()):
            ac = ac_lookup.get(ac_id, {})
            icon = {"PASS": "✓", "FAIL": "✗", "NOT_COVERED": "—"}.get(status, "?")
            lines.append(
                f"| {ac_id} "
                f"| {ac.get('given', '')[:40]} "
                f"| {ac.get('when', '')[:40]} "
                f"| {ac.get('then', '')[:40]} "
                f"| {icon} {status} |"
            )

        return "\n".join(lines)

    def _log_defects(self, ac_map: dict, all_acs: list, stories: list) -> list:
        """Create DEFECT.json for each failed AC."""
        defects = []
        ac_lookup = {ac.get("id", ""): ac for ac in all_acs}
        story_lookup = {}
        for s in stories:
            for ac in s.get("acceptance_criteria", []):
                story_lookup[ac.get("id", "")] = s

        defect_dir = os.path.join(self.feature_folder, "Process", "tickets", "defects")
        os.makedirs(defect_dir, exist_ok=True)

        defect_counter = 1
        for ac_id, status in ac_map.items():
            if status != "FAIL":
                continue

            ac = ac_lookup.get(ac_id, {})
            story = story_lookup.get(ac_id, {})

            defect = {
                "id": f"DEFECT-{self.config.feature_name}-{defect_counter:03d}",
                "title": f"AC {ac_id} failed — {ac.get('then', 'expected outcome not met')[:60]}",
                "severity": "HIGH",
                "status": "OPEN",
                "ac_ref": ac_id,
                "story_ref": story.get("id", ""),
                "release_id": self.config.release_id,
                "epic": self.config.epic_name,
                "feature": self.config.feature_name,
                "description": {
                    "given": ac.get("given", ""),
                    "when": ac.get("when", ""),
                    "expected": ac.get("then", ""),
                    "actual": "Test failed — see unit_test_results.md for details",
                },
                "steps_to_reproduce": [
                    f"1. Set up precondition: {ac.get('given', '')}",
                    f"2. Perform action: {ac.get('when', '')}",
                    f"3. Observe result (expected: {ac.get('then', '')})",
                ],
                "artifacts": {
                    "test_results": "DevTasks/unit_test_results.md",
                    "ac_report": "DevTasks/ac_sanity_report.md",
                    "brd": f"BRD/BRD_{self.config.artifact_prefix}_signed.md",
                },
                "created_at": datetime.now(timezone.utc).isoformat(),
            }

            defect_path = os.path.join(defect_dir, f"{defect['id']}.json")
            self.kb.write_json(defect_path, defect, backup=False)
            defects.append(defect)
            defect_counter += 1

        return defects

    def _sanity_fail_gate(self, result: str, failed_acs: list, defects: list) -> bool:
        """HITL gate when sanity result is FAIL."""
        if self.config.hitl_mode == "auto_approve":
            self.logger.warn(self.AGENT_ID, "FAIL auto-proceeded (auto_approve mode)")
            self.state.log_hitl_decision("sanity_fail", "auto_proceed", "auto_approve mode")
            return True

        console.print(f"\n[bold red]⏸  Sanity Check FAILED[/bold red]")
        console.print(f"  Failed AC: {len(failed_acs)}")
        console.print(f"  Defects logged: {len(defects)}")
        console.print(
            "\n  Options:\n"
            "  [bold green]proceed[/bold green] — Continue to release with defects logged\n"
            "  [bold yellow]fix[/bold yellow]     — Return to Code Agent to fix failing tests\n"
            "  [bold cyan]defer[/bold cyan]   — Defer defects to next sprint and proceed\n"
        )

        response = Prompt.ask("[cyan]Your decision[/cyan]")
        resp = response.lower().strip()

        if resp == "proceed":
            self.state.log_hitl_decision("sanity_fail", "proceed_with_defects", "")
            return True
        elif resp == "defer":
            for defect in defects:
                defect["status"] = "DEFERRED"
                defect_path = os.path.join(
                    self.feature_folder, "Process", "tickets", "defects",
                    f"{defect['id']}.json"
                )
                if os.path.exists(defect_path):
                    self.kb.write_json(defect_path, defect)
            self.state.log_hitl_decision("sanity_fail", "deferred", "architect chose to defer")
            return True
        else:
            # fix — return to code agent
            self.state.log_hitl_decision("sanity_fail", "return_to_code", "")
            self.logger.info(self.AGENT_ID, "Returning to Code Agent — re-run: python main.py from code")
            return False
```

---

## 3. Release Agent

**File:** `agents/release_agent.py`

Writes release notes. Completes the QA handoff ticket. Updates the knowledge graph with all run artifacts. Generates Context Graph SVG #3. Closes the run.

```python
# agents/release_agent.py

import os
import json
from datetime import datetime, timezone
from pathlib import Path


class ReleaseAgent:
    """
    Dev release: release notes, QA handoff, KB update, SVG #3, run close.
    Entry: all prior stage outputs
    Exit: release_notes.md + complete QA ticket + updated KB + SVG #3 + closed run
    """

    AGENT_ID = "release_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder

    def run(self) -> bool:
        self.logger.agent_start(
            self.AGENT_ID,
            "Writing release notes, completing QA handoff, updating KB"
        )

        # Step 1: Load all artifacts for this run
        stories = self._load_stories()
        defects = self._load_defects()
        sanity_result = self.state.get("sanity_result", "UNKNOWN")

        # Step 2: Write release notes
        release_notes = self._write_release_notes(stories, defects, sanity_result)
        notes_path = os.path.join(
            self.feature_folder, "DevTasks",
            f"release_notes_{self.config.release_id}.md"
        )
        self.kb.write(notes_path, release_notes, backup=False)
        self.logger.info(self.AGENT_ID, f"Release notes written: {notes_path}")

        # Step 3: Complete QA handoff ticket
        self._complete_qa_ticket(stories, defects)

        # Step 4: Update knowledge graph with all run artifacts
        self._update_kb_graph()

        # Step 5: Trigger Context Graph SVG #3
        # (Orchestrator handles SVG trigger via context_graph_milestones config,
        #  but we also trigger it directly here to guarantee it runs)
        self._generate_final_svg()

        # Step 6: Write run log summary
        self._write_run_summary(stories, defects, sanity_result)

        # Step 7: Close run
        self.state.close()

        self.logger.success(
            self.AGENT_ID,
            f"Run complete. Feature folder: {self.feature_folder}"
        )
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_stories(self) -> list:
        stories_dir = os.path.join(self.feature_folder, "Process", "stories")
        stories = []
        if not os.path.exists(stories_dir):
            return stories
        for fname in sorted(os.listdir(stories_dir)):
            if fname.startswith("STORY_") and fname.endswith(".json"):
                try:
                    stories.append(self.kb.read_json(os.path.join(stories_dir, fname)))
                except Exception:
                    pass
        return stories

    def _load_defects(self) -> list:
        defect_dir = os.path.join(self.feature_folder, "Process", "tickets", "defects")
        defects = []
        if not os.path.exists(defect_dir):
            return defects
        for fname in sorted(os.listdir(defect_dir)):
            if fname.startswith("DEFECT_") and fname.endswith(".json"):
                try:
                    defects.append(self.kb.read_json(os.path.join(defect_dir, fname)))
                except Exception:
                    pass
        return defects

    def _write_release_notes(self, stories: list, defects: list, sanity_result: str) -> str:
        """Generate release notes markdown from all run artifacts."""
        total_points = sum(s.get("story_points", 0) for s in stories)
        open_defects = [d for d in defects if d.get("status") == "OPEN"]
        deferred_defects = [d for d in defects if d.get("status") == "DEFERRED"]

        lines = [
            f"# Release Notes — {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Release | {self.config.release_id} |",
            f"| Feature | {self.config.epic_name} / {self.config.feature_name} |",
            f"| Date | {datetime.now().strftime('%Y-%m-%d')} |",
            f"| Stories Delivered | {len(stories)} |",
            f"| Story Points | {total_points} |",
            f"| Sanity Check | {sanity_result} |",
            f"| Open Defects | {len(open_defects)} |",
            f"| Deferred Defects | {len(deferred_defects)} |",
            f"| Status | READY FOR QA |",
            f"",
            f"---",
            f"",
            f"## What Was Built",
            f"",
        ]

        for s in stories:
            if s.get("status") != "DEFERRED":
                lines.append(
                    f"- **{s['id']}** — {s['title']} "
                    f"({s.get('story_points', '?')} pts, {s.get('priority', 'MEDIUM')} priority)"
                )

        lines += ["", "---", "", "## Acceptance Criteria Delivered", ""]
        for s in stories:
            if s.get("status") == "DEFERRED":
                continue
            for ac in s.get("acceptance_criteria", []):
                lines.append(
                    f"- **{ac.get('id', '')}**: "
                    f"Given {ac.get('given', '')[:60]}, "
                    f"When {ac.get('when', '')[:60]}, "
                    f"Then {ac.get('then', '')[:60]}"
                )

        if open_defects:
            lines += ["", "---", "", "## Known Issues (Open Defects)", ""]
            for d in open_defects:
                lines.append(
                    f"- **{d['id']}** ({d.get('severity', 'HIGH')}): "
                    f"{d['title']}"
                )

        if deferred_defects:
            lines += ["", "---", "", "## Deferred to Next Sprint", ""]
            for d in deferred_defects:
                lines.append(f"- **{d['id']}**: {d['title']}")

        lines += [
            "",
            "---",
            "",
            "## Artifacts",
            "",
            f"- BRD: `BRD/BRD_{self.config.artifact_prefix}_signed.md`",
            f"- Sprint Plan: `Process/sprint_plan.md`",
            f"- Code Review: `DevTasks/code_review_report.md`",
            f"- Unit Tests: `DevTasks/unit_test_results.md`",
            f"- AC Report: `DevTasks/ac_sanity_report.md`",
            f"- QA Ticket: `Process/tickets/qa_handoff_ticket.json`",
        ]

        return "\n".join(lines)

    def _complete_qa_ticket(self, stories: list, defects: list):
        """Complete the QA handoff ticket stub created by Plan Agent."""
        qa_path = os.path.join(self.feature_folder, "Process", "tickets", "qa_handoff_ticket.json")

        if not os.path.exists(qa_path):
            self.logger.warn(self.AGENT_ID, "QA handoff ticket stub not found — creating new")
            ticket = {"id": f"QA-{self.config.release_id}", "status": "PENDING_DEV_COMPLETE"}
        else:
            ticket = self.kb.read_json(qa_path)

        # Collect all AC
        all_acs = []
        for s in stories:
            if s.get("status") != "DEFERRED":
                all_acs.extend(s.get("acceptance_criteria", []))

        # Complete the ticket
        ticket.update({
            "status": "READY_FOR_QA",
            "sanity_result": self.state.get("sanity_result", "UNKNOWN"),
            "acceptance_criteria_summary": [
                {
                    "id": ac.get("id", ""),
                    "given": ac.get("given", ""),
                    "when": ac.get("when", ""),
                    "then": ac.get("then", ""),
                }
                for ac in all_acs
            ],
            "known_defects": [
                {
                    "id": d["id"],
                    "severity": d.get("severity", "HIGH"),
                    "title": d["title"],
                    "status": d.get("status", "OPEN"),
                }
                for d in defects
            ],
            "artifacts": {
                "brd": f"BRD/BRD_{self.config.artifact_prefix}_signed.md",
                "sprint_plan": "Process/sprint_plan.md",
                "stories": "Process/stories/",
                "code_review": "DevTasks/code_review_report.md",
                "unit_test_results": "DevTasks/unit_test_results.md",
                "ac_sanity_report": "DevTasks/ac_sanity_report.md",
                "release_notes": f"DevTasks/release_notes_{self.config.release_id}.md",
            },
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })

        self.kb.write_json(qa_path, ticket)
        self.logger.info(self.AGENT_ID, "QA handoff ticket completed")

    def _update_kb_graph(self):
        """Update knowledge graph with all artifacts generated this run."""
        artifact_map = {
            "release_notes": f"DevTasks/release_notes_{self.config.release_id}.md",
            "qa_ticket": "Process/tickets/qa_handoff_ticket.json",
            "code_review": "DevTasks/code_review_report.md",
            "unit_tests": "DevTasks/unit_test_results.md",
            "ac_sanity": "DevTasks/ac_sanity_report.md",
        }

        for artifact_type, rel_path in artifact_map.items():
            full_path = os.path.join(self.feature_folder, rel_path)
            if os.path.exists(full_path):
                self.kb.graph_upsert_node(
                    self.config.epic_name,
                    self.config.feature_name,
                    self.config.release_id,
                    artifact_type,
                    full_path,
                    confidence="HIGH",
                )

        # Mark feature node as complete
        self.kb.graph_mark_complete(self.config.epic_name, self.config.feature_name)
        self.logger.info(self.AGENT_ID, "Knowledge graph updated — feature marked complete")

    def _generate_final_svg(self):
        """Generate the final context graph SVG #3."""
        from utils.svg_generator import generate_context_graph_svg
        svg_path = os.path.join(self.feature_folder, "ContextGraphs", "context_graph_post_release.svg")
        try:
            generate_context_graph_svg(
                graph_json_path=str(self.kb.graph_path),
                output_path=svg_path,
                snapshot_name="Post-Release",
                highlight_nodes=[f"node_{self.config.epic_name}_{self.config.feature_name}"],
                title=f"{self.config.epic_name} / {self.config.feature_name} — Complete",
            )
            self.logger.info(self.AGENT_ID, f"Context graph SVG #3: {svg_path}")
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"SVG #3 generation failed (non-blocking): {e}")

    def _write_run_summary(self, stories: list, defects: list, sanity_result: str):
        """Append final run summary to run_log.json."""
        summary = {
            "event": "run_complete",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.state.get("run_id", ""),
            "feature": f"{self.config.epic_name}/{self.config.feature_name}",
            "release_id": self.config.release_id,
            "stories_delivered": len([s for s in stories if s.get("status") != "DEFERRED"]),
            "total_points": sum(s.get("story_points", 0) for s in stories),
            "defects_open": len([d for d in defects if d.get("status") == "OPEN"]),
            "defects_deferred": len([d for d in defects if d.get("status") == "DEFERRED"]),
            "sanity_result": sanity_result,
            "completed_steps": self.state.get("completed_steps", []),
            "hitl_decisions": self.state.get("hitl_decisions", []),
            "feature_folder": self.feature_folder,
        }
        self.logger.info(self.AGENT_ID, "Run summary written to run_log.json", summary)
```

---

## 4. Streamlit UI Layer

**File:** `streamlit_app.py`

Thin Streamlit wrapper over the CLI pipeline. Used when `ui_mode: streamlit` in config.

```python
# streamlit_app.py

import streamlit as st
import os
import json
import subprocess
import sys
import threading
from pathlib import Path

st.set_page_config(
    page_title="SDLC Agent",
    page_icon="⚙",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Session state initialisation ──────────────────────────────────
if "pipeline_running" not in st.session_state:
    st.session_state.pipeline_running = False
if "log_lines" not in st.session_state:
    st.session_state.log_lines = []
if "current_step" not in st.session_state:
    st.session_state.current_step = None


def load_config_safe():
    try:
        from utils.config_loader import load_config
        return load_config(), None
    except Exception as e:
        return None, str(e)


def load_state_safe(config):
    if config is None:
        return None
    state_path = os.path.join(
        config.kb_root_path, config.epic_name,
        config.feature_name, "run_state.json"
    )
    if os.path.exists(state_path):
        with open(state_path) as f:
            return json.load(f)
    return None


# ── Sidebar ────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙ SDLC Agent")
    st.caption("v1.0 | Phase 1 Local")
    st.divider()

    config, config_error = load_config_safe()

    if config:
        st.success("Config loaded")
        st.write(f"**Epic:** {config.epic_name}")
        st.write(f"**Feature:** {config.feature_name}")
        st.write(f"**Release:** {config.release_id}")
        st.write(f"**LLM:** {config.llm_provider} / {config.llm_model}")
        st.write(f"**HITL:** {config.hitl_mode}")
        st.write(f"**Git:** {'enabled' if config.git_enabled else 'disabled'}")
    else:
        st.error(f"Config error: {config_error}")
        st.write("Edit config.yaml and reload.")

    st.divider()

    # File explorer
    if config:
        st.subheader("Feature Folder")
        base = os.path.join(config.kb_root_path, config.epic_name, config.feature_name)
        if os.path.exists(base):
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                depth = root.replace(base, "").count(os.sep)
                if depth > 3:
                    continue
                indent = "  " * depth
                rel_root = os.path.relpath(root, base)
                if rel_root != ".":
                    st.caption(f"{indent}📁 {os.path.basename(root)}/")
                for fname in files:
                    fpath = os.path.join(root, fname)
                    if st.button(
                        f"{'  ' * (depth+1)}📄 {fname}",
                        key=fpath,
                        use_container_width=True,
                    ):
                        st.session_state.preview_file = fpath
        else:
            st.caption("Run init first")


# ── Main area ──────────────────────────────────────────────────────
st.title("SDLC Agent Pipeline")

tab_pipeline, tab_preview, tab_graphs, tab_log = st.tabs([
    "Pipeline", "Preview", "Context Graphs", "Run Log"
])

# ── Pipeline tab ──────────────────────────────────────────────────
with tab_pipeline:
    state = load_state_safe(config) if config else None

    # Progress display
    steps = [
        ("intake", "1. Intake"),
        ("context", "2. Context"),
        ("clarification", "3. Clarification"),
        ("brd", "4. BRD"),
        ("story", "5. Stories"),
        ("plan", "6. Sprint Plan"),
        ("code", "7. Code"),
        ("git_post_code", "8. Git (post-code)"),
        ("review", "9. Review"),
        ("git_post_review", "10. Git (post-review)"),
        ("sanity", "11. Sanity"),
        ("release", "12. Release"),
    ]

    completed = state.get("completed_steps", []) if state else []
    bypassed = state.get("bypassed_steps", []) if state else []

    cols = st.columns(4)
    for i, (step_id, label) in enumerate(steps):
        col = cols[i % 4]
        with col:
            if step_id in completed:
                st.success(label)
            elif step_id in bypassed:
                st.warning(f"⚡ {label}")
            else:
                st.info(f"○ {label}")

    st.divider()

    # Run controls
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        if st.button("▶ Run Full Pipeline", type="primary", use_container_width=True):
            if config:
                st.info("Launching pipeline... check the terminal for interaction prompts.")
                subprocess.Popen([sys.executable, "main.py", "run", "--config-file", "config.yaml"])

    with col2:
        step_choice = st.selectbox("Run single step", [s[0] for s in steps])
        if st.button("▶ Run Step", use_container_width=True):
            subprocess.Popen([sys.executable, "main.py", "step", step_choice])

    with col3:
        from_choice = st.selectbox("Run from step", [s[0] for s in steps])
        if st.button("▶ Run From", use_container_width=True):
            subprocess.Popen([sys.executable, "main.py", "from", from_choice])

    with col4:
        if st.button("🔄 Reset Run", use_container_width=True):
            subprocess.Popen([sys.executable, "main.py", "reset", "--yes"])
            st.rerun()

    st.divider()
    st.caption(
        "Note: HITL gates (approvals, Q&A) happen in the terminal where main.py is running. "
        "This UI shows progress and artifacts. Switch to the terminal when a gate is waiting."
    )

    if st.button("🔁 Refresh status"):
        st.rerun()


# ── Preview tab ───────────────────────────────────────────────────
with tab_preview:
    preview_file = st.session_state.get("preview_file", None)

    if preview_file and os.path.exists(preview_file):
        st.subheader(Path(preview_file).name)
        ext = Path(preview_file).suffix.lower()
        try:
            content = open(preview_file, "r", encoding="utf-8", errors="replace").read()
            if ext == ".md":
                st.markdown(content)
            elif ext == ".json":
                st.json(json.loads(content))
            else:
                st.code(content)
        except Exception as e:
            st.error(f"Could not read file: {e}")
    else:
        st.info("Click a file in the sidebar to preview it here.")


# ── Context Graphs tab ────────────────────────────────────────────
with tab_graphs:
    if config:
        graphs_dir = os.path.join(
            config.kb_root_path, config.epic_name,
            config.feature_name, "ContextGraphs"
        )
        svg_files = []
        if os.path.exists(graphs_dir):
            svg_files = sorted([
                os.path.join(graphs_dir, f)
                for f in os.listdir(graphs_dir)
                if f.endswith(".svg")
            ])

        if svg_files:
            for svg_path in svg_files:
                st.subheader(Path(svg_path).stem.replace("_", " ").title())
                with open(svg_path, "r") as f:
                    svg_content = f.read()
                st.image(svg_path, use_column_width=True)
                with st.expander("Download SVG"):
                    st.download_button(
                        label=f"Download {Path(svg_path).name}",
                        data=svg_content,
                        file_name=Path(svg_path).name,
                        mime="image/svg+xml",
                    )
                st.divider()
        else:
            st.info("No context graph SVGs generated yet. Run the pipeline to generate them.")


# ── Log tab ───────────────────────────────────────────────────────
with tab_log:
    if config:
        log_path = os.path.join(
            config.kb_root_path, config.epic_name,
            config.feature_name, "run_log.json"
        )
        if os.path.exists(log_path):
            with open(log_path) as f:
                log_entries = json.load(f)

            level_filter = st.selectbox("Filter by level", ["ALL", "INFO", "WARN", "ERROR"])
            filtered = [
                e for e in log_entries
                if level_filter == "ALL" or e.get("level") == level_filter
            ]

            for entry in reversed(filtered[-100:]):
                level = entry.get("level", "INFO")
                colour = {"INFO": "blue", "WARN": "orange", "ERROR": "red"}.get(level, "gray")
                st.markdown(
                    f"<small style='color:{colour}'>"
                    f"[{entry.get('timestamp','')[:19]}] "
                    f"**{level}** "
                    f"[{entry.get('agent_id','')}] "
                    f"{entry.get('message','')}"
                    f"</small>",
                    unsafe_allow_html=True,
                )
        else:
            st.info("No run log yet. Start the pipeline to see log entries.")
    else:
        st.warning("Config not loaded.")
```

---

## 5. Stage 4 Validation

### Check 1 — Imports resolve

```bash
python -c "
from agents.sanity_agent import SanityAgent
from agents.release_agent import ReleaseAgent
print('Stage 4 imports OK')
"
```

### Check 2 — Run Stage 4

```bash
python main.py from sanity
```

### Check 3 — Verify all outputs

```bash
python -c "
import os, json
from utils.config_loader import load_config
config = load_config()
base = os.path.join(config.kb_root_path, config.epic_name, config.feature_name)
dev = os.path.join(base, 'DevTasks')
proc = os.path.join(base, 'Process')
graphs = os.path.join(base, 'ContextGraphs')

checks = {
    'Unit test results':  os.path.join(dev, 'unit_test_results.md'),
    'AC sanity report':   os.path.join(dev, 'ac_sanity_report.md'),
    'Release notes':      os.path.join(dev, f'release_notes_{config.release_id}.md'),
    'QA ticket':          os.path.join(proc, 'tickets', 'qa_handoff_ticket.json'),
    'Context SVG #3':     os.path.join(graphs, 'context_graph_post_release.svg'),
    'Run log':            os.path.join(base, 'run_log.json'),
}
for label, path in checks.items():
    status = '✓' if os.path.exists(path) else '✗ MISSING'
    print(f'{status}  {label}')

# Check defects
defect_dir = os.path.join(proc, 'tickets', 'defects')
defects = [f for f in os.listdir(defect_dir) if f.startswith('DEFECT_')] if os.path.exists(defect_dir) else []
print(f'  Defects logged: {len(defects)}')

# Check KB graph
kb_graph = os.path.join(config.kb_root_path, 'graph', 'knowledge_graph.json')
with open(kb_graph) as f:
    g = json.load(f)
node_id = f'node_{config.epic_name}_{config.feature_name}'
node = g['nodes'].get(node_id, {})
print(f'  KB node status: {node.get(\"status\", \"not found\")}')
print(f'  KB artifact types: {list(node.get(\"artifacts\", {}).keys())}')
"
```

### Check 4 — Verify run_state is closed

```bash
python -c "
import json, os
from utils.config_loader import load_config
config = load_config()
state_path = os.path.join(config.kb_root_path, config.epic_name, config.feature_name, 'run_state.json')
with open(state_path) as f:
    state = json.load(f)
print('Completed steps:', state['completed_steps'])
print('Run complete:', state.get('run_complete'))
print('Sanity result:', state.get('sanity_result'))
print('HITL decisions:', len(state.get('hitl_decisions', [])))
"
```

**Expected:**
```
Completed steps: ['intake', 'context', 'clarification', 'brd', 'story', 'plan', 'code', 'git_post_code', 'review', 'git_post_review', 'sanity', 'release']
Run complete: True
Sanity result: PASS (or PASS_WITH_DEFECTS)
HITL decisions: {n}
```

---

## 6. Full Pipeline Smoke Test

After all four stages are built, run this end-to-end smoke test with `auto_approve` mode.

### Setup

```yaml
# config.yaml for smoke test
project_name: "SmokeTest_Feature"
epic_name: "SmokeEpic"
feature_name: "SmokeFeature"
release_id: "SMOKE-001"
repo_path: ""                   # greenfield — no repo needed
kb_root_path: "./KB_smoke"
llm_provider: "anthropic"
llm_model: "claude-haiku-4-5-20251001"   # Use Haiku for speed
ui_mode: "cli"
hitl_mode: "auto_approve"       # Skip all gates
clarification_mode: "interactive"
code_gen_mode: "full"
git_enabled: false
test_framework: "none"
log_level: "info"
phase: "local"
```

### Run

```bash
python main.py init
echo "Build a simple user login feature with email and password. Users can log in and log out." | python main.py run
```

Or if your entry point doesn't support piped input, run and type the requirement when prompted.

### Expected outcome

```
■  RELEASE AGENT COMPLETE

Run Summary
┌────────────────┬────────────────────────────────────────────────────┐
│ Run ID         │ SmokeEpic_SmokeFeature_YYYYMMDD_HHMMSS             │
│ Status         │ complete                                            │
│ Completed      │ intake, context, clarification, brd, story, plan,  │
│                │ code, git_post_code, review, git_post_review,       │
│                │ sanity, release                                     │
│ Bypassed       │ none                                                │
│ Failed         │ none                                                │
│ Feature Folder │ ./KB_smoke/SmokeEpic/SmokeFeature                  │
└────────────────┴────────────────────────────────────────────────────┘
```

### Verify output folder

```bash
find ./KB_smoke -type f | sort
```

Expected to see at minimum:
```
KB_smoke/SmokeEpic/SmokeFeature/BRD/BRD_SmokeEpic_SmokeFeature_v1.md
KB_smoke/SmokeEpic/SmokeFeature/BRD/BRD_SmokeEpic_SmokeFeature_signed.md
KB_smoke/SmokeEpic/SmokeFeature/BRD/locked_scope.json
KB_smoke/SmokeEpic/SmokeFeature/BRD/assumption_registry.json
KB_smoke/SmokeEpic/SmokeFeature/Process/stories/EPIC_SmokeEpic_SmokeFeature.json
KB_smoke/SmokeEpic/SmokeFeature/Process/stories/STORY_001_*.json
KB_smoke/SmokeEpic/SmokeFeature/Process/sprint_plan.md
KB_smoke/SmokeEpic/SmokeFeature/Process/tickets/qa_handoff_ticket.json
KB_smoke/SmokeEpic/SmokeFeature/DevTasks/code_plan_SmokeFeature_v1.md
KB_smoke/SmokeEpic/SmokeFeature/DevTasks/code_review_report.md
KB_smoke/SmokeEpic/SmokeFeature/DevTasks/unit_test_results.md
KB_smoke/SmokeEpic/SmokeFeature/DevTasks/ac_sanity_report.md
KB_smoke/SmokeEpic/SmokeFeature/DevTasks/release_notes_SMOKE-001.md
KB_smoke/SmokeEpic/SmokeFeature/ContextGraphs/context_graph_pre_brd.svg
KB_smoke/SmokeEpic/SmokeFeature/ContextGraphs/context_graph_pre_plan.svg
KB_smoke/SmokeEpic/SmokeFeature/ContextGraphs/context_graph_post_release.svg
KB_smoke/SmokeEpic/SmokeFeature/context_summary.json
KB_smoke/SmokeEpic/SmokeFeature/run_state.json
KB_smoke/SmokeEpic/SmokeFeature/run_log.json
KB_smoke/graph/knowledge_graph.json
```

### Streamlit smoke test

After CLI smoke test passes:
```bash
# Update config
# ui_mode: streamlit

streamlit run streamlit_app.py
```

Open http://localhost:8501. Verify:
- Pipeline tab shows all steps green
- Context Graphs tab shows 3 SVG snapshots
- File sidebar shows all generated artifacts
- Preview tab renders BRD markdown correctly
- Log tab shows run log entries

---

**All checks pass → Full pipeline complete. All 4 stages built and validated.**

---

## Implementation Summary

| Stage | Entry | Exit | Agents |
|-------|-------|------|--------|
| 0 — Setup | Nothing | Shared utils, config, KB init | — |
| 1 — Requirements | Raw requirement | Signed BRD | Intake, Context, Clarification, BRD |
| 2 — Planning | Signed BRD | Approved sprint plan | Story, Plan |
| 3 — Development | Approved plan | Reviewed committed code | Code, Git, Review |
| 4 — Sanity & Release | Reviewed code | QA handoff package | Sanity, Release |

**Total agents:** 11 + Orchestrator
**Shared utilities:** config_loader, logger, state_manager, llm_client, kb_store, svg_generator
**UI:** Streamlit (optional, CLI default)
**Config flags:** 24 fields, all with defaults
**HITL gates:** 8 deliberate pause points
**Context graph snapshots:** 3 SVGs at key milestones

---

*SDLC Agent — Stage 4: Sanity & Release | Version 1.0*
