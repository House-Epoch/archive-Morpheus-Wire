"""Scene-level timestamped video prompts (wave 9).

After wave-8 media assemble, each picture has a `video_` leaf. Wave 9
(`video_prompt_agent`, **grok-4.3**) — or mechanical
`attach_container_video_prompts` — reads all frames in a container and writes
one `video_prompt` onto every `video_{frame}` under it.

**Continuous segments:** frames that can play as one **continuous camera shot**
(same view / shot size / angle — not merely same location) are tagged and
grouped; each group is at most **10.00 seconds**. Multiple events inside a
group keep their own sub-stamps and `dlg=` ids.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom.store.db import Node, Store

__all__ = [
    "MAX_GROUP_SECONDS",
    "SECONDS_PER_FRAME",
    "VIDEO_PROMPT_FIELD",
    "attach_container_video_prompts",
    "build_container_video_prompt",
    "frames_for_container",
    "group_continuous_segments",
    "write_video_prompt",
]

VIDEO_PROMPT_FIELD = "video_prompt"
PACKAGE_AGENT = "package_agent"
VIDEO_PROMPT_AGENT = "video_prompt_agent"
VIDEO_PROMPT_WAVE = "9"

# Default seconds of clip time mapped to each delivery-order step.
SECONDS_PER_FRAME = 2.0
# Largest continuous stitch window the agent may hold as one generation unit.
MAX_GROUP_SECONDS = 10.0


def frames_for_container(store: Store, container_id: str) -> list[Node]:
    """Picture nodes under a wave-4 container, in delivery order."""
    base = getattr(store, "base", store)
    if container_id.startswith("scene_"):
        frames = [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
            or _frame_belongs(n, container_id)
        ]
    elif container_id.startswith("page_"):
        panels = [
            n
            for n in base.nodes(prefix="panel_")
            if n.cid.startswith(f"panel_{container_id}_")
            or (n.fields or {}).get("page_id") == container_id
        ]
        frames = panels or [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
        ]
    elif container_id.startswith("cut_"):
        frames = [
            n
            for n in base.nodes(prefix="frame_")
            if n.cid.startswith(f"frame_{container_id}_")
            or (n.fields or {}).get("of") == container_id
        ]
    else:
        frames = []

    def order_key(node: Node) -> tuple[int, str]:
        raw = (node.fields or {}).get("delivery_order")
        try:
            return (int(raw), node.cid)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return (10**9, node.cid)

    return sorted(frames, key=order_key)


def _frame_belongs(frame: Node, scene_id: str) -> bool:
    f = frame.fields or {}
    evt_id = f.get("evt_id") or f.get("of")
    return isinstance(evt_id, str) and scene_id in evt_id


# --------------------------------------------------------------------------- #
# Continuous grouping (≤ 10s per segment)
# --------------------------------------------------------------------------- #


@dataclass
class FrameBeat:
    """One picture's package snapshot for grouping + prompt assembly."""

    index: int
    frame: Node
    t0: float
    t1: float
    clip_s: float
    order: int
    loc: str
    cond: str
    place_id: str
    camera_key: str  # shot|angle|view — identity of the camera setup
    transition: str  # open | hold | cut | move (into this beat from previous)
    continuous_with_prev: bool  # True ≈ same continuous camera shot
    dlg_ids: list[str]
    video: dict[str, Any]
    sound_leaf: dict[str, Any]
    image: dict[str, Any]


@dataclass
class ContinuousGroup:
    """One stitchable window: one or more continuous beats, duration ≤ max."""

    group_id: int
    beats: list[FrameBeat] = field(default_factory=list)

    @property
    def t0(self) -> float:
        return self.beats[0].t0 if self.beats else 0.0

    @property
    def t1(self) -> float:
        return self.beats[-1].t1 if self.beats else 0.0

    @property
    def duration_s(self) -> float:
        return max(0.0, self.t1 - self.t0)

    @property
    def frame_ids(self) -> list[str]:
        return [b.frame.cid for b in self.beats]

    @property
    def continuous(self) -> bool:
        return len(self.beats) > 1


