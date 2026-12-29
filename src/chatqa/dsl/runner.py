"""Executes a loaded YAML conversation against any driver and collects evaluator results."""

from __future__ import annotations

from dataclasses import dataclass, field

from chatqa.core.exceptions import UnsupportedOperation
from chatqa.core.models import BotTurn, Transcript
from chatqa.drivers.base import Capability, ChatbotDriver
from chatqa.dsl.loader import LoadedTest
from chatqa.dsl.models import Step
from chatqa.evaluators.base import EvalResult
from chatqa.evaluators.registry import evaluate

NEEDS = {"carousel_count": Capability.CAROUSEL, "quick_replies_include": Capability.QUICK_REPLIES}


@dataclass
class StepResult:
    step: Step
    turn: BotTurn | None
    evals: list[EvalResult]

    @property
    def passed(self) -> bool:
        return all(e.passed for e in self.evals)


@dataclass
class RunResult:
    steps: list[StepResult] = field(default_factory=list)
    transcript: Transcript = field(default_factory=Transcript)
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and all(s.passed for s in self.steps)


@dataclass
class ConversationResult:
    test: LoadedTest
    runs: list[RunResult]

    @property
    def pass_rate(self) -> float:
        return sum(r.passed for r in self.runs) / len(self.runs) if self.runs else 0.0

    @property
    def passed(self) -> bool:
        return self.pass_rate >= self.test.test.pass_rate

    def failure_report(self) -> str:
        lines = [f"{self.test.test_id}: pass rate {self.pass_rate:.0%} "
                 f"(needs {self.test.test.pass_rate:.0%}, {len(self.runs)} run(s))"]
        for i, run in enumerate(self.runs, 1):
            if run.passed:
                continue
            lines.append(f"--- run {i} ---")
            if run.error:
                lines.append(f"error: {run.error}")
            for s in run.steps:
                for e in s.evals:
                    if not e.passed:
                        said = s.step.user or s.step.quick_reply or s.step.action or s.step.upload or s.step.voice
                        lines.append(f"  step '{said}': {e}")
                        if s.turn is not None:
                            lines.append(f"    bot said: {s.turn.text[:300]!r}")
        return "\n".join(lines)


class ConversationRunner:
    def __init__(self, driver: ChatbotDriver) -> None:
        self.driver = driver

    def run(self, loaded: LoadedTest) -> ConversationResult:
        runs = []
        for i in range(max(loaded.test.repeat, 1)):
            if i > 0:
                self.driver.restart_conversation()
            runs.append(self._run_once(loaded))
        return ConversationResult(loaded, runs)

    def _run_once(self, loaded: LoadedTest) -> RunResult:
        result = RunResult()
        start = len(self.driver.transcript.entries)
        try:
            for step in loaded.steps:
                turn = self._execute(step)
                evals = self._evaluate(step, turn) if turn is not None else []
                result.steps.append(StepResult(step, turn, evals))
        except UnsupportedOperation:
            raise  # this platform can't do the step: the test is skipped with the reason, not failed
        except Exception as exc:  # a timeout or missing element fails the run with a readable reason
            result.error = f"{type(exc).__name__}: {exc}"
        result.transcript = Transcript(self.driver.transcript.entries[start:])
        return result

    def _evaluate(self, step: Step, turn: BotTurn) -> list[EvalResult]:
        """Checks for things this platform cannot show (e.g. cards on WhatsApp) are skipped, not failed."""
        hidden = [k for k in step.expect if k in NEEDS and not self.driver.supports(NEEDS[k])]
        shown = {k: v for k, v in step.expect.items() if k not in hidden}
        return [*evaluate(turn, shown, self.driver.profile, self.driver.read_state),
                *(EvalResult.skip(k, f"{self.driver.platform} here has no {NEEDS[k]}") for k in hidden)]

    def _execute(self, step: Step) -> BotTurn | None:
        d = self.driver
        if step.user is not None:
            return d.ask(step.user)
        if step.quick_reply is not None:
            return d.choose_quick_reply(step.quick_reply)
        if step.carousel_item is not None:
            d.transcript.add_user(f"[carousel] item {step.carousel_item}")
            d.select_carousel_item(step.carousel_item)
            return d._record(d.wait_for_bot_reply())
        if step.upload is not None:
            return d.upload_file(d.profile.root / step.upload)
        if step.voice is not None:
            return d.send_voice(d.profile.root / step.voice)
        if step.action == "restart":
            d.restart_conversation()
            return None
        raise ValueError(f"Unsupported step: {step}")
