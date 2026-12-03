# utils/llm_client.py

import os
import time
import click
from typing import Optional
from utils.config_loader import SDLCConfig, get_api_key


class LLMClient:
    """
    Unified LLM client for Anthropic Claude, GitHub Copilot (hosted & vscode proxy), and OpenAI.
    All agents use this — never import anthropic or openai directly.
    """

    # GitHub Copilot uses OpenAI-compatible endpoint
    COPILOT_BASE_URL = "https://api.githubcopilot.com"
    MAX_RETRIES = 3
    RETRY_DELAY = 2  # seconds

    def __init__(self, config: SDLCConfig):
        self.provider = config.llm_provider
        self.model = config.llm_model
        self.api_key = get_api_key(self.provider)
        self._client = self._init_client()
        self.total_tokens_used = 0

    def _init_client(self):
        if self.provider == "anthropic":
            import anthropic
            return anthropic.Anthropic(api_key=self.api_key)
        elif self.provider == "copilot":
            from openai import OpenAI
            return OpenAI(
                api_key=self.api_key,
                base_url=self.COPILOT_BASE_URL,
            )
        elif self.provider == "openai":
            from openai import OpenAI
            return OpenAI(api_key=self.api_key)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    def call(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        temperature: float = 0.3,
    ) -> str:
        """
        Make a single LLM call. Returns the response text.
        Handles retries on transient errors.
        Raises RuntimeError if all retries fail.
        """
        for attempt in range(1, self.MAX_RETRIES + 1):
            try:
                if self.provider == "anthropic":
                    return self._call_anthropic(system_prompt, user_prompt, max_tokens, temperature)
                elif self.provider == "copilot":
                    return self._call_copilot(system_prompt, user_prompt, max_tokens, temperature)
                elif self.provider == "openai":
                    return self._call_openai(system_prompt, user_prompt, max_tokens, temperature)
            except Exception as e:
                if attempt == self.MAX_RETRIES:
                    raise RuntimeError(
                        f"LLM call failed after {self.MAX_RETRIES} attempts. "
                        f"Last error: {str(e)}"
                    )
                time.sleep(self.RETRY_DELAY * attempt)

    def _call_anthropic(
        self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float
    ) -> str:
        response = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        self.total_tokens_used += response.usage.input_tokens + response.usage.output_tokens
        return response.content[0].text

    def _call_copilot(
        self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float
    ) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        if response.usage:
            self.total_tokens_used += response.usage.total_tokens
        return response.choices[0].message.content

    def _call_openai(
        self, system_prompt: str, user_prompt: str, max_tokens: int, temperature: float
    ) -> str:
        response = self._client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        if response.usage:
            self.total_tokens_used += response.usage.total_tokens
        return response.choices[0].message.content

    def call_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
    ) -> dict:
        """
        LLM call that expects a JSON response.
        Strips markdown fences if present. Parses and returns dict.
        Raises ValueError if response cannot be parsed as JSON.
        """
        import json
        response_text = self.call(
            system_prompt=system_prompt + "\n\nRespond ONLY with valid JSON. No preamble, no markdown fences.",
            user_prompt=user_prompt,
            max_tokens=max_tokens,
            temperature=0.1,  # Lower temperature for structured output
        )
        # Strip markdown fences if model adds them despite instruction
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            cleaned = "\n".join(lines[1:-1]) if lines[-1] == "```" else "\n".join(lines[1:])

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as e:
            raise ValueError(
                f"LLM returned invalid JSON.\nError: {e}\nResponse: {cleaned[:500]}"
            )

    def test_connection(self) -> bool:
        """Quick connection test. Returns True on success."""
        try:
            response = self.call(
                system_prompt="You are a test assistant.",
                user_prompt="Reply with exactly: Hello from Claude.",
                max_tokens=20,
            )
            return "Hello" in response
        except Exception:
            return False


# ── CLI test command ──────────────────────────────────────────────
# Run: python utils/llm_client.py --test
@click.command()
@click.option("--test", is_flag=True, help="Test LLM connection")
def cli(test):
    if test:
        from utils.config_loader import load_config
        config = load_config()
        client = LLMClient(config)
        click.echo(f"Testing LLM connection...")
        click.echo(f"Provider: {config.llm_provider} ({config.llm_model})")
        if client.test_connection():
            click.echo("Status: OK")
        else:
            click.echo("Status: FAILED — check your API key and network connection")


if __name__ == "__main__":
    cli()