def group_continuous_segments(
    beats: list[FrameBeat],
    *,
    max_group_seconds: float = MAX_GROUP_SECONDS,
) -> list[ContinuousGroup]:
    """Pack beats into continuous **camera-shot** groups, each ≤ max_group_seconds.

    A beat may join the open group only if:
    - it is the same continuous camera shot as the previous beat, and
    - adding its clip would not exceed the allowance.

    Shot changes (view / size / angle) force a new group even if time remains.
    """
    if not beats:
        return []
    groups: list[ContinuousGroup] = []
    current = ContinuousGroup(group_id=1, beats=[beats[0]])
    for beat in beats[1:]:
        can_continue = beat.continuous_with_prev
        would_fit = (current.duration_s + beat.clip_s) <= max_group_seconds + 1e-9
        if can_continue and would_fit:
            current.beats.append(beat)
        else:
            groups.append(current)
            current = ContinuousGroup(group_id=len(groups) + 1, beats=[beat])
    groups.append(current)
    for i, g in enumerate(groups, start=1):
        g.group_id = i
    return groups


def _camera_key(
    frame: Node,
    video: dict[str, Any],
    image: dict[str, Any],
) -> str:
    """Identity of the camera setup: shot | angle | view.

    Continuous means **same camera shot** (or compatible continuation), not
    merely same location. Empty fields are omitted so a missing angle does not
    invent a mismatch.
    """
    ff = frame.fields or {}
    cam = video.get("camera") if isinstance(video.get("camera"), dict) else {}
    shot = str(cam.get("shot") or ff.get("shot") or "").strip().lower()
    angle = str(cam.get("angle") or ff.get("angle") or "").strip().lower()
    view = str(
        cam.get("view") or ff.get("view") or video.get("view") or ""
    ).strip().lower()
    parts = [p for p in (shot, angle, view) if p]
    return "|".join(parts) if parts else ""


def _same_camera_shot(prev_key: str, key: str) -> bool:
    """True when keys describe the same (or continuable) camera setup."""
    if not prev_key or not key:
        return False
    if prev_key == key:
        return True
    # Compatible continuation: same view bearing, shot size may hold if angle matches
    prev_parts = prev_key.split("|")
    parts = key.split("|")
    # Prefer matching view (last token when present)
    prev_view = prev_parts[-1] if prev_parts else ""
    view = parts[-1] if parts else ""
    if prev_view and view and prev_view == view:
        # same view: allow only if shot matches when both set
        prev_shot = prev_parts[0] if len(prev_parts) >= 1 else ""
        shot = parts[0] if len(parts) >= 1 else ""
        if prev_shot and shot and prev_shot != shot:
            return False
        return True
    return False


def _collect_beats(
    store: Store,
    frames: list[Node],
    *,
    seconds_per_frame: float,
) -> list[FrameBeat]:
    from storyatom.package.media import package_picture

    beats: list[FrameBeat] = []
    prev_loc = ""
    prev_cond = ""
    prev_place_id = ""
    prev_camera = ""
    clip_s = float(seconds_per_frame)

    for index, frame in enumerate(frames):
        t0 = index * clip_s
        t1 = t0 + clip_s
        kind = "panel" if frame.cid.startswith("panel_") else "frame"
        pack = package_picture(store, frame, picture_kind=kind)
        media = pack.get("media") or {}
        video = (media.get("video") or {}).get("fields") or {}
        sound_leaf = (media.get("sound") or {}).get("fields") or {}
        image = (media.get("image") or {}).get("fields") or {}

        order = (frame.fields or {}).get("delivery_order")
        if order is None:
            order = index + 1
        try:
            order_i = int(order)
        except (TypeError, ValueError):
            order_i = index + 1

        dlg_ids = _dialogue_ids(video, sound_leaf, frame)
        loc = _location_token(video, image, frame)
        cond = _condition_token(image, video)
        place_id = _place_id(loc)
        cam_key = _camera_key(frame, video, image)

        if index == 0:
            transition = "open"
            continuous = False
        else:
            same_shot = _same_camera_shot(prev_camera, cam_key)
            if same_shot:
                # Same camera shot — continuous take; place/state may still change
                if place_id and prev_place_id and place_id != prev_place_id:
                    transition = "move"  # camera holds, subject/place shifts in shot
                elif cond and prev_cond and cond != prev_cond:
                    transition = "move"
                else:
                    transition = "hold"
                continuous = True
            else:
                # Camera shot changed → editorial cut, not continuous
                transition = "cut"
                continuous = False

        beats.append(
            FrameBeat(
                index=index,
                frame=frame,
                t0=t0,
                t1=t1,
                clip_s=clip_s,
                order=order_i,
                loc=loc,
                cond=cond,
                place_id=place_id,
                camera_key=cam_key,
                transition=transition,
                continuous_with_prev=continuous,
                dlg_ids=dlg_ids,
                video=video,
                sound_leaf=sound_leaf,
                image=image,
            )
        )
        prev_loc, prev_cond, prev_place_id = loc, cond, place_id
        prev_camera = cam_key

    return beats


