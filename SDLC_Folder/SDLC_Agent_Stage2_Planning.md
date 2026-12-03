# SDLC Agent — Stage 2: Planning

**Version 1.0 | Phase 1 — Local POC**
*Entry: Signed BRD → Exit: Architect-approved sprint plan stored in KB*

---

## Table of Contents

1. [Stage Overview](#1-stage-overview)
2. [Story Agent](#2-story-agent)
3. [Plan Agent](#3-plan-agent)
4. [Stage 2 Validation](#4-stage-2-validation)

---

## 1. Stage Overview

**Entry condition:** Stage 1 complete. `run_state.json` has `brd_signed_flag: true`.

**Exit condition:**
- `EPIC_{epic}_{feature}.json` written to `Process/stories/`
- `STORY_{id}_{title}.json` written for every user journey in the BRD
- `TASK_{id}_{title}.json` written for every subtask
- `dependency_map.json` written to `Process/`
- `sprint_plan.md` written to `Process/`
- `qa_handoff_ticket.json` stub written to `Process/tickets/`
- Context Graph SVG #2 generated
- `run_state.json` has `plan_approved_flag: true`

**Agents in this stage:**
```
Story Agent    ← BRD → Epic / Stories / Subtasks / AC / Estimates
Plan Agent     ← Stories → Sprint plan / Critical path / SVG #2
```

**New files created:**
```
agents/
  ├── story_agent.py
  └── plan_agent.py
```

---

## 2. Story Agent

**File:** `agents/story_agent.py`

Reads the signed BRD. Decomposes every user journey into User Stories with AC. Creates subtasks. Estimates story points. Maps dependencies. Prioritises. Thinks like a Senior Product Owner running a grooming session.

```python
# agents/story_agent.py

import json
import os
import re
from pathlib import Path
from datetime import datetime, timezone


class StoryAgent:
    """
    Epic / Story / Subtask decomposition with AC, estimates, and dependencies.
    Entry: signed BRD
    Exit: EPIC.json, STORY.json files, TASK.json files, dependency_map.json
    """

    AGENT_ID = "story_agent"

    SYSTEM_PROMPT = """You are a Senior Product Owner running a backlog grooming session.
You think in user value, not technical tasks. You write stories that are:
- Independent: deliverable without depending on another story being complete
- Negotiable: scope can be adjusted without losing the core value
- Valuable: each story delivers something a user can benefit from
- Estimable: clear enough that a developer can size it
- Small: completable within one sprint
- Testable: has clear acceptance criteria in Given/When/Then format

You never leave a story without acceptance criteria.
You never accept a story over 8 points without splitting it.
You always think about error paths, edge cases, and unhappy paths.
Respond ONLY with valid JSON."""

    # Fibonacci story point scale with complexity signals
    POINT_GUIDE = {
        1: "Config or copy change only. No logic change.",
        2: "Simple UI change or minor logic tweak. Existing patterns only.",
        3: "New function following existing pattern. One service touched.",
        5: "New API integration or new data field. Two services touched.",
        8: "New service or complex business logic. Multiple systems touched.",
        13: "FLAG FOR SPLITTING. Too large — unclear scope or multiple concerns.",
    }

    def __init__(self, config, kb, logger, state, llm, feature_folder):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        self._story_counter = 0
        self._task_counter = 0

    def run(self) -> bool:
        self.logger.agent_start(
            self.AGENT_ID,
            "Decomposing BRD into Epic, Stories, Subtasks with AC and estimates"
        )

        # Step 1: Prerequisite check
        if not self.state.get("brd_signed_flag"):
            self.logger.error(self.AGENT_ID, "BRD not signed. Complete Stage 1 first.")
            return False

        # Step 2: Load signed BRD
        brd_content = self._load_signed_brd()
        if not brd_content:
            self.logger.error(self.AGENT_ID, "Signed BRD not found.")
            return False

        # Step 3: Extract structured BRD data
        brd_data = self._parse_brd(brd_content)

        # Step 4: Generate Epic definition
        epic = self._generate_epic(brd_data)
        epic_path = os.path.join(
            self.feature_folder, "Process", "stories",
            f"EPIC_{self.config.epic_name}_{self.config.feature_name}.json"
        )
        self.kb.write_json(epic_path, epic)
        self.logger.info(self.AGENT_ID, f"Epic written: {epic_path}")

        # Step 5: Generate User Stories
        stories = self._generate_stories(brd_data)
        story_paths = []
        for story in stories:
            safe_title = re.sub(r'[^a-zA-Z0-9_]', '_', story['title'])[:40]
            story_path = os.path.join(
                self.feature_folder, "Process", "stories",
                f"STORY_{story['id']}_{safe_title}.json"
            )
            self.kb.write_json(story_path, story)
            story_paths.append(story_path)
        self.logger.info(self.AGENT_ID, f"Written {len(stories)} stories")

        # Step 6: Generate Subtasks
        all_tasks = []
        for story in stories:
            tasks = self._generate_subtasks(story, brd_data)
            for task in tasks:
                safe_title = re.sub(r'[^a-zA-Z0-9_]', '_', task['title'])[:40]
                task_path = os.path.join(
                    self.feature_folder, "Process", "subtasks",
                    f"TASK_{task['id']}_{safe_title}.json"
                )
                self.kb.write_json(task_path, task)
                all_tasks.append(task)
        self.logger.info(self.AGENT_ID, f"Written {len(all_tasks)} subtasks")

        # Step 7: Build dependency map
        dep_map = self._build_dependency_map(stories)
        dep_path = os.path.join(self.feature_folder, "Process", "dependency_map.json")
        self.kb.write_json(dep_path, dep_map)

        # Step 8: Coverage gap check — every BRD journey has a story
        self._check_coverage(brd_data, stories)

        # Step 9: Update KB graph
        for path in story_paths:
            self.kb.graph_upsert_node(
                self.config.epic_name,
                self.config.feature_name,
                self.config.release_id,
                "story",
                path,
                confidence="HIGH",
            )

        # Step 10: Update state
        self.state.update({
            "stories_complete": True,
            "story_count": len(stories),
            "task_count": len(all_tasks),
            "total_story_points": sum(s.get("story_points", 0) for s in stories),
        })

        self.logger.info(
            self.AGENT_ID,
            f"Stories: {len(stories)}, Tasks: {len(all_tasks)}, "
            f"Total points: {self.state.get('total_story_points')}"
        )
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_signed_brd(self) -> str:
        """Load the signed BRD markdown file."""
        brd_dir = os.path.join(self.feature_folder, "BRD")
        if not os.path.exists(brd_dir):
            return ""
        for fname in os.listdir(brd_dir):
            if fname.endswith("_signed.md"):
                return self.kb.read(os.path.join(brd_dir, fname))
        # Fall back to latest versioned BRD if signed copy missing
        versions = sorted([f for f in os.listdir(brd_dir) if f.endswith(".md") and "_v" in f])
        if versions:
            return self.kb.read(os.path.join(brd_dir, versions[-1]))
        return ""

    def _parse_brd(self, brd_content: str) -> dict:
        """
        Use LLM to extract structured data from BRD markdown.
        Returns dict with journeys, business rules, actors, AC, dependencies.
        """
        user_prompt = f"""Extract structured data from this BRD document.

BRD CONTENT:
{brd_content[:6000]}

Return JSON:
{{
  "feature_summary": "one sentence",
  "actors": ["actor1", "actor2"],
  "journeys": [
    {{
      "name": "journey name",
      "actor": "who performs this journey",
      "trigger": "what starts this journey",
      "happy_path_steps": ["step 1", "step 2"],
      "error_paths": ["what can go wrong"],
      "edge_cases": ["boundary conditions"],
      "business_rules": ["rules that apply to this journey"]
    }}
  ],
  "business_rules": [
    {{
      "id": "BR-001",
      "statement": "plain English rule",
      "condition": "when this",
      "outcome": "then this"
    }}
  ],
  "acceptance_criteria": [
    {{
      "id": "AC-001",
      "given": "precondition",
      "when": "action",
      "then": "expected outcome"
    }}
  ],
  "dependencies": ["dep1", "dep2"],
  "channels": ["web", "mobile", "api"]
}}"""

        try:
            return self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt, max_tokens=4096)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"BRD parse failed: {e}")
            return {"journeys": [], "business_rules": [], "actors": [], "acceptance_criteria": []}

    def _generate_epic(self, brd_data: dict) -> dict:
        """Generate the Epic definition JSON."""
        return {
            "id": f"EPIC-{self.config.epic_name}-{self.config.feature_name}",
            "title": f"{self.config.feature_name} — {brd_data.get('feature_summary', '')}",
            "epic_name": self.config.epic_name,
            "feature_name": self.config.feature_name,
            "release_id": self.config.release_id,
            "goal": brd_data.get("feature_summary", ""),
            "actors": brd_data.get("actors", []),
            "channels": brd_data.get("channels", []),
            "total_journeys": len(brd_data.get("journeys", [])),
            "dependencies": brd_data.get("dependencies", []),
            "definition_of_done": [
                "All stories within this epic are DONE",
                "All acceptance criteria pass",
                "Code review approved",
                "Unit tests pass",
                "QA handoff ticket created",
            ],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "brd_reference": f"BRD_{self.config.artifact_prefix}_signed.md",
        }

    def _generate_stories(self, brd_data: dict) -> list:
        """Generate one or more User Stories per BRD journey."""
        stories = []
        journeys = brd_data.get("journeys", [])

        if not journeys:
            self.logger.warn(self.AGENT_ID, "No journeys found in BRD — generating one default story")
            journeys = [{"name": "Main feature flow", "actor": "User",
                        "trigger": "Feature is accessed", "happy_path_steps": [],
                        "error_paths": [], "edge_cases": [], "business_rules": []}]

        for journey in journeys:
            story_list = self._journey_to_stories(journey, brd_data)
            stories.extend(story_list)

        return stories

    def _journey_to_stories(self, journey: dict, brd_data: dict) -> list:
        """Convert one journey into one or more User Stories using LLM."""
        self._story_counter += 1
        story_id = f"STORY-{self._story_counter:03d}"

        # Find relevant ACs from BRD for this journey
        relevant_acs = [
            ac for ac in brd_data.get("acceptance_criteria", [])
        ][:5]  # Limit per story call

        user_prompt = f"""Convert this user journey into User Stories following INVEST principles.

JOURNEY:
{json.dumps(journey, indent=2)}

RELEVANT ACCEPTANCE CRITERIA FROM BRD:
{json.dumps(relevant_acs, indent=2)}

STORY POINT GUIDE:
{json.dumps(self.POINT_GUIDE, indent=2)}

EPIC: {self.config.epic_name} / {self.config.feature_name}
RELEASE: {self.config.release_id}

Return a JSON array of stories. Usually 1 story per journey, but split if > 8 points.
Each story:
{{
  "id": "{story_id}",
  "title": "Short descriptive title (max 60 chars)",
  "as_a": "actor type",
  "i_want": "goal/desire",
  "so_that": "business value/benefit",
  "story_points": 3,
  "priority": "CRITICAL | HIGH | MEDIUM | LOW",
  "acceptance_criteria": [
    {{
      "id": "AC-{story_id}-001",
      "given": "precondition",
      "when": "action taken",
      "then": "expected outcome"
    }}
  ],
  "journey_ref": "{journey.get('name', '')}",
  "channels": [],
  "dependencies": [],
  "notes": ""
}}

RULES:
- Every story MUST have at least 2 acceptance criteria
- Cover the happy path AND at least one error path
- Story points must follow the guide above
- Stories > 8 points must be split into two stories
- Priority: CRITICAL = blocks other stories, HIGH = core feature, MEDIUM = enhancement, LOW = nice to have"""

        try:
            result = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
            if isinstance(result, dict):
                result = [result]
            # Add release_id and created_at to each story
            for s in result:
                s["release_id"] = self.config.release_id
                s["created_at"] = datetime.now(timezone.utc).isoformat()
                s["epic_ref"] = f"EPIC-{self.config.epic_name}-{self.config.feature_name}"
                s["status"] = "TODO"
            return result
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Story generation failed for journey '{journey.get('name')}': {e}")
            # Return minimal fallback story
            return [{
                "id": story_id,
                "title": f"Implement {journey.get('name', 'feature')}",
                "as_a": journey.get("actor", "User"),
                "i_want": "the feature to work as described",
                "so_that": "I can complete my goal",
                "story_points": 5,
                "priority": "HIGH",
                "acceptance_criteria": [
                    {
                        "id": f"AC-{story_id}-001",
                        "given": "I am on the feature",
                        "when": "I perform the main action",
                        "then": "The expected outcome occurs",
                    }
                ],
                "journey_ref": journey.get("name", ""),
                "release_id": self.config.release_id,
                "status": "TODO",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }]

    def _generate_subtasks(self, story: dict, brd_data: dict) -> list:
        """Break a story into dev-ready subtasks. Max 4h each."""
        user_prompt = f"""Break this User Story into developer subtasks.

STORY:
{json.dumps(story, indent=2)}

RULES:
- Each subtask should take a developer no more than half a day (4h)
- Cover all layers needed: backend logic, frontend/UI, API, data model, unit tests
- Only include layers that are actually needed for this story
- Each subtask title must be specific and actionable
- Use the acceptance criteria to determine what needs to be built

Return JSON array:
[
  {{
    "id": "TASK-{story['id']}-001",
    "title": "Specific actionable task description",
    "type": "backend | frontend | api | data_model | config | unit_test | integration",
    "story_ref": "{story['id']}",
    "estimated_hours": 4,
    "ac_refs": ["AC ids this task satisfies"],
    "description": "What exactly to build",
    "definition_of_done": "How to know this task is complete"
  }}
]"""

        try:
            tasks = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
            if not isinstance(tasks, list):
                tasks = [tasks]
            for task in tasks:
                self._task_counter += 1
                task["release_id"] = self.config.release_id
                task["status"] = "TODO"
                task["created_at"] = datetime.now(timezone.utc).isoformat()
            return tasks
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Subtask generation failed for {story['id']}: {e}")
            self._task_counter += 1
            return [{
                "id": f"TASK-{story['id']}-001",
                "title": f"Implement {story['title']}",
                "type": "backend",
                "story_ref": story["id"],
                "estimated_hours": 4,
                "ac_refs": [],
                "description": "Implement as described in story",
                "definition_of_done": "Story AC passes",
                "release_id": self.config.release_id,
                "status": "TODO",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }]

    def _build_dependency_map(self, stories: list) -> dict:
        """
        Build dependency map between stories.
        Detects blocking relationships from story dependency fields.
        Uses NetworkX for graph representation.
        """
        import networkx as nx

        G = nx.DiGraph()
        for story in stories:
            G.add_node(story["id"], title=story["title"], points=story.get("story_points", 0))

        # Add explicit dependencies from story data
        edges = []
        for story in stories:
            for dep in story.get("dependencies", []):
                # dep is a story ID or title reference
                matching = [s["id"] for s in stories if s["id"] == dep or dep in s["title"]]
                for match in matching:
                    if match != story["id"]:
                        G.add_edge(match, story["id"])
                        edges.append({"from": match, "to": story["id"], "type": "BLOCKS"})

        # Detect critical path (longest path)
        critical_path = []
        try:
            if G.nodes:
                critical_path = list(nx.dag_longest_path(G))
        except Exception:
            pass

        return {
            "stories": [
                {
                    "id": s["id"],
                    "title": s["title"],
                    "points": s.get("story_points", 0),
                    "priority": s.get("priority", "MEDIUM"),
                    "blocks": [e["to"] for e in edges if e["from"] == s["id"]],
                    "blocked_by": [e["from"] for e in edges if e["to"] == s["id"]],
                    "on_critical_path": s["id"] in critical_path,
                }
                for s in stories
            ],
            "edges": edges,
            "critical_path": critical_path,
            "total_points": sum(s.get("story_points", 0) for s in stories),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    def _check_coverage(self, brd_data: dict, stories: list):
        """
        Coverage gap check — every BRD journey should have at least one story.
        Logs warnings for uncovered journeys.
        """
        journeys = brd_data.get("journeys", [])
        story_journey_refs = {s.get("journey_ref", "") for s in stories}

        for journey in journeys:
            if journey["name"] not in story_journey_refs:
                self.logger.warn(
                    self.AGENT_ID,
                    f"Coverage gap: Journey '{journey['name']}' has no story"
                )
```

---

## 3. Plan Agent

**File:** `agents/plan_agent.py`

Builds the sprint plan from all stories. Applies capacity. Calculates critical path. Flags risks. Creates QA handoff stub. Triggers Context Graph SVG #2. HITL gate for Architect approval.

```python
# agents/plan_agent.py

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

console = Console()


class PlanAgent:
    """
    Sprint plan generation from story list.
    Entry: all STORY.json files + dependency_map.json
    Exit: sprint_plan.md + qa_handoff_ticket.json stub + SVG #2
    """

    AGENT_ID = "plan_agent"

    SYSTEM_PROMPT = """You are an experienced Scrum Master running sprint planning.
You build realistic plans based on actual capacity — not wishful thinking.
You surface risks clearly and early. You know that a plan with risks called out
is better than a plan that hides them. You always identify the critical path.
You never commit to more than capacity allows."""

    # Default capacity — overridable via config
    DEFAULT_VELOCITY = 20       # story points per sprint
    DEFAULT_SPRINT_DAYS = 14    # two-week sprint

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
            "Building sprint plan from stories, estimates, and dependency map"
        )

        # Step 1: Prerequisite check
        if not self.state.get("stories_complete"):
            self.logger.error(self.AGENT_ID, "Stories not complete. Run Story Agent first.")
            return False

        # Step 2: Load all story files
        stories = self._load_stories()
        if not stories:
            self.logger.error(self.AGENT_ID, "No story files found in Process/stories/")
            return False

        self.logger.info(self.AGENT_ID, f"Loaded {len(stories)} stories")

        # Step 3: Load dependency map
        dep_map = self._load_dependency_map()

        # Step 4: Load subtasks for effort detail
        tasks = self._load_tasks()
        self.logger.info(self.AGENT_ID, f"Loaded {len(tasks)} subtasks")

        # Step 5: Generate sprint plan
        plan_md = self._generate_plan(stories, dep_map, tasks)

        # Step 6: Write sprint plan
        plan_path = os.path.join(self.feature_folder, "Process", "sprint_plan.md")
        self.kb.write(plan_path, plan_md, backup=False)
        self.logger.info(self.AGENT_ID, f"Sprint plan written: {plan_path}")

        # Step 7: Write QA handoff ticket stub
        qa_ticket = self._create_qa_ticket_stub(stories)
        qa_path = os.path.join(
            self.feature_folder, "Process", "tickets", "qa_handoff_ticket.json"
        )
        self.kb.write_json(qa_path, qa_ticket)

        # Step 8: Update KB graph
        self.kb.graph_upsert_node(
            self.config.epic_name,
            self.config.feature_name,
            self.config.release_id,
            "sprint_plan",
            plan_path,
            confidence="HIGH",
        )

        # Step 9: HITL — Architect approves plan
        approved = self._plan_approval_gate(plan_path, stories, dep_map)
        if not approved:
            self.logger.info(self.AGENT_ID, "Re-running plan after Architect feedback")
            return self.run()

        # Step 10: Update state
        self.state.update({
            "plan_approved_flag": True,
            "sprint_plan_path": plan_path,
        })

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_stories(self) -> list:
        """Load all STORY JSON files from Process/stories/."""
        stories_dir = os.path.join(self.feature_folder, "Process", "stories")
        stories = []
        if not os.path.exists(stories_dir):
            return stories
        for fname in sorted(os.listdir(stories_dir)):
            if fname.startswith("STORY_") and fname.endswith(".json"):
                try:
                    data = self.kb.read_json(os.path.join(stories_dir, fname))
                    stories.append(data)
                except Exception as e:
                    self.logger.warn(self.AGENT_ID, f"Could not read {fname}: {e}")
        return stories

    def _load_dependency_map(self) -> dict:
        dep_path = os.path.join(self.feature_folder, "Process", "dependency_map.json")
        if os.path.exists(dep_path):
            return self.kb.read_json(dep_path)
        return {"stories": [], "edges": [], "critical_path": [], "total_points": 0}

    def _load_tasks(self) -> list:
        tasks_dir = os.path.join(self.feature_folder, "Process", "subtasks")
        tasks = []
        if not os.path.exists(tasks_dir):
            return tasks
        for fname in sorted(os.listdir(tasks_dir)):
            if fname.startswith("TASK_") and fname.endswith(".json"):
                try:
                    tasks.append(self.kb.read_json(os.path.join(tasks_dir, fname)))
                except Exception:
                    pass
        return tasks

    def _generate_plan(self, stories: list, dep_map: dict, tasks: list) -> str:
        """Generate the sprint plan markdown document."""

        total_points = dep_map.get("total_points", sum(s.get("story_points", 0) for s in stories))
        critical_path = dep_map.get("critical_path", [])
        velocity = getattr(self.config, "sprint_velocity", self.DEFAULT_VELOCITY)
        sprints_needed = max(1, -(-total_points // velocity))  # ceiling division

        # Sort stories: critical path first, then by priority, then by points ascending
        priority_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
        sorted_stories = sorted(
            stories,
            key=lambda s: (
                0 if s["id"] in critical_path else 1,
                priority_order.get(s.get("priority", "MEDIUM"), 2),
                s.get("story_points", 5),
            )
        )

        # Identify risks
        risks = self._identify_risks(stories, dep_map, tasks)

        # Get task summary per story
        task_map = {}
        for task in tasks:
            story_ref = task.get("story_ref", "")
            if story_ref not in task_map:
                task_map[story_ref] = []
            task_map[story_ref].append(task)

        # Build markdown
        date_str = datetime.now().strftime("%Y-%m-%d")
        lines = [
            f"# Sprint Plan — {self.config.epic_name} / {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Release | {self.config.release_id} |",
            f"| Generated | {date_str} |",
            f"| Total Stories | {len(stories)} |",
            f"| Total Story Points | {total_points} |",
            f"| Sprint Velocity | {velocity} points |",
            f"| Sprints Required | {sprints_needed} |",
            f"| Status | DRAFT — Pending Architect Approval |",
            f"",
            f"---",
            f"",
            f"## Sprint Goal",
            f"",
            f"Deliver the {self.config.feature_name} feature for "
            f"{self.config.epic_name} — "
            f"all stories complete, all AC verified, QA handoff package ready.",
            f"",
            f"---",
            f"",
            f"## Critical Path",
            f"",
        ]

        if critical_path:
            lines.append("Stories on the critical path — these must be delivered in order:")
            for sid in critical_path:
                matching = [s for s in stories if s["id"] == sid]
                if matching:
                    s = matching[0]
                    lines.append(f"  **{sid}** → {s['title']} ({s.get('story_points', '?')} pts)")
        else:
            lines.append("No blocking dependencies detected — all stories can be worked in parallel.")

        lines += [
            "",
            "---",
            "",
            "## Story Breakdown",
            "",
            "| ID | Title | Points | Priority | Critical Path | Blocked By |",
            "|----|-------|--------|----------|--------------|------------|",
        ]

        # Story table
        for s in sorted_stories:
            on_cp = "✓" if s["id"] in critical_path else ""
            blocked_by = ", ".join(
                next(
                    (ds["blocked_by"] for ds in dep_map.get("stories", []) if ds["id"] == s["id"]),
                    []
                )
            )
            lines.append(
                f"| {s['id']} | {s['title'][:50]} | {s.get('story_points', '?')} "
                f"| {s.get('priority', 'MEDIUM')} | {on_cp} | {blocked_by or '—'} |"
            )

        lines += ["", "---", "", "## Story Details", ""]

        # Story detail sections
        for s in sorted_stories:
            lines += [
                f"### {s['id']} — {s['title']}",
                f"",
                f"**As a** {s.get('as_a', 'user')}, **I want** {s.get('i_want', '')}, "
                f"**so that** {s.get('so_that', '')}",
                f"",
                f"**Story Points:** {s.get('story_points', '?')}  "
                f"**Priority:** {s.get('priority', 'MEDIUM')}  "
                f"**Channel(s):** {', '.join(s.get('channels', ['TBD']))}",
                f"",
                f"**Acceptance Criteria:**",
            ]
            for ac in s.get("acceptance_criteria", []):
                lines += [
                    f"- **{ac.get('id', '')}**",
                    f"  - Given: {ac.get('given', '')}",
                    f"  - When: {ac.get('when', '')}",
                    f"  - Then: {ac.get('then', '')}",
                ]

            # Subtasks for this story
            story_tasks = task_map.get(s["id"], [])
            if story_tasks:
                lines += ["", "**Subtasks:**"]
                for t in story_tasks:
                    lines.append(
                        f"- [{t['id']}] {t['title']} "
                        f"({t.get('type', 'task')}, ~{t.get('estimated_hours', 4)}h)"
                    )
            lines += [""]

        # Risks section
        lines += ["---", "", "## Risks & Flags", ""]
        if risks:
            lines += [
                "| Risk | Level | Mitigation |",
                "|------|-------|-----------|",
            ]
            for r in risks:
                lines.append(f"| {r['risk']} | {r['level']} | {r['mitigation']} |")
        else:
            lines.append("No significant risks identified.")

        # Open items from assumption registry
        assumption_path = self.state.get("assumption_registry_path", "")
        if assumption_path and os.path.exists(assumption_path):
            try:
                assumptions = self.kb.read_json(assumption_path)
                high_risk = [
                    a for a in assumptions.get("assumptions", [])
                    if a.get("risk_if_wrong") == "HIGH" and a.get("status") == "OPEN"
                ]
                if high_risk:
                    lines += ["", "---", "", "## Open High-Risk Assumptions", ""]
                    for a in high_risk:
                        lines.append(f"- **{a['id']}**: {a['statement']} _(Owner: {a.get('owner', 'TBD')})_")
            except Exception:
                pass

        return "\n".join(lines)

    def _identify_risks(self, stories: list, dep_map: dict, tasks: list) -> list:
        """
        Static risk identification — no LLM needed.
        Checks for: large stories, long dependency chains, missing tasks, high point count.
        """
        risks = []

        # Stories flagged at 13 points
        for s in stories:
            if s.get("story_points", 0) >= 13:
                risks.append({
                    "risk": f"{s['id']} ({s['title']}) is 13+ points — too large, needs splitting",
                    "level": "HIGH",
                    "mitigation": "Split into two stories before sprint starts",
                })

        # Stories with no subtasks
        task_story_refs = {t.get("story_ref") for t in tasks}
        for s in stories:
            if s["id"] not in task_story_refs:
                risks.append({
                    "risk": f"{s['id']} has no subtasks defined",
                    "level": "MEDIUM",
                    "mitigation": "Define subtasks before developer picks up story",
                })

        # Total points exceeds 2 sprints
        total = dep_map.get("total_points", 0)
        velocity = getattr(self.config, "sprint_velocity", self.DEFAULT_VELOCITY)
        if total > velocity * 2:
            risks.append({
                "risk": f"Total points ({total}) exceeds 2 sprints at velocity {velocity}",
                "level": "HIGH",
                "mitigation": "Consider deferring LOW priority stories to next release",
            })

        # Dependencies with no resolution in prior stages
        dep_flags = self.state.get("dependency_flags", [])
        unresolved = [d for d in dep_flags if d.get("needs_confirmation")]
        if unresolved:
            risks.append({
                "risk": f"{len(unresolved)} external dependencies not fully confirmed",
                "level": "MEDIUM",
                "mitigation": "Confirm with dependent teams before sprint start",
            })

        return risks

    def _create_qa_ticket_stub(self, stories: list) -> dict:
        """Create the QA handoff ticket stub — to be completed by Release Agent."""
        return {
            "id": f"QA-{self.config.epic_name}-{self.config.feature_name}-{self.config.release_id}",
            "type": "qa_handoff",
            "title": f"QA Handoff — {self.config.feature_name} / {self.config.release_id}",
            "release_id": self.config.release_id,
            "epic": self.config.epic_name,
            "feature": self.config.feature_name,
            "priority": self._derive_qa_priority(stories),
            "status": "PENDING_DEV_COMPLETE",
            "story_ids": [s["id"] for s in stories],
            "total_story_points": sum(s.get("story_points", 0) for s in stories),
            "artifacts": {
                "brd": f"BRD/BRD_{self.config.artifact_prefix}_signed.md",
                "sprint_plan": "Process/sprint_plan.md",
                "stories": "Process/stories/",
                "subtasks": "Process/subtasks/",
                "code_review": "DevTasks/code_review_report.md",
                "unit_test_results": "DevTasks/unit_test_results.md",
                "ac_sanity_report": "DevTasks/ac_sanity_report.md",
                "release_notes": "",  # Populated by Release Agent
            },
            "acceptance_criteria_summary": [],  # Populated by Release Agent
            "known_defects": [],                 # Populated by Release Agent
            "created_at": datetime.now(timezone.utc).isoformat(),
            "completed_at": "",                  # Populated by Release Agent
        }

    def _derive_qa_priority(self, stories: list) -> str:
        """Derive overall ticket priority from story priorities."""
        priorities = [s.get("priority", "MEDIUM") for s in stories]
        if "CRITICAL" in priorities:
            return "CRITICAL"
        if "HIGH" in priorities:
            return "HIGH"
        return "MEDIUM"

    def _plan_approval_gate(self, plan_path: str, stories: list, dep_map: dict) -> bool:
        """HITL gate — Architect approves the sprint plan."""
        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "Sprint plan auto-approved")
            self.state.log_hitl_decision("plan_approval", "auto_approved", "")
            return True

        total_points = dep_map.get("total_points", 0)
        velocity = getattr(self.config, "sprint_velocity", self.DEFAULT_VELOCITY)

        console.print(f"\n[bold yellow]⏸  Sprint Plan Review[/bold yellow]")
        console.print(f"  Plan written to: [cyan]{plan_path}[/cyan]")
        console.print(f"  Stories: {len(stories)}  |  Total Points: {total_points}  "
                     f"|  Sprints needed: {max(1, -(-total_points // velocity))}")
        console.print("\n  Open the plan file, review it, then respond.\n")
        console.print(
            "  Options:\n"
            "  [bold green]approve[/bold green]              — Plan is good, proceed to development\n"
            "  [bold yellow]re-estimate: STORY-003[/bold yellow]  — Re-estimate a specific story\n"
            "  [bold yellow]remove: STORY-005[/bold yellow]       — Defer a story to next sprint\n"
            "  [bold red]changes[/bold red]              — Request full plan regeneration\n"
        )

        response = Prompt.ask("[cyan]Your decision[/cyan]")
        response_lower = response.lower().strip()

        if response_lower in ("approve", "approved", "y", "yes", "lgtm"):
            self.logger.success(self.AGENT_ID, "Sprint plan approved by Architect")
            self.state.log_hitl_decision("plan_approval", "approved", "")
            return True

        elif response_lower.startswith("re-estimate:"):
            story_id = response_lower.replace("re-estimate:", "").strip().upper()
            new_pts = Prompt.ask(f"New story points for {story_id}")
            self._update_story_points(story_id, new_pts)
            self.logger.info(self.AGENT_ID, f"Re-estimated {story_id} to {new_pts} points")
            self.state.log_hitl_decision("plan_approval", f"re-estimate {story_id}", new_pts)
            return self.run()  # Regenerate plan with new estimate

        elif response_lower.startswith("remove:"):
            story_id = response_lower.replace("remove:", "").strip().upper()
            self._defer_story(story_id)
            self.logger.info(self.AGENT_ID, f"Story {story_id} deferred to next sprint")
            self.state.log_hitl_decision("plan_approval", f"deferred {story_id}", "architect request")
            return self.run()  # Regenerate plan

        else:
            self.logger.info(self.AGENT_ID, f"Changes requested: {response}")
            self.state.log_hitl_decision("plan_approval", "changes_requested", response)
            return False

    def _update_story_points(self, story_id: str, new_points: str):
        """Update story points in the story JSON file."""
        stories_dir = os.path.join(self.feature_folder, "Process", "stories")
        for fname in os.listdir(stories_dir):
            if story_id in fname and fname.endswith(".json"):
                path = os.path.join(stories_dir, fname)
                try:
                    data = self.kb.read_json(path)
                    data["story_points"] = int(new_points)
                    self.kb.write_json(path, data)
                except Exception as e:
                    self.logger.warn(self.AGENT_ID, f"Could not update {fname}: {e}")
                break

    def _defer_story(self, story_id: str):
        """Mark a story as deferred in its JSON file."""
        stories_dir = os.path.join(self.feature_folder, "Process", "stories")
        for fname in os.listdir(stories_dir):
            if story_id in fname and fname.endswith(".json"):
                path = os.path.join(stories_dir, fname)
                try:
                    data = self.kb.read_json(path)
                    data["status"] = "DEFERRED"
                    data["deferred_reason"] = "Architect decision at sprint planning"
                    self.kb.write_json(path, data)
                except Exception as e:
                    self.logger.warn(self.AGENT_ID, f"Could not defer {fname}: {e}")
                break
```

---

## 4. Stage 2 Validation

### Check 1 — Imports resolve

```bash
python -c "
from agents.story_agent import StoryAgent
from agents.plan_agent import PlanAgent
print('Stage 2 imports OK')
"
```

### Check 2 — Run Stage 2 (auto_approve mode)

Set `hitl_mode: auto_approve` in config temporarily. Then:

```bash
python main.py from story
```

Pipeline runs Story Agent and Plan Agent, then stops (Code Agent not yet built).

### Check 3 — Verify outputs exist

```bash
python -c "
import os, json
from utils.config_loader import load_config
config = load_config()
base = os.path.join(config.kb_root_path, config.epic_name, config.feature_name)

# Check stories
stories_dir = os.path.join(base, 'Process', 'stories')
story_files = [f for f in os.listdir(stories_dir) if f.startswith('STORY_')]
epic_files  = [f for f in os.listdir(stories_dir) if f.startswith('EPIC_')]
print(f'Epic files:  {epic_files}')
print(f'Story files: {len(story_files)} found')

# Check subtasks
tasks_dir = os.path.join(base, 'Process', 'subtasks')
task_files = [f for f in os.listdir(tasks_dir) if f.startswith('TASK_')]
print(f'Task files:  {len(task_files)} found')

# Check plan
plan_path = os.path.join(base, 'Process', 'sprint_plan.md')
print(f'Sprint plan: {\"exists\" if os.path.exists(plan_path) else \"MISSING\"}')

# Check QA ticket stub
qa_path = os.path.join(base, 'Process', 'tickets', 'qa_handoff_ticket.json')
print(f'QA stub:     {\"exists\" if os.path.exists(qa_path) else \"MISSING\"}')

# Check SVG #2
svg_path = os.path.join(base, 'ContextGraphs', 'context_graph_pre_plan.svg')
print(f'SVG #2:      {\"exists\" if os.path.exists(svg_path) else \"MISSING\"}')
"
```

### Check 4 — Verify run_state

```bash
python -c "
import json, os
from utils.config_loader import load_config
config = load_config()
state_path = os.path.join(config.kb_root_path, config.epic_name, config.feature_name, 'run_state.json')
with open(state_path) as f:
    state = json.load(f)
print('Completed steps:', state['completed_steps'])
print('Stories complete:', state.get('stories_complete'))
print('Plan approved:', state.get('plan_approved_flag'))
print('Story count:', state.get('story_count'))
print('Total points:', state.get('total_story_points'))
"
```

**Expected:**
```
Completed steps: ['intake', 'context', 'clarification', 'brd', 'story', 'plan']
Stories complete: True
Plan approved: True
Story count: {n}
Total points: {n}
```

### Check 5 — Validate story AC completeness

Every story must have at least 2 AC. This check reports any stories that don't.

```bash
python -c "
import os, json
from utils.config_loader import load_config
config = load_config()
stories_dir = os.path.join(config.kb_root_path, config.epic_name, config.feature_name, 'Process', 'stories')
issues = []
for fname in os.listdir(stories_dir):
    if fname.startswith('STORY_') and fname.endswith('.json'):
        with open(os.path.join(stories_dir, fname)) as f:
            s = json.load(f)
        ac_count = len(s.get('acceptance_criteria', []))
        if ac_count < 2:
            issues.append(f'{s[\"id\"]}: only {ac_count} AC')
if issues:
    print('Stories with insufficient AC:')
    for i in issues:
        print(f'  - {i}')
else:
    print('All stories have sufficient AC')
"
```

---

**All checks pass → Stage 2 complete. Proceed to Stage 3.**

---

*SDLC Agent — Stage 2: Planning | Version 1.0*
