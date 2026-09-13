"""Wave orchestration facade.

The generic LLM wave machinery lives in ``_runner_llm``. Wave 8 is intentionally
not an LLM wave: it is the deterministic media assembly boundary that must mint
``media_`` / ``image_`` / ``sound_`` / ``video_`` leaves before Video v2 begins.
Keeping that exception here makes the execution order explicit without teaching
the semantic agent runner to infer or repair story truth.
"""
from __future__ import annotations

from storyatom.package.media import assemble as assemble_media
from storyatom.store.query import registry
from storyatom.waves.spec import agents_for, patch_targets_for
from storyatom.waves import _runner_llm as _impl

# Preserve the historical runner module surface, including private helpers used
# by diagnostics/tests. Only WaveRunner itself is replaced below.
for _name, _value in vars(_impl).items():
    if not _name.startswith("__"):
        globals()[_name] = _value

_BaseWaveRunner = _impl.WaveRunner


class PackagingWaveFailed(RuntimeError):
    """Wave 8 failed to mint the mechanical package required by later video waves."""


class WaveRunner(_BaseWaveRunner):
    """Generic wave runner plus deterministic post-wave hooks and Wave 8 packaging."""

    async def run_agent(self, spec, *, primer=None):
        if getattr(self.policy, 'story_profile', None) == 'storyatom.semantic_only/v1':
            from storyatom.contracts.semantic_profile import semantic_profile
            plan = semantic_profile(profile=self.policy.story_profile, freedom=self.policy.freedom.tier,
                scope=self.policy.scope.name, expand_prompt=self.policy.expand_prompt)
            if spec.name not in {call['agent'] for call in plan['calls']}:
                raise AuthoringWaveFailed('semantic_profile_agent_forbidden: ' + spec.name)
        return await super().run_agent(spec, primer=primer)

    async def run(self, waves=None):
        if getattr(self.policy, 'story_profile', None) == 'storyatom.semantic_only/v1':
            from storyatom.contracts.semantic_profile import semantic_profile
            allowed = semantic_profile(profile=self.policy.story_profile, freedom=self.policy.freedom.tier,
                scope=self.policy.scope.name, expand_prompt=self.policy.expand_prompt)['waves']
            waves = list(allowed if waves is None else waves)
            if (any(w not in allowed for w in waves) or len(waves) != len(set(waves))
                    or waves != sorted(waves, key=lambda w: allowed.index(w))):
                raise AuthoringWaveFailed('semantic_profile_wave_forbidden: invalid saved-profile dispatch order')
        return await super().run(waves)

    async def run_wave(self, wave: str):
        if float(wave) >= 4:
            await self._prepare_audience_context()
        if getattr(self.policy, 'story_profile', None) == 'storyatom.semantic_only/v1':
            from storyatom.contracts.semantic_profile import semantic_profile
            allowed = semantic_profile(profile=self.policy.story_profile, freedom=self.policy.freedom.tier,
                scope=self.policy.scope.name, expand_prompt=self.policy.expand_prompt)['waves']
            if wave not in allowed:
                raise AuthoringWaveFailed('semantic_profile_wave_forbidden: saved policy excludes wave ' + wave)
        unfinished = self.store.unfinished_authoring_calls(scope=self.policy.scope.name)
        # Resuming at a later wave cannot bypass a checkpoint's known gap.
        # The owning wave can be explicitly rerun; successful exact subjects
        # supersede their earlier call results without deleting that history.
        order = {name: index for index, name in enumerate(WAVE_ORDER)}
        blocked = [call for call in unfinished if call['wave'] != wave and (
            call['wave'] not in order or wave not in order
            or order[call['wave']] < order[wave]
        )]
        if blocked:
            owners = ', '.join(sorted({call['agent'] for call in blocked}))
            raise AuthoringWaveFailed(
                f'authoring_incomplete: Story Atom must complete {owners} before wave {wave}'
            )
        if wave == "8":
            return await self._run_wave_eight()

        if wave == "3":
            # Recovery may begin at Chrono with a historical speech registry.
            # Reconcile only mechanical children from preserved paid Dialogue.
            self._assemble_speech_tags(("dlg_",), "2.5")
        report = await super().run_wave(wave)
        if wave == '3.4':
            await self._prepare_audience_context()
        return report

    def _before_wave_snapshot(self, wave: str) -> None:
        if wave == "2.5":
            self._assemble_speech_tags(("dlg_",), wave)

    async def _prepare_audience_context(self):
        if self.audience_context is None or self._audience_attempted:
            return
        self._audience_attempted = True
        try:
            self._audience_artifact = await self.audience_context.prepare(
                store=self.store, source=self.grid.render(), scope=self.policy.scope.name)
        except Exception:
            # Host integration failures are optional-context failures too.
            self._audience_artifact = None
        self._emit('audience_context.ready' if self._audience_artifact else 'audience_context.unavailable')

    def _assemble_speech_tags(self, parent_prefixes: tuple[str, ...], wave: str) -> None:
        from storyatom.package.speech_tags import assemble_speech_tags

        pack = assemble_speech_tags(
            self.store, run=self.run_id, parent_prefixes=parent_prefixes
        )
        self._emit(
            "wave.speech_tags",
            wave=wave,
            parent_prefixes=list(parent_prefixes),
            parents=int(pack.get("parents_processed") or 0),
            nodes_written=int(pack.get("nodes_written") or 0),
            nodes_retired=list(pack.get("nodes_retired") or []),
        )

    async def _run_wave_eight(self):
        wave = "8"
        specs = agents_for(wave, self.policy)
        if specs:
            names = ", ".join(spec.name for spec in specs)
            raise PackagingWaveFailed(
                f"wave 8 is mechanical-only but the scheduler attempted to dispatch: {names}"
            )

        self._emit("wave.start", wave=wave, agents=[])
        report = WaveReport(wave=wave)
        self.report.waves.append(report)
        self._wave = report
        package = None
        try:
            package = assemble_media(self.store, run=self.run_id)

            scope = self.policy.scope.name
            pictures = [
                node
                for prefix in patch_targets_for(self.policy)
                for node in registry(self.store, prefix, scope=scope)
            ]
            required_prefixes = ("media_", "image_", "sound_", "video_")
            missing: list[str] = []
            for picture in pictures:
                for prefix in required_prefixes:
                    cid = f"{prefix}{picture.cid}"
                    if self.store.node(cid, scope=scope) is None:
                        missing.append(cid)

            if missing:
                preview = ", ".join(missing[:12])
                if len(missing) > 12:
                    preview += f", … (+{len(missing) - 12} more)"
                problem = (
                    f"wave 8 mechanical package closure failed: {len(missing)} required "
                    f"package node(s) are missing after assemble(): {preview}"
                )
                report.problems.append(problem)
                raise PackagingWaveFailed(problem)

            self._open_gate_if_due(report)
        finally:
            self._write_run_report()
            self._write_wave_score(wave)
            self._write_outline(wave)
            self._write_scripts(wave)

        counts = (package or {}).get("counts") or {}
        self._emit(
            "wave.package",
            wave=wave,
            pictures=len(pictures),
            nodes_written=int(counts.get("nodes_written") or 0),
            video=int(counts.get("video") or 0),
        )
        self._emit(
            "wave.done",
            wave=wave,
            writes=int(counts.get("nodes_written") or 0),
            problems=len(report.all_problems),
            gated=report.gate is not None,
        )
        return report


__all__ = list(_impl.__all__) + ["PackagingWaveFailed"]