def build_container_video_prompt(
    store: Store,
    container_id: str,
    *,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    max_group_seconds: float = MAX_GROUP_SECONDS,
) -> str:
    """Timestamped multi-shot video prompt with continuous ≤10s groups.

    Machine-readable::

        video_prompt container=scene_0003 frames=12 duration_s=24.00
          clip_s=2.00 max_group_s=10.00 groups=3

        group=1 continuous=true t=0.00-6.00s duration_s=6.00 frames=3
        frames=frame_a,frame_b,frame_c delivery=1-3
        dlg=dlg_1,dlg_2
        location=loc_…
        continuous_ok=true

          t=0.00-2.00s clip_s=2.00 frame=frame_a delivery=1 dlg=dlg_1
          …
          t=2.00-4.00s …
    """
    base = getattr(store, "base", store)
    frames = frames_for_container(store, container_id)
    if not frames:
        return (
            f"video_prompt container={container_id} frames=0 duration_s=0.00\n"
            f"(no pictures under this container)\n"
        )

    container = base.node(container_id)
    title = ""
    if container is not None:
        title = str((container.fields or {}).get("title") or "")

    beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
    groups = group_continuous_segments(beats, max_group_seconds=max_group_seconds)

    n = len(frames)
    clip_s = float(seconds_per_frame)
    duration_s = n * clip_s
    header = [
        f"video_prompt container={container_id}"
        + (f" title={_slug(title)}" if title else "")
        + f" frames={n} duration_s={duration_s:.2f}"
        + f" clip_s={clip_s:.2f} max_group_s={max_group_seconds:.2f}"
        + f" groups={len(groups)}",
        "# t=START-ENDs clip_s=DUR frame=ID delivery=N dlg=dlg_…",
        "# group= continuous **camera shots** ≤ max_group_s (same shot|angle|view)",
        "# continuous ≠ same location alone — shot change = cut; multi-event keeps sub-stamps",
        "# transition open|hold|cut|move · continuous_ok = same continuous camera take",
        "# inputs: container frames · mov_ (action/performance/phases) · atmosphere · sound_",
        "",
    ]

    body: list[str] = []
    for group in groups:
        g_dlg: list[str] = []
        for b in group.beats:
            for d in b.dlg_ids:
                if d not in g_dlg:
                    g_dlg.append(d)
        deliveries = [b.order for b in group.beats]
        deliv_span = (
            f"{deliveries[0]}-{deliveries[-1]}"
            if len(deliveries) > 1
            else str(deliveries[0])
        )
        loc = group.beats[-1].loc or "—"
        cond = group.beats[-1].cond or "—"
        continuous = "true" if group.continuous else "false"

        body.append(
            f"group={group.group_id} continuous={continuous} "
            f"t={group.t0:.2f}-{group.t1:.2f}s duration_s={group.duration_s:.2f} "
            f"frames={len(group.beats)}"
        )
        body.append(
            f"frames={','.join(group.frame_ids)} delivery={deliv_span}"
        )
        body.append(f"dlg={','.join(g_dlg) if g_dlg else '—'}")
        body.append(f"location={loc}")
        body.append(f"condition={cond}")
        # Camera identity for the group (first beat's setup)
        cam0 = group.beats[0].camera_key or "—"
        body.append(f"camera_shot={cam0}")
        body.append(f"continuous_ok={continuous}")
        body.append(f"enter_transition={group.beats[0].transition}")
        body.append("")

        prev_loc = "—"
        prev_cond = "—"
        for beat in group.beats:
            if beat.index == 0 or beat is group.beats[0]:
                loc_from, cond_from = (
                    ("—", "—")
                    if beat.transition == "open"
                    else (prev_loc, prev_cond)
                )
            else:
                loc_from, cond_from = prev_loc, prev_cond

            dlg_token = ",".join(beat.dlg_ids) if beat.dlg_ids else "—"
            body.append(
                f"  t={beat.t0:.2f}-{beat.t1:.2f}s clip_s={beat.clip_s:.2f} "
                f"frame={beat.frame.cid} delivery={beat.order} dlg={dlg_token}"
            )
            body.append(
                f"  continuous_with_prev={'true' if beat.continuous_with_prev else 'false'}"
            )
            body.append(f"  camera_shot={beat.camera_key or '—'}")
            body.append(
                f"  location_from={loc_from or '—'} location_to={beat.loc or '—'}"
            )
            body.append(
                f"  condition_from={cond_from or '—'} condition_to={beat.cond or '—'}"
            )
            body.append(f"  transition={beat.transition}")

            video = beat.video
            sound_leaf = beat.sound_leaf
            image = beat.image
            if video.get("evt_id"):
                body.append(f"  evt_id={video['evt_id']}")
            if video.get("event"):
                body.append(f"  event={_one_line(video['event'])}")

            # Motion sample + full movement_action_agent (mov_) output
            if video.get("motion"):
                body.append(f"  motion={_one_line(video['motion'])}")
            movements = video.get("movements") or []
            if isinstance(movements, list) and movements:
                body.append("  movements")
                for mov in movements:
                    if not isinstance(mov, dict):
                        body.append(f"    {_one_line(mov)}")
                        continue
                    body.extend(_format_mov_lines(mov, indent="    "))

            if video.get("composition"):
                body.append("  composition")
                body.append(f"  {video['composition']}")
            if video.get("focus"):
                body.append(f"  focus={_one_line(video['focus'])}")
            if video.get("staging"):
                body.append("  position / staging")
                body.append(f"  {video['staging']}")
            cam = video.get("camera") if isinstance(video.get("camera"), dict) else {}
            if cam:
                bits = " ".join(
                    f"{k}={cam[k]}" for k in ("shot", "angle", "view") if cam.get(k)
                )
                if bits:
                    body.append(f"  camera {bits}")
            if video.get("place"):
                body.append(f"  place={_one_line(video['place'])}")

            # Atmosphere (atmosphere_agent → light / weather on picture / image leaf)
            light = video.get("light") or image.get("light") or ""
            weather = video.get("weather") or image.get("weather") or ""
            if light or weather:
                body.append("  atmosphere")
                if light:
                    body.append(f"    light={_one_line(light)}")
                if weather:
                    body.append(f"    weather={_one_line(weather)}")

            # Full sound_ node details
            sound = video.get("sound") if isinstance(video.get("sound"), dict) else {}
            if not sound:
                sound = {
                    "ambience": sound_leaf.get("ambience") or "",
                    "perspective": sound_leaf.get("perspective") or "",
                    "effects": sound_leaf.get("effects") or [],
                    "silence": sound_leaf.get("silence") or "",
                    "voice_treatment": sound_leaf.get("voice_treatment") or "",
                    "speakers": sound_leaf.get("speakers") or [],
                    "dialogue_ids": sound_leaf.get("dialogue_ids") or [],
                }
            else:
                # Merge missing keys from sound leaf
                for key in (
                    "ambience",
                    "perspective",
                    "effects",
                    "silence",
                    "voice_treatment",
                    "speakers",
                    "dialogue_ids",
                ):
                    if not sound.get(key) and sound_leaf.get(key):
                        sound[key] = sound_leaf[key]
            if any(
                sound.get(k)
                for k in (
                    "ambience",
                    "perspective",
                    "effects",
                    "silence",
                    "voice_treatment",
                    "speakers",
                )
            ):
                body.append("  sound")
                if sound.get("ambience"):
                    body.append(f"    ambience={_one_line(sound['ambience'])}")
                if sound.get("perspective"):
                    body.append(f"    perspective={_one_line(sound['perspective'])}")
                for fx in sound.get("effects") or []:
                    body.append(f"    effect={_one_line(fx)}")
                if sound.get("silence"):
                    body.append(f"    silence={_one_line(sound['silence'])}")
                if sound.get("voice_treatment"):
                    body.append(
                        f"    voice_treatment={_one_line(sound['voice_treatment'])}"
                    )
                for sp in sound.get("speakers") or []:
                    if not isinstance(sp, dict):
                        continue
                    name = sp.get("name") or sp.get("cast_id") or ""
                    voice = sp.get("voice") if isinstance(sp.get("voice"), dict) else {}
                    voice_bits = ", ".join(
                        f"{k}={v}" for k, v in voice.items() if v
                    )
                    head = name
                    if voice_bits:
                        head = f"{name} ({voice_bits})" if name else voice_bits
                    if head:
                        body.append(f"    speaker={_one_line(head)}")

            if beat.dlg_ids:
                body.append(f"  dlg_ids={','.join(beat.dlg_ids)}")
            dialogue = video.get("dialogue") or sound_leaf.get("dialogue") or []
            if dialogue:
                body.append("  dialogue")
                for line in dialogue:
                    body.append(f"    {_one_line(line)}")
            else:
                body.append("  dialogue=(none)")

            cast = video.get("cast") or beat.image.get("cast") or []
            if cast:
                body.append("  cast=" + "; ".join(str(c) for c in cast))
            edges = video.get("edges") or []
            if edges:
                body.append("  edges")
                for edge in edges:
                    body.append(f"    {_one_line(edge)}")
            body.append("")
            prev_loc, prev_cond = beat.loc or "—", beat.cond or "—"

        body.append("")  # blank between groups

    return "\n".join(header + body).strip() + "\n"


