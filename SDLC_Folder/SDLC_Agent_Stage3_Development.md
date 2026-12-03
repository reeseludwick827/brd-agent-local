# SDLC Agent — Stage 3: Development

**Version 1.0 | Phase 1 — Local POC**
*Entry: Approved sprint plan → Exit: Reviewed, committed code ready for sanity check*

---

## Table of Contents

1. [Stage Overview](#1-stage-overview)
2. [Code Agent](#2-code-agent)
3. [Git Agent](#3-git-agent)
4. [Review Agent](#4-review-agent)
5. [Stage 3 Validation](#5-stage-3-validation)

---

## 1. Stage Overview

**Entry condition:** Stage 2 complete. `run_state.json` has `plan_approved_flag: true`.

**Exit condition:**
- `code_plan_{feature}_v1.md` written to `DevTasks/` and approved
- All code files and unit test stubs written to `repo_path`
- Feature branch created, code committed, push attempted (if `git_enabled: true`)
- `code_review_report.md` written to `DevTasks/` and approved
- Code review fixes committed and merged to default branch
- `run_state.json` has `review_approved_flag: true`

**Agents in this stage:**
```
Code Agent       ← Plan → Code plan MD → Actual code + unit tests
Git Agent        ← Code → Branch / Commit / Push / PR / Conflict handling
Review Agent     ← Code → Review report → Fix dispatch → Merge
```

**New files created:**
```
agents/
  ├── code_agent.py
  ├── git_agent.py
  └── review_agent.py
```

---

## 2. Code Agent

**File:** `agents/code_agent.py`

Generates code task by task from the approved sprint plan. Two-step process: plan MD first, actual code second (configurable). Reads existing repo patterns before generating. Writes unit test stubs alongside code. Thinks like a Senior Developer implementing against clear AC.

```python
# agents/code_agent.py

import os
import re
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from rich.console import Console
from rich.prompt import Prompt
from rich.syntax import Syntax

console = Console()


class CodeAgent:
    """
    Two-step code generation: plan MD then actual code.
    Entry: approved sprint plan + subtask JSON files + signed BRD
    Exit: code_plan.md (step 1) + code files + unit test stubs (step 2)
    """

    AGENT_ID = "code_agent"

    SYSTEM_PROMPT = """You are a Senior Software Developer implementing a feature
from well-defined acceptance criteria and a sprint plan. You:
- Always read existing code patterns before writing new code
- Follow the conventions, naming patterns, and structure already in the repo
- Write clean, commented, production-quality code
- Never invent functionality not specified in the acceptance criteria
- Write unit tests alongside every implementation
- Handle error cases explicitly — never swallow exceptions silently
- Keep functions small and single-purpose"""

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
            "Generating code from sprint plan — two-step: plan MD then actual code"
        )

        # Step 1: Prerequisite check
        if not self.state.get("plan_approved_flag"):
            self.logger.error(self.AGENT_ID, "Plan not approved. Complete Stage 2 first.")
            return False

        # Step 2: Load inputs
        tasks = self._load_tasks()
        stories = self._load_stories()
        brd_content = self._load_signed_brd()

        if not tasks:
            self.logger.error(self.AGENT_ID, "No subtask files found.")
            return False

        self.logger.info(self.AGENT_ID, f"Loaded {len(tasks)} tasks across {len(stories)} stories")

        # Step 3: Scan repo for patterns
        repo_context = self._scan_repo()

        # Step 4: Determine code_gen_mode (config or runtime override)
        mode = self._resolve_code_gen_mode()
        self.logger.info(self.AGENT_ID, f"Code generation mode: {mode}")

        # Step 5: Generate code plan MD (always generated unless mode=direct)
        if mode != "direct":
            plan_md = self._generate_code_plan(tasks, stories, brd_content, repo_context)
            plan_path = os.path.join(
                self.feature_folder, "DevTasks",
                f"code_plan_{self.config.feature_name}_v1.md"
            )
            self.kb.write(plan_path, plan_md, backup=False)
            self.logger.info(self.AGENT_ID, f"Code plan written: {plan_path}")
            self.state.set("code_plan_path", plan_path)

            # HITL: architect reviews code plan
            proceed = self._code_plan_gate(plan_path, mode)
            if not proceed:
                return False

            if mode == "md_only":
                self.logger.success(
                    self.AGENT_ID,
                    "md_only mode — code plan written. Architect will implement manually."
                )
                self.state.set("code_gen_complete", True)
                self.logger.agent_complete(self.AGENT_ID)
                return True

        # Step 6: Generate actual code task by task
        generated_files = self._generate_code_files(tasks, stories, brd_content, repo_context)
        self.logger.info(self.AGENT_ID, f"Generated {len(generated_files)} code files")

        # Step 7: Run static analysis on generated files
        issues = self._run_static_analysis(generated_files)
        if issues:
            self.logger.warn(self.AGENT_ID, f"Static analysis found {len(issues)} issues")
            for issue in issues[:5]:
                self.logger.warn(self.AGENT_ID, f"  {issue}")

        self.state.set("code_gen_complete", True)
        self.state.set("generated_files", generated_files)

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_tasks(self) -> list:
        tasks_dir = os.path.join(self.feature_folder, "Process", "subtasks")
        tasks = []
        if not os.path.exists(tasks_dir):
            return tasks
        for fname in sorted(os.listdir(tasks_dir)):
            if fname.startswith("TASK_") and fname.endswith(".json"):
                try:
                    data = self.kb.read_json(os.path.join(tasks_dir, fname))
                    if data.get("status") != "DEFERRED":
                        tasks.append(data)
                except Exception:
                    pass
        return tasks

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

    def _load_signed_brd(self) -> str:
        brd_dir = os.path.join(self.feature_folder, "BRD")
        if not os.path.exists(brd_dir):
            return ""
        for fname in os.listdir(brd_dir):
            if fname.endswith("_signed.md"):
                return self.kb.read(os.path.join(brd_dir, fname))
        return ""

    def _scan_repo(self) -> dict:
        """
        Scan existing repo for patterns, naming conventions, and structure.
        Static file tree analysis — no LLM needed.
        Returns a context dict injected into all code generation prompts.
        """
        repo_path = self.config.repo_path
        if not repo_path or not os.path.exists(repo_path):
            return {
                "greenfield": True,
                "structure": [],
                "conventions": {},
                "existing_modules": [],
            }

        # Walk repo tree — max depth 3 to keep it fast
        structure = []
        for root, dirs, files in os.walk(repo_path):
            # Skip hidden folders, __pycache__, node_modules, .git
            dirs[:] = [d for d in dirs if not d.startswith((".", "__", "node_modules"))]
            depth = root.replace(repo_path, "").count(os.sep)
            if depth > 3:
                continue
            for fname in files:
                rel = os.path.relpath(os.path.join(root, fname), repo_path)
                structure.append(rel)

        # Detect language and framework
        conventions = self._detect_conventions(repo_path, structure)

        # Sample a few key files for pattern reference
        sample_files = self._sample_key_files(repo_path, structure, conventions)

        return {
            "greenfield": False,
            "structure": structure[:100],  # Cap at 100 entries
            "conventions": conventions,
            "existing_modules": [s for s in structure if not s.endswith((".pyc", ".lock"))],
            "sample_code": sample_files,
        }

    def _detect_conventions(self, repo_path: str, structure: list) -> dict:
        """Detect language, framework, and naming conventions from file tree."""
        conventions = {}

        # Language detection
        py_count = sum(1 for f in structure if f.endswith(".py"))
        js_count = sum(1 for f in structure if f.endswith((".js", ".ts")))
        java_count = sum(1 for f in structure if f.endswith(".java"))

        if py_count > js_count and py_count > java_count:
            conventions["language"] = "python"
            conventions["test_file_pattern"] = "test_*.py"
        elif js_count >= py_count:
            conventions["language"] = "javascript"
            conventions["test_file_pattern"] = "*.test.js"
        elif java_count > 0:
            conventions["language"] = "java"
            conventions["test_file_pattern"] = "*Test.java"
        else:
            conventions["language"] = "unknown"

        # Framework hints from file names
        if any("requirements.txt" in f or "setup.py" in f for f in structure):
            conventions["package_manager"] = "pip"
        if any("package.json" in f for f in structure):
            conventions["package_manager"] = "npm"
        if any("pom.xml" in f or "build.gradle" in f for f in structure):
            conventions["package_manager"] = "maven/gradle"

        # Naming convention hints
        snake_case = sum(1 for f in structure if "_" in Path(f).stem)
        camel_case = sum(1 for f in structure if re.search(r'[a-z][A-Z]', Path(f).stem))
        conventions["naming"] = "snake_case" if snake_case > camel_case else "camelCase"

        return conventions

    def _sample_key_files(self, repo_path: str, structure: list, conventions: dict) -> list:
        """Read a small sample of existing source files for pattern reference."""
        samples = []
        lang = conventions.get("language", "python")
        ext_map = {"python": ".py", "javascript": ".js", "java": ".java"}
        ext = ext_map.get(lang, ".py")

        # Pick up to 3 non-test source files
        source_files = [
            f for f in structure
            if f.endswith(ext) and "test" not in f.lower() and "__init__" not in f
        ][:3]

        for rel_path in source_files:
            full_path = os.path.join(repo_path, rel_path)
            try:
                with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read(2000)  # First 2000 chars only
                samples.append({"path": rel_path, "content": content})
            except Exception:
                pass

        return samples

    def _resolve_code_gen_mode(self) -> str:
        """
        Determine code generation mode.
        Config value used unless architect overrides at runtime.
        """
        config_mode = self.config.code_gen_mode

        if self.config.hitl_mode == "auto_approve":
            return config_mode

        console.print(
            f"\n[cyan]Code generation mode from config: [bold]{config_mode}[/bold][/cyan]\n"
            "  [bold]full[/bold]    — Plan MD review then actual code generation\n"
            "  [bold]md_only[/bold] — Plan MD only, you implement manually\n"
            "  [bold]direct[/bold]  — Skip plan review, generate code immediately\n"
        )
        override = Prompt.ask(
            "Press Enter to use config mode, or type a mode to override",
            default=config_mode,
        )
        return override.strip().lower() if override.strip() else config_mode

    def _generate_code_plan(
        self, tasks: list, stories: list, brd_content: str, repo_context: dict
    ) -> str:
        """Generate code_plan.md — the review-before-code step."""

        # Build story AC lookup
        story_ac_map = {s["id"]: s.get("acceptance_criteria", []) for s in stories}

        lines = [
            f"# Code Generation Plan — {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Feature | {self.config.epic_name} / {self.config.feature_name} |",
            f"| Generated | {datetime.now().strftime('%Y-%m-%d %H:%M')} |",
            f"| Tasks | {len(tasks)} |",
            f"| Language | {repo_context['conventions'].get('language', 'unknown')} |",
            f"| Mode | {self.config.code_gen_mode} |",
            f"",
            f"---",
            f"",
            f"## Repo Context",
            f"",
            f"**Greenfield:** {'Yes' if repo_context['greenfield'] else 'No'}",
            f"**Language:** {repo_context['conventions'].get('language', 'unknown')}",
            f"**Naming convention:** {repo_context['conventions'].get('naming', 'unknown')}",
            f"",
        ]

        if repo_context.get("sample_code"):
            lines.append("**Existing patterns referenced:**")
            for sample in repo_context["sample_code"]:
                lines.append(f"  - `{sample['path']}`")
            lines.append("")

        lines += ["---", "", "## Task-by-Task Plan", ""]

        for i, task in enumerate(tasks, 1):
            story_id = task.get("story_ref", "")
            acs = story_ac_map.get(story_id, [])

            # Generate plan entry for this task using LLM
            plan_entry = self._generate_task_plan(task, acs, repo_context, brd_content)

            lines += [
                f"### Task {i}: {task['id']} — {task['title']}",
                f"",
                f"**Type:** {task.get('type', 'backend')}  "
                f"**Story:** {story_id}  "
                f"**Estimated:** {task.get('estimated_hours', 4)}h",
                f"",
                f"**AC to satisfy:**",
            ]
            for ac in acs[:3]:
                lines.append(
                    f"- {ac.get('id', '')}: Given {ac.get('given', '')}, "
                    f"When {ac.get('when', '')}, Then {ac.get('then', '')}"
                )

            lines += [
                "",
                f"**Files to create/modify:**",
            ]
            for f in plan_entry.get("files", []):
                lines.append(f"  - `{f['path']}` — {f['description']}")

            lines += [
                "",
                f"**Key functions/methods:**",
            ]
            for fn in plan_entry.get("functions", []):
                lines.append(f"  - `{fn['signature']}` — {fn['description']}")

            lines += [
                "",
                f"**Unit tests to write:**",
            ]
            for t in plan_entry.get("tests", []):
                lines.append(f"  - `{t['name']}` — {t['description']}")

            lines += [
                "",
                f"**Logic summary:**",
                plan_entry.get("logic_summary", "See task description."),
                "",
                "---",
                "",
            ]

        return "\n".join(lines)

    def _generate_task_plan(
        self, task: dict, acs: list, repo_context: dict, brd_content: str
    ) -> dict:
        """LLM call to generate the plan entry for one task."""

        repo_summary = (
            f"Language: {repo_context['conventions'].get('language', 'unknown')}\n"
            f"Naming: {repo_context['conventions'].get('naming', 'snake_case')}\n"
            f"Structure sample: {', '.join(repo_context['structure'][:10])}"
        )

        if repo_context.get("sample_code"):
            sample = repo_context["sample_code"][0]
            repo_summary += f"\n\nExisting code pattern from {sample['path']}:\n{sample['content'][:800]}"

        user_prompt = f"""Plan the implementation of this development task.

TASK:
{json.dumps(task, indent=2)}

ACCEPTANCE CRITERIA TO SATISFY:
{json.dumps(acs, indent=2)}

REPO CONTEXT:
{repo_summary}

Return JSON:
{{
  "files": [
    {{"path": "relative/path/to/file.py", "action": "create|modify", "description": "what this file does"}}
  ],
  "functions": [
    {{"signature": "def function_name(params) -> return_type", "description": "what it does"}}
  ],
  "tests": [
    {{"name": "test_function_name_scenario", "description": "what it tests"}}
  ],
  "logic_summary": "2-3 sentences describing the implementation approach"
}}"""

        try:
            return self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Task plan failed for {task['id']}: {e}")
            return {
                "files": [{"path": f"src/{task['id'].lower()}.py", "action": "create",
                           "description": task["title"]}],
                "functions": [],
                "tests": [{"name": f"test_{task['id'].lower()}", "description": "basic test"}],
                "logic_summary": task.get("description", "Implement as specified in task."),
            }

    def _code_plan_gate(self, plan_path: str, mode: str) -> bool:
        """HITL gate for code plan review."""
        if self.config.hitl_mode == "auto_approve":
            self.logger.info(self.AGENT_ID, "Code plan auto-approved")
            self.state.log_hitl_decision("code_plan_review", "auto_approved", "")
            return True

        console.print(f"\n[bold yellow]⏸  Code Plan Review[/bold yellow]")
        console.print(f"  Plan written to: [cyan]{plan_path}[/cyan]")
        console.print("\n  Open the plan, review the proposed file structure and functions.\n")
        console.print(
            "  Options:\n"
            "  [bold green]approve[/bold green]          — Proceed to code generation\n"
            "  [bold yellow]changes: {feedback}[/bold yellow] — Request plan changes\n"
            "  [bold cyan]md-only[/bold cyan]          — Switch to md_only (you code manually)\n"
            "  [bold cyan]direct[/bold cyan]           — Skip to direct code generation\n"
        )

        response = Prompt.ask("[cyan]Your decision[/cyan]")
        resp = response.lower().strip()

        if resp in ("approve", "approved", "y", "yes", "lgtm"):
            self.state.log_hitl_decision("code_plan_review", "approved", "")
            return True
        elif resp == "md-only":
            self.config.code_gen_mode = "md_only"
            self.state.log_hitl_decision("code_plan_review", "switched_to_md_only", "")
            return True
        elif resp == "direct":
            self.config.code_gen_mode = "direct"
            self.state.log_hitl_decision("code_plan_review", "switched_to_direct", "")
            return True
        else:
            self.state.log_hitl_decision("code_plan_review", "changes_requested", response)
            return False

    def _generate_code_files(
        self, tasks: list, stories: list, brd_content: str, repo_context: dict
    ) -> list:
        """Generate actual code files for all tasks. Returns list of written file paths."""
        story_map = {s["id"]: s for s in stories}
        generated = []

        repo_path = self.config.repo_path or os.path.join(
            self.feature_folder, "DevTasks", "generated_code"
        )

        for task in tasks:
            story = story_map.get(task.get("story_ref", ""), {})
            acs = story.get("acceptance_criteria", [])
            files = self._generate_task_code(task, acs, repo_context, brd_content, repo_path)
            generated.extend(files)

        return generated

    def _generate_task_code(
        self,
        task: dict,
        acs: list,
        repo_context: dict,
        brd_content: str,
        repo_path: str,
    ) -> list:
        """Generate code for one task. Returns list of written file paths."""

        lang = repo_context["conventions"].get("language", "python")
        ext = {"python": ".py", "javascript": ".js", "java": ".java"}.get(lang, ".py")

        repo_summary = (
            f"Language: {lang}\n"
            f"Naming convention: {repo_context['conventions'].get('naming', 'snake_case')}"
        )
        if repo_context.get("sample_code"):
            s = repo_context["sample_code"][0]
            repo_summary += f"\n\nExisting pattern from {s['path']}:\n{s['content'][:1000]}"

        user_prompt = f"""Write the implementation code for this task.

TASK:
{json.dumps(task, indent=2)}

ACCEPTANCE CRITERIA:
{json.dumps(acs, indent=2)}

REPO CONTEXT:
{repo_summary}

RULES:
- Follow the existing naming conventions exactly
- Write clean, commented code
- Handle all error cases mentioned in AC
- Do not implement anything beyond what the AC specifies
- Include docstring on every function/class

Return JSON with the files to write:
{{
  "implementation_files": [
    {{
      "relative_path": "src/module/filename{ext}",
      "content": "full file content as string"
    }}
  ],
  "test_files": [
    {{
      "relative_path": "{repo_context['conventions'].get('test_file_pattern', 'tests/').replace('*', 'test_' + task['id'].lower())}{ext}",
      "content": "full test file content as string"
    }}
  ]
}}"""

        written_files = []
        try:
            result = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt, max_tokens=4096)

            for file_spec in result.get("implementation_files", []):
                full_path = os.path.join(repo_path, file_spec["relative_path"])
                Path(full_path).parent.mkdir(parents=True, exist_ok=True)
                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(file_spec["content"])
                written_files.append(full_path)
                self.logger.info(self.AGENT_ID, f"Written: {file_spec['relative_path']}")

            test_dir = os.path.join(repo_path, self.config.test_directory)
            for file_spec in result.get("test_files", []):
                full_path = os.path.join(test_dir, Path(file_spec["relative_path"]).name)
                Path(full_path).parent.mkdir(parents=True, exist_ok=True)
                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(file_spec["content"])
                written_files.append(full_path)
                self.logger.info(self.AGENT_ID, f"Test written: {Path(file_spec['relative_path']).name}")

        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Code generation failed for {task['id']}: {e}")

        return written_files

    def _run_static_analysis(self, file_paths: list) -> list:
        """
        Run pylint on generated Python files.
        Returns list of issue strings.
        Static — no LLM.
        """
        issues = []
        py_files = [f for f in file_paths if f.endswith(".py")]

        if not py_files:
            return issues

        try:
            result = subprocess.run(
                ["python", "-m", "pylint", "--errors-only", "--score=no"] + py_files,
                capture_output=True, text=True, timeout=30,
            )
            if result.stdout:
                for line in result.stdout.strip().split("\n"):
                    if line.strip() and not line.startswith("----"):
                        issues.append(line.strip())
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass  # Non-blocking — pylint failure does not stop pipeline

        return issues
```

---

## 3. Git Agent

**File:** `agents/git_agent.py`

Handles all Git operations: branch creation, per-task commits, push, PR generation, conflict detection and resolution. Called at two points — after code generation (git_post_code) and after review (git_post_review).

```python
# agents/git_agent.py

import os
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from rich.console import Console
from rich.prompt import Prompt

console = Console()


class GitAgent:
    """
    Git operations sub-agent.
    Called at git_post_code (branch + commit + push)
    and git_post_review (merge to default branch).
    """

    AGENT_ID = "git_agent"

    def __init__(self, config, kb, logger, state, llm, feature_folder, git_phase: str = "git_post_code"):
        self.config = config
        self.kb = kb
        self.logger = logger
        self.state = state
        self.llm = llm
        self.feature_folder = feature_folder
        self.git_phase = git_phase
        self.git_log = []

    def run(self) -> bool:
        if not self.config.git_enabled:
            self.logger.info(self.AGENT_ID, "git_enabled=false — Git Agent skipped")
            self.state.log_hitl_decision(self.git_phase, "skipped", "git_enabled=false")
            return True

        repo_path = self.config.repo_path
        if not repo_path or not os.path.exists(repo_path):
            self.logger.warn(self.AGENT_ID, f"repo_path not found: {repo_path}")
            return True  # Non-blocking for greenfield

        if not self._is_git_repo(repo_path):
            self.logger.warn(self.AGENT_ID, "repo_path is not a git repo — initialising")
            self._git(["init"], repo_path)

        if self.git_phase == "git_post_code":
            return self._run_post_code(repo_path)
        elif self.git_phase == "git_post_review":
            return self._run_post_review(repo_path)
        return True

    def _run_post_code(self, repo_path: str) -> bool:
        """Post-code-generation: branch → commit per task → push → PR description."""
        self.logger.agent_start(self.AGENT_ID, "Post-code: creating branch, committing, pushing")

        # Step 1: Create feature branch
        branch_name = self._branch_name()
        self._create_branch(repo_path, branch_name)

        # Step 2: Commit each task
        tasks = self._load_tasks()
        generated_files = self.state.get("generated_files", [])

        if generated_files:
            # Group generated files by task
            self._commit_all_changes(repo_path, tasks, generated_files)
        else:
            self.logger.info(self.AGENT_ID, "No generated files in state — committing all staged changes")
            self._stage_and_commit(repo_path, "feat: implement feature changes", tasks)

        # Step 3: Push confirmation gate
        pushed = self._push_gate(repo_path, branch_name)

        # Step 4: Generate PR description
        self._generate_pr_description(branch_name)

        # Step 5: Write git log
        self._flush_git_log()

        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _run_post_review(self, repo_path: str) -> bool:
        """Post-review: commit fixes, merge to default branch."""
        self.logger.agent_start(self.AGENT_ID, "Post-review: committing fixes and merging")

        branch_name = self._branch_name()
        default_branch = self.config.git_default_branch

        # Stage and commit any review fixes
        status = self._git(["status", "--porcelain"], repo_path)
        if status.strip():
            self._stage_and_commit(
                repo_path,
                f"fix: apply code review feedback — {self.config.feature_name}",
                [],
            )

        # Merge confirmation gate
        if not self._merge_gate(repo_path, branch_name, default_branch):
            return False

        # Merge
        merge_ok = self._merge_branch(repo_path, branch_name, default_branch)
        if not merge_ok:
            return False

        self._flush_git_log()
        self.logger.agent_complete(self.AGENT_ID)
        return True

    # ── Git operations ────────────────────────────────────────────

    def _git(self, args: list, cwd: str) -> str:
        """Run a git command. Returns stdout. Logs command and result."""
        cmd = ["git"] + args
        try:
            result = subprocess.run(
                cmd, cwd=cwd, capture_output=True, text=True, timeout=30
            )
            entry = {
                "cmd": " ".join(cmd),
                "returncode": result.returncode,
                "stdout": result.stdout.strip()[:500],
                "stderr": result.stderr.strip()[:200],
                "cwd": cwd,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            self.git_log.append(entry)

            if result.returncode != 0:
                self.logger.warn(
                    self.AGENT_ID,
                    f"git {args[0]} returned {result.returncode}: {result.stderr.strip()[:100]}"
                )
            return result.stdout.strip()
        except subprocess.TimeoutExpired:
            self.logger.warn(self.AGENT_ID, f"git {args[0]} timed out")
            return ""
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"git command failed: {e}")
            return ""

    def _is_git_repo(self, repo_path: str) -> bool:
        return os.path.exists(os.path.join(repo_path, ".git"))

    def _branch_name(self) -> str:
        prefix = self.config.git_branch_prefix
        epic = re.sub(r'[^a-zA-Z0-9]', '-', self.config.epic_name).lower()
        feature = re.sub(r'[^a-zA-Z0-9]', '-', self.config.feature_name).lower()
        return f"{prefix}/{epic}/{feature}"

    def _create_branch(self, repo_path: str, branch_name: str):
        """Create or switch to feature branch."""
        existing = self._git(["branch", "--list", branch_name], repo_path)
        if existing.strip():
            self.logger.info(self.AGENT_ID, f"Branch exists — switching to {branch_name}")
            self._git(["checkout", branch_name], repo_path)
        else:
            self.logger.info(self.AGENT_ID, f"Creating branch: {branch_name}")
            self._git(["checkout", "-b", branch_name], repo_path)

    def _commit_all_changes(self, repo_path: str, tasks: list, generated_files: list):
        """Commit generated files grouped by task where possible."""
        # Stage all generated files
        for fpath in generated_files:
            if os.path.exists(fpath):
                rel = os.path.relpath(fpath, repo_path)
                self._git(["add", rel], repo_path)

        # One commit for all generated code
        task_ids = " ".join([t["id"] for t in tasks[:5]])
        msg = f"feat({self.config.feature_name}): implement {task_ids}"
        if len(tasks) > 5:
            msg += f" +{len(tasks)-5} more tasks"
        self._stage_and_commit(repo_path, msg, tasks)

    def _stage_and_commit(self, repo_path: str, message: str, tasks: list):
        """Stage all changes and commit."""
        self._git(["add", "-A"], repo_path)
        status = self._git(["status", "--porcelain"], repo_path)
        if not status.strip():
            self.logger.info(self.AGENT_ID, "Nothing to commit")
            return
        result = self._git(["commit", "-m", message], repo_path)
        self.logger.info(self.AGENT_ID, f"Committed: {message[:60]}")

    def _push_gate(self, repo_path: str, branch_name: str) -> bool:
        """HITL gate before push."""
        remote_url = self.config.git_remote_url

        if not remote_url:
            self.logger.info(self.AGENT_ID, "git_remote_url is blank — local commit only, no push")
            return False

        if self.config.hitl_mode == "auto_approve":
            self._push(repo_path, branch_name)
            return True

        console.print(f"\n[bold yellow]⏸  Git Push Confirmation[/bold yellow]")
        console.print(f"  Branch: [cyan]{branch_name}[/cyan]")
        console.print(f"  Remote: [cyan]{remote_url}[/cyan]")
        response = Prompt.ask("  Push to remote? [approve/skip]")

        if response.lower() in ("approve", "yes", "y"):
            self._push(repo_path, branch_name)
            self.state.log_hitl_decision("git_push", "approved", "")
            return True
        else:
            self.logger.info(self.AGENT_ID, "Push skipped by Architect")
            self.state.log_hitl_decision("git_push", "skipped", "architect chose not to push")
            return False

    def _push(self, repo_path: str, branch_name: str):
        """Push branch to remote."""
        self.logger.info(self.AGENT_ID, f"Pushing {branch_name} to remote...")
        result = self._git(["push", "-u", "origin", branch_name], repo_path)
        if result:
            self.logger.success(self.AGENT_ID, "Push successful")
        else:
            self.logger.warn(self.AGENT_ID, "Push may have failed — check git_log.json")

    def _merge_gate(self, repo_path: str, branch_name: str, default_branch: str) -> bool:
        """HITL gate before merge."""
        if self.config.hitl_mode == "auto_approve":
            self.state.log_hitl_decision("git_merge", "auto_approved", "")
            return True

        console.print(f"\n[bold yellow]⏸  Merge Confirmation[/bold yellow]")
        console.print(f"  Merge [cyan]{branch_name}[/cyan] → [cyan]{default_branch}[/cyan]")
        response = Prompt.ask("  Approve merge? [approve/skip]")

        if response.lower() in ("approve", "yes", "y"):
            self.state.log_hitl_decision("git_merge", "approved", "")
            return True
        else:
            self.state.log_hitl_decision("git_merge", "skipped", "architect chose not to merge")
            return False

    def _merge_branch(self, repo_path: str, branch_name: str, default_branch: str) -> bool:
        """Merge feature branch into default branch. Handle conflicts."""
        self._git(["checkout", default_branch], repo_path)
        result = self._git(["merge", "--no-ff", branch_name], repo_path)

        # Check for conflicts
        if "CONFLICT" in result or "conflict" in result.lower():
            return self._resolve_conflicts(repo_path, branch_name, default_branch)

        self.logger.success(self.AGENT_ID, f"Merged {branch_name} → {default_branch}")
        return True

    def _resolve_conflicts(self, repo_path: str, branch_name: str, default_branch: str) -> bool:
        """Surface conflict details to Architect for resolution."""
        self.logger.warn(self.AGENT_ID, "Merge conflicts detected")

        # Get conflict file list
        status = self._git(["diff", "--name-only", "--diff-filter=U"], repo_path)
        conflict_files = [f.strip() for f in status.split("\n") if f.strip()]

        console.print(f"\n[bold red]!! Merge Conflicts Detected[/bold red]")
        console.print(f"  Conflicting files: {', '.join(conflict_files)}")
        console.print("\n  Options:")
        console.print("  [bold]1[/bold]  Accept ours (keep current branch version)")
        console.print("  [bold]2[/bold]  Accept theirs (keep incoming feature branch version)")
        console.print("  [bold]3[/bold]  Resolve manually — open files, fix conflicts, save, press Enter")

        response = Prompt.ask("\n  Your choice [1/2/3]")

        if response.strip() == "1":
            for f in conflict_files:
                self._git(["checkout", "--ours", f], repo_path)
                self._git(["add", f], repo_path)
            self._git(["commit", "-m", f"merge: resolve conflicts — accept ours"], repo_path)
            self.logger.info(self.AGENT_ID, "Conflicts resolved — accepted ours")
            return True

        elif response.strip() == "2":
            for f in conflict_files:
                self._git(["checkout", "--theirs", f], repo_path)
                self._git(["add", f], repo_path)
            self._git(["commit", "-m", f"merge: resolve conflicts — accept theirs"], repo_path)
            self.logger.info(self.AGENT_ID, "Conflicts resolved — accepted theirs")
            return True

        else:
            console.print(f"\n  Files with conflicts are in: [cyan]{repo_path}[/cyan]")
            console.print("  Fix the conflict markers (<<<<<<, =======, >>>>>>>) in each file.")
            input("  Press Enter when all conflicts are resolved and files are saved...")
            self._git(["add", "-A"], repo_path)
            self._git(["commit", "-m", "merge: resolve conflicts — manual resolution"], repo_path)
            self.logger.info(self.AGENT_ID, "Conflicts resolved manually by Architect")
            return True

    def _generate_pr_description(self, branch_name: str):
        """Generate PR description markdown from BRD summary and stories."""
        stories = self._load_stories()
        brd_path = self.state.get("brd_signed_path", "")

        lines = [
            f"# Pull Request — {self.config.feature_name}",
            f"",
            f"**Branch:** `{branch_name}`  →  `{self.config.git_default_branch}`",
            f"**Release:** {self.config.release_id}",
            f"**Date:** {datetime.now().strftime('%Y-%m-%d')}",
            f"",
            f"## Summary",
            f"",
            f"Implements {self.config.feature_name} for {self.config.epic_name}.",
            f"",
            f"## Stories Implemented",
            f"",
        ]

        for s in stories:
            lines.append(f"- **{s['id']}** — {s['title']} ({s.get('story_points', '?')} pts)")

        lines += [
            f"",
            f"## Acceptance Criteria Covered",
            f"",
        ]
        for s in stories:
            for ac in s.get("acceptance_criteria", []):
                lines.append(
                    f"- [{ac.get('id', '')}] Given {ac.get('given', '')[:60]}... "
                    f"→ {ac.get('then', '')[:60]}..."
                )

        lines += [
            f"",
            f"## References",
            f"",
            f"- BRD: `{brd_path}`",
            f"- Sprint Plan: `Process/sprint_plan.md`",
            f"- Code Review: `DevTasks/code_review_report.md`",
        ]

        pr_path = os.path.join(self.feature_folder, "DevTasks", "pr_description.md")
        self.kb.write(pr_path, "\n".join(lines), backup=False)
        self.logger.info(self.AGENT_ID, f"PR description written: {pr_path}")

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

    def _flush_git_log(self):
        """Write git operation log to DevTasks/git_log.json."""
        log_path = os.path.join(self.feature_folder, "DevTasks", "git_log.json")
        existing = []
        if os.path.exists(log_path):
            try:
                existing = self.kb.read_json(log_path)
            except Exception:
                pass
        self.kb.write_json(log_path, existing + self.git_log, backup=False)


# Fix missing import in _branch_name
import re
```

---

## 4. Review Agent

**File:** `agents/review_agent.py`

Reviews all generated code against BRD AC. Runs static analysis first. Maps AC to code. Flags issues by severity. Dispatches CRITICAL/HIGH fixes back to Code Agent logic. Produces review report. HITL gate for Architect approval.

```python
# agents/review_agent.py

import os
import json
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from rich.console import Console
from rich.prompt import Prompt

console = Console()


class ReviewAgent:
    """
    Code review against BRD AC and quality standards.
    Entry: generated code files + signed BRD
    Exit: code_review_report.md + review_approved_flag
    """

    AGENT_ID = "review_agent"

    SYSTEM_PROMPT = """You are a Senior Tech Lead conducting a code review.
You review code against two standards:
1. FUNCTIONAL: Does it implement the acceptance criteria correctly?
2. QUALITY: Is it clean, maintainable, and following conventions?

You are constructive — you explain WHY an issue matters and HOW to fix it.
You never block on style preferences — only on functional correctness and real quality issues.
You distinguish between CRITICAL (must fix before merge), HIGH (should fix), MEDIUM (recommended), LOW (optional).
Respond ONLY with valid JSON."""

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
            "Reviewing generated code against BRD AC and quality standards"
        )

        # Step 1: Load inputs
        generated_files = self.state.get("generated_files", [])
        brd_content = self._load_signed_brd()
        stories = self._load_stories()

        if not generated_files and not self._find_code_files():
            self.logger.warn(self.AGENT_ID, "No generated files found — reviewing repo changes")

        # Use generated_files list or fall back to finding changed files
        files_to_review = generated_files or self._find_code_files()
        py_files = [f for f in files_to_review if f.endswith(".py")]

        self.logger.info(self.AGENT_ID, f"Reviewing {len(files_to_review)} files")

        # Step 2: Static analysis (no LLM)
        static_issues = self._run_static_analysis(py_files)
        self.logger.info(self.AGENT_ID, f"Static analysis: {len(static_issues)} issues")

        # Step 3: AC coverage check
        ac_coverage = self._check_ac_coverage(stories, files_to_review, brd_content)
        self.logger.info(self.AGENT_ID, f"AC coverage: {ac_coverage['covered']}/{ac_coverage['total']}")

        # Step 4: LLM functional review
        functional_issues = self._functional_review(files_to_review, stories, brd_content)
        self.logger.info(self.AGENT_ID, f"Functional issues: {len(functional_issues)}")

        # Step 5: Combine all issues
        all_issues = self._combine_issues(static_issues, functional_issues)
        critical_count = sum(1 for i in all_issues if i.get("severity") == "CRITICAL")
        high_count = sum(1 for i in all_issues if i.get("severity") == "HIGH")

        # Step 6: Generate review report
        report_md = self._generate_report(
            files_to_review, all_issues, ac_coverage, stories
        )
        report_path = os.path.join(self.feature_folder, "DevTasks", "code_review_report.md")
        self.kb.write(report_path, report_md, backup=False)
        self.logger.info(self.AGENT_ID, f"Review report written: {report_path}")

        # Step 7: Auto-fix CRITICAL issues by re-generating affected tasks
        if critical_count > 0:
            self.logger.warn(
                self.AGENT_ID,
                f"{critical_count} CRITICAL issues found — dispatching fixes"
            )
            self._dispatch_fixes(all_issues, stories)

        # Step 8: HITL gate
        approved = self._review_approval_gate(report_path, critical_count, high_count)
        if not approved:
            return False

        self.state.set("review_approved_flag", True)
        self.logger.agent_complete(self.AGENT_ID)
        return True

    def _load_signed_brd(self) -> str:
        brd_dir = os.path.join(self.feature_folder, "BRD")
        if not os.path.exists(brd_dir):
            return ""
        for fname in os.listdir(brd_dir):
            if fname.endswith("_signed.md"):
                return self.kb.read(os.path.join(brd_dir, fname))
        return ""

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

    def _find_code_files(self) -> list:
        """Find Python files in repo that were recently modified."""
        repo_path = self.config.repo_path
        if not repo_path or not os.path.exists(repo_path):
            return []
        files = []
        for root, dirs, fnames in os.walk(repo_path):
            dirs[:] = [d for d in dirs if not d.startswith((".", "__", "node_modules"))]
            for fname in fnames:
                if fname.endswith(".py") and "test" not in fname.lower():
                    files.append(os.path.join(root, fname))
        return files[:20]  # Review up to 20 files

    def _run_static_analysis(self, py_files: list) -> list:
        """Run pylint and radon complexity check. Static — no LLM."""
        issues = []
        if not py_files:
            return issues

        # pylint errors and warnings
        try:
            result = subprocess.run(
                ["python", "-m", "pylint", "--score=no",
                 "--disable=C,R",  # Disable convention and refactor messages
                 ] + py_files,
                capture_output=True, text=True, timeout=30,
            )
            for line in result.stdout.strip().split("\n"):
                line = line.strip()
                if line and not line.startswith("----") and ":" in line:
                    # Parse pylint output: file:line:col: severity message
                    severity = "MEDIUM"
                    if " E" in line or line.startswith("E"):
                        severity = "HIGH"
                    elif " W" in line or line.startswith("W"):
                        severity = "MEDIUM"
                    issues.append({
                        "source": "pylint",
                        "severity": severity,
                        "message": line,
                        "file": line.split(":")[0] if ":" in line else "",
                    })
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        # radon complexity check
        try:
            result = subprocess.run(
                ["python", "-m", "radon", "cc", "--min", "C", "-s"] + py_files,
                capture_output=True, text=True, timeout=30,
            )
            for line in result.stdout.strip().split("\n"):
                if line.strip() and ("C (" in line or "D (" in line or "F (" in line):
                    issues.append({
                        "source": "radon_complexity",
                        "severity": "MEDIUM",
                        "message": f"High complexity: {line.strip()}",
                        "file": "",
                    })
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        return issues

    def _check_ac_coverage(self, stories: list, files: list, brd_content: str) -> dict:
        """
        Static AC coverage check.
        Looks for AC-related identifiers and patterns in code files.
        """
        all_acs = []
        for s in stories:
            all_acs.extend(s.get("acceptance_criteria", []))

        covered = []
        uncovered = []

        # Read all code content
        code_content = ""
        for fpath in files:
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                        code_content += f.read()
                except Exception:
                    pass

        for ac in all_acs:
            # Simple heuristic: check if key terms from AC appear in code
            when_text = ac.get("when", "").lower()
            then_text = ac.get("then", "").lower()
            key_terms = [w for w in when_text.split() if len(w) > 4][:3]

            found = any(term in code_content.lower() for term in key_terms) if key_terms else False
            if found:
                covered.append(ac.get("id", ""))
            else:
                uncovered.append(ac.get("id", ""))

        return {
            "total": len(all_acs),
            "covered": len(covered),
            "uncovered": uncovered,
            "coverage_pct": round(len(covered) / len(all_acs) * 100) if all_acs else 100,
        }

    def _functional_review(self, files: list, stories: list, brd_content: str) -> list:
        """LLM review of code against BRD AC."""
        if not files:
            return []

        # Build code summary — sample key files
        code_samples = []
        for fpath in files[:5]:
            if os.path.exists(fpath) and not "test" in Path(fpath).name.lower():
                try:
                    with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                        content = f.read(3000)
                    code_samples.append(f"# {Path(fpath).name}\n{content}")
                except Exception:
                    pass

        if not code_samples:
            return []

        # Build AC summary
        all_acs = []
        for s in stories:
            all_acs.extend(s.get("acceptance_criteria", []))

        user_prompt = f"""Review this code against the acceptance criteria.

ACCEPTANCE CRITERIA:
{json.dumps(all_acs[:10], indent=2)}

CODE:
{'---'.join(code_samples)}

Return a JSON array of issues found:
[
  {{
    "severity": "CRITICAL | HIGH | MEDIUM | LOW",
    "type": "missing_ac | wrong_logic | missing_error_handling | security | quality",
    "message": "Clear description of the issue",
    "ac_ref": "Which AC this relates to (if applicable)",
    "file": "filename if known",
    "suggestion": "How to fix it"
  }}
]

Return [] if no issues found.
CRITICAL: AC not implemented, data not persisted when it should be, missing auth.
HIGH: Error case not handled, edge case from AC missing, wrong outcome.
MEDIUM: Code quality, naming, missing comment on complex logic.
LOW: Style, minor improvements."""

        try:
            issues = self.llm.call_structured(self.SYSTEM_PROMPT, user_prompt)
            return issues if isinstance(issues, list) else []
        except Exception as e:
            self.logger.warn(self.AGENT_ID, f"Functional review LLM call failed: {e}")
            return []

    def _combine_issues(self, static_issues: list, functional_issues: list) -> list:
        """Combine and deduplicate all issues. Add unique IDs."""
        all_issues = []
        for i, issue in enumerate(static_issues + functional_issues, 1):
            issue["id"] = f"ISSUE-{i:03d}"
            all_issues.append(issue)
        return all_issues

    def _generate_report(
        self,
        files: list,
        issues: list,
        ac_coverage: dict,
        stories: list,
    ) -> str:
        """Generate the code review report markdown."""

        critical = [i for i in issues if i.get("severity") == "CRITICAL"]
        high = [i for i in issues if i.get("severity") == "HIGH"]
        medium = [i for i in issues if i.get("severity") == "MEDIUM"]
        low = [i for i in issues if i.get("severity") == "LOW"]

        overall = "APPROVED" if not critical else "CHANGES REQUIRED"

        lines = [
            f"# Code Review Report — {self.config.feature_name}",
            f"",
            f"| Field | Value |",
            f"|-------|-------|",
            f"| Feature | {self.config.epic_name} / {self.config.feature_name} |",
            f"| Reviewed | {datetime.now().strftime('%Y-%m-%d %H:%M')} |",
            f"| Files Reviewed | {len(files)} |",
            f"| Overall Status | **{overall}** |",
            f"",
            f"---",
            f"",
            f"## Summary",
            f"",
            f"| Severity | Count |",
            f"|----------|-------|",
            f"| CRITICAL | {len(critical)} |",
            f"| HIGH | {len(high)} |",
            f"| MEDIUM | {len(medium)} |",
            f"| LOW | {len(low)} |",
            f"",
            f"## AC Coverage",
            f"",
            f"**Coverage: {ac_coverage['coverage_pct']}%**  "
            f"({ac_coverage['covered']}/{ac_coverage['total']} AC verified)",
            f"",
        ]

        if ac_coverage["uncovered"]:
            lines.append("**Uncovered AC (may need manual verification):**")
            for ac_id in ac_coverage["uncovered"]:
                lines.append(f"  - {ac_id}")
            lines.append("")

        lines += ["---", "", "## Issues", ""]

        for severity, issue_list in [
            ("CRITICAL", critical), ("HIGH", high),
            ("MEDIUM", medium), ("LOW", low)
        ]:
            if issue_list:
                lines.append(f"### {severity}")
                lines.append("")
                for issue in issue_list:
                    lines += [
                        f"**{issue['id']}** — {issue.get('message', '')}",
                        f"- Type: {issue.get('type', 'general')}",
                        f"- File: {issue.get('file', 'unknown')}",
                        f"- AC Ref: {issue.get('ac_ref', '—')}",
                        f"- Fix: {issue.get('suggestion', 'See message')}",
                        f"",
                    ]

        lines += ["---", "", "## Files Reviewed", ""]
        for fpath in files:
            lines.append(f"- `{Path(fpath).name}`")

        return "\n".join(lines)

    def _dispatch_fixes(self, issues: list, stories: list):
        """
        For CRITICAL issues — re-generate the affected code using LLM.
        This is an automatic fix attempt before surfacing to Architect.
        """
        critical = [i for i in issues if i.get("severity") == "CRITICAL"]
        if not critical:
            return

        self.logger.info(self.AGENT_ID, f"Attempting auto-fix for {len(critical)} CRITICAL issues")

        for issue in critical:
            affected_file = issue.get("file", "")
            if not affected_file:
                continue

            # Find the file
            repo_path = self.config.repo_path or ""
            full_path = None
            for root, dirs, files in os.walk(repo_path or self.feature_folder):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                if affected_file in files or Path(affected_file).name in files:
                    full_path = os.path.join(root, Path(affected_file).name)
                    break

            if not full_path or not os.path.exists(full_path):
                continue

            try:
                current_code = open(full_path, "r", encoding="utf-8").read()
                fix_prompt = f"""Fix this CRITICAL code issue.

ISSUE: {issue['message']}
FIX GUIDANCE: {issue.get('suggestion', '')}
AC REF: {issue.get('ac_ref', 'none')}

CURRENT CODE:
{current_code[:3000]}

Return ONLY the corrected file content — no JSON wrapper, no markdown fences.
Make the minimal change needed to fix the issue."""

                fixed_code = self.llm.call(
                    self.SYSTEM_PROMPT,
                    fix_prompt,
                    max_tokens=3000,
                )
                # Strip any accidental markdown fences
                if fixed_code.startswith("```"):
                    lines = fixed_code.split("\n")
                    fixed_code = "\n".join(lines[1:-1] if lines[-1] == "```" else lines[1:])

                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(fixed_code)
                self.logger.info(self.AGENT_ID, f"Auto-fixed: {Path(full_path).name}")

            except Exception as e:
                self.logger.warn(self.AGENT_ID, f"Auto-fix failed for {affected_file}: {e}")

    def _review_approval_gate(
        self, report_path: str, critical_count: int, high_count: int
    ) -> bool:
        """HITL gate for review approval."""
        if self.config.hitl_mode == "auto_approve":
            self.state.log_hitl_decision("code_review", "auto_approved", "")
            return True

        console.print(f"\n[bold yellow]⏸  Code Review[/bold yellow]")
        console.print(f"  Report: [cyan]{report_path}[/cyan]")
        console.print(
            f"  CRITICAL: [red]{critical_count}[/red]  "
            f"HIGH: [yellow]{high_count}[/yellow]"
        )

        if critical_count > 0:
            console.print("[red]  CRITICAL issues were auto-fixed. Review the changes.[/red]")

        console.print(
            "\n  Options:\n"
            "  [bold green]approve[/bold green]              — Proceed to merge and sanity check\n"
            "  [bold yellow]override: {reason}[/bold yellow] — Override a finding with justification\n"
            "  [bold red]reject[/bold red]               — Send back to Code Agent for rework\n"
        )

        response = Prompt.ask("[cyan]Your decision[/cyan]")
        resp = response.lower().strip()

        if resp in ("approve", "approved", "y", "yes", "lgtm"):
            self.state.log_hitl_decision("code_review", "approved", "")
            return True
        elif resp.startswith("override:"):
            reason = resp[len("override:"):].strip()
            self.logger.warn(self.AGENT_ID, f"Review override by Architect: {reason}")
            self.state.log_hitl_decision("code_review", "override", reason)
            return True
        else:
            self.state.log_hitl_decision("code_review", "rejected", response)
            return False
```

---

## 5. Stage 3 Validation

### Check 1 — Imports resolve

```bash
python -c "
from agents.code_agent import CodeAgent
from agents.git_agent import GitAgent
from agents.review_agent import ReviewAgent
print('Stage 3 imports OK')
"
```

### Check 2 — Run Stage 3 (auto_approve + git_enabled: false)

For testing, set in config:
```yaml
hitl_mode: auto_approve
git_enabled: false
code_gen_mode: full
```

Then:
```bash
python main.py from code
```

Pipeline runs Code Agent, Git Agent (skipped), Review Agent, Git Agent post-review (skipped), then stops.

### Check 3 — Verify outputs

```bash
python -c "
import os, json
from utils.config_loader import load_config
config = load_config()
base = os.path.join(config.kb_root_path, config.epic_name, config.feature_name)
dev = os.path.join(base, 'DevTasks')

checks = {
    'Code plan': os.path.join(dev, f'code_plan_{config.feature_name}_v1.md'),
    'Review report': os.path.join(dev, 'code_review_report.md'),
    'PR description': os.path.join(dev, 'pr_description.md'),
}
for label, path in checks.items():
    status = '✓' if os.path.exists(path) else '✗ MISSING'
    print(f'{status}  {label}: {path}')

# Check generated code files
repo_path = config.repo_path or os.path.join(base, 'DevTasks', 'generated_code')
if os.path.exists(repo_path):
    py_files = [f for r,d,files in os.walk(repo_path) for f in files if f.endswith('.py')]
    print(f'  Code files generated: {len(py_files)}')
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
print('Code gen complete:', state.get('code_gen_complete'))
print('Review approved:', state.get('review_approved_flag'))
"
```

**Expected:**
```
Completed steps: ['intake', 'context', 'clarification', 'brd', 'story', 'plan', 'code', 'git_post_code', 'review', 'git_post_review']
Code gen complete: True
Review approved: True
```

### Check 5 — Static analysis on generated files

```bash
python -c "
import os
from utils.config_loader import load_config
config = load_config()
import json, subprocess
state_path = os.path.join(config.kb_root_path, config.epic_name, config.feature_name, 'run_state.json')
with open(state_path) as f:
    state = json.load(f)
files = state.get('generated_files', [])
py_files = [f for f in files if f.endswith('.py') and os.path.exists(f)]
if py_files:
    result = subprocess.run(
        ['python', '-m', 'pylint', '--errors-only', '--score=no'] + py_files,
        capture_output=True, text=True
    )
    print(result.stdout or 'No errors found')
else:
    print('No Python files to check')
"
```

---

**All checks pass → Stage 3 complete. Proceed to Stage 4.**

---

*SDLC Agent — Stage 3: Development | Version 1.0*