def write_video_prompt(
    store: Store,
    picture_id: str,
    prompt: str,
    *,
    run: str = "package",
    author: str = VIDEO_PROMPT_AGENT,
) -> str | None:
    """Write `video_prompt` onto `video_{picture}`. Returns cid or None."""
    video_cid = f"video_{picture_id}"
    node = store.node(video_cid)
    if node is None:
        return None
    fields = dict(node.fields or {})
    fields[VIDEO_PROMPT_FIELD] = prompt
    store.write_node(
        cid=video_cid,
        type=node.type or "video",
        wave=VIDEO_PROMPT_WAVE,
        authored_by=author,
        run=run,
        fields=fields,
        scope=node.scope,
        tags={
            "wave": VIDEO_PROMPT_WAVE,
            "kind": "render",
            "authored_by": author,
        },
    )
    return video_cid


def attach_container_video_prompts(
    store: Store,
    *,
    run: str = "package",
    author: str = PACKAGE_AGENT,
    seconds_per_frame: float = SECONDS_PER_FRAME,
    max_group_seconds: float = MAX_GROUP_SECONDS,
    containers: list[str] | None = None,
) -> dict[str, Any]:
    """Mechanical wave-9 baseline: timestamped + continuous groups → video_ leaves."""
    base = getattr(store, "base", store)
    if containers is None:
        containers = []
        for prefix in ("scene_", "page_", "cut_"):
            containers.extend(n.cid for n in base.nodes(prefix=prefix))
        containers = sorted(set(containers))

    written = 0
    by_container: dict[str, Any] = {}
    for cid in containers:
        prompt = build_container_video_prompt(
            store,
            cid,
            seconds_per_frame=seconds_per_frame,
            max_group_seconds=max_group_seconds,
        )
        frames = frames_for_container(store, cid)
        targets: list[str] = []
        for frame in frames:
            out = write_video_prompt(
                store, frame.cid, prompt, run=run, author=author
            )
            if out:
                written += 1
                targets.append(out)
        # group stats for tools
        beats = _collect_beats(store, frames, seconds_per_frame=seconds_per_frame)
        groups = group_continuous_segments(
            beats, max_group_seconds=max_group_seconds
        )
        by_container[cid] = {
            "prompt_chars": len(prompt),
            "frames": len(frames),
            "groups": len(groups),
            "continuous_groups": sum(1 for g in groups if g.continuous),
            "video_nodes": targets,
            "prompt": prompt,
        }

    return {
        "format": "storyatom.video_prompt.v1",
        "containers": len(by_container),
        "video_nodes_written": written,
        "max_group_s": max_group_seconds,
        "by_container": by_container,
    }


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #


def _dialogue_ids(
    video: dict[str, Any], sound_leaf: dict[str, Any], frame: Node
) -> list[str]:
    ids: list[str] = []
    for source in (
        video.get("dialogue_ids"),
        sound_leaf.get("dialogue_ids"),
        (frame.fields or {}).get("dialogue"),
    ):
        if isinstance(source, str) and source.startswith(("dlg_", "dlgx_")):
            if source not in ids:
                ids.append(source)
        elif isinstance(source, (list, tuple)):
            for item in source:
                if isinstance(item, str) and item.startswith(("dlg_", "dlgx_")):
                    if item not in ids:
                        ids.append(item)
    for line in video.get("dialogue") or sound_leaf.get("dialogue") or []:
        text = str(line)
        for token in text.replace(",", " ").split():
            if token.startswith(("dlg_", "dlgx_")) and token not in ids:
                ids.append(token)
    return ids


def _location_token(
    video: dict[str, Any], image: dict[str, Any], frame: Node
) -> str:
    for source in (
        video.get("place"),
        image.get("place"),
        image.get("location"),
        (frame.fields or {}).get("location"),
    ):
        if isinstance(source, str) and source.strip():
            return source.strip()
        if isinstance(source, dict) and source.get("id"):
            name = source.get("name") or ""
            cid = source.get("id")
            return f"{name} ({cid})" if name else str(cid)
    return ""


def _condition_token(image: dict[str, Any], video: dict[str, Any]) -> str:
    for tag in image.get("cast") or video.get("cast") or []:
        text = str(tag)
        if " · state_" in text:
            return text.split(" · ", 1)[-1].strip()
        if "state_" in text:
            for part in text.replace("·", " ").split():
                if part.startswith("state_"):
                    return part
    return ""


def _place_id(token: str) -> str:
    if not token or token == "—":
        return ""
    for part in token.replace("(", " ").replace(")", " ").replace("·", " ").split():
        if part.startswith(("loc_", "subloc_")):
            return part
    return token.strip()


def _one_line(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    return " ".join(str(value).split())


def _slug(text: str) -> str:
    return "_".join(text.strip().split())[:80]


def _format_mov_lines(mov: dict[str, Any], *, indent: str = "    ") -> list[str]:
    """Render full movement_action_agent output into the scene video_prompt."""
    lines: list[str] = []
    cid = mov.get("cid") or "mov"
    kind = mov.get("kind") or ""
    head = f"{indent}{cid}"
    if kind:
        head = f"{head} kind={kind}"
    lines.append(head)
    for key in ("actors", "objects"):
        raw = mov.get(key)
        if isinstance(raw, (list, tuple)) and raw:
            lines.append(f"{indent}  {key}={','.join(str(x) for x in raw)}")
        elif isinstance(raw, str) and raw.strip():
            lines.append(f"{indent}  {key}={raw.strip()}")
    for key in ("from", "to", "means", "duration", "attested"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line(val)}")
    for key in ("description", "action", "performance"):
        val = mov.get(key)
        if val not in (None, "", [], {}):
            lines.append(f"{indent}  {key}={_one_line(val)}")
    phases = mov.get("phases")
    if isinstance(phases, dict) and phases:
        lines.append(f"{indent}  phases")
        for phase in ("anticipation", "execution", "aftermath"):
            pval = phases.get(phase)
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line(pval)}")
        for phase, pval in phases.items():
            if phase in ("anticipation", "execution", "aftermath"):
                continue
            if pval not in (None, "", [], {}):
                lines.append(f"{indent}    {phase}={_one_line(pval)}")
    elif isinstance(phases, str) and phases.strip():
        lines.append(f"{indent}  phases={_one_line(phases)}")
    return lines
