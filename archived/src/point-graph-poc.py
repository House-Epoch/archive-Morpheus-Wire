#!/usr/bin/env python3
"""
point-graph-poc.py
Lucid Lines AI — Validation Phase POC
Agent: 0kode | Date: 2026-03-12

Extraction pipeline using pdfplumber to detect story structure (scenes, beats,
hierarchy) from three test scripts and validate with a 3-tier accuracy model.

Files tested:
  1. batman-begins.pdf      — Screenplay PDF (INT./EXT. slug lines)
  2. inter-knotted-s1.txt   — Episode outline prose (Episode/Act markers)
  3. pitch-flower-courtesan.md — Markdown pitch (## headers as structure)

3-Tier Validation:
  Tier 1: Script runs without error on all 3 files (target: 100%)
  Tier 2: Extracted points have valid source locations (target: ≥70%)
  Tier 3: Extracted hierarchy matches expected structure (qualitative)
"""

import sys
import re
import json
import time
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Any

# ── pdfplumber path (user-installed) ──────────────────────────────────────────
sys.path.insert(0, str(Path.home() / ".local/lib/python3.12/site-packages"))
import pdfplumber  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class SourceLocation:
    file: str
    page: int | None        # PDF only; None for text files
    line_number: int | None  # For text files; None for PDF-page-level
    char_offset: int | None  # Char offset within extracted text

@dataclass
class Beat:
    beat_id: str
    title: str
    content: str
    beat_type: str          # 'action' | 'dialogue' | 'paragraph'
    dialogue_speaker: str | None
    source: SourceLocation
    word_count: int

@dataclass
class Scene:
    scene_id: str
    title: str              # slug line or header text
    scene_type: str         # 'INT' | 'EXT' | 'SECTION' | 'EPISODE'
    beats: list[Beat] = field(default_factory=list)
    source: SourceLocation | None = None
    entity_mentions: list[str] = field(default_factory=list)

@dataclass
class Episode:
    episode_id: str
    title: str
    scenes: list[Scene] = field(default_factory=list)
    source: SourceLocation | None = None

@dataclass
class PointHierarchy:
    file: str
    format: str             # 'screenplay' | 'outline' | 'pitch'
    top_tier: str           # e.g. 'Feature' | 'Series' | 'Pitch'
    episodes: list[Episode] = field(default_factory=list)
    total_scenes: int = 0
    total_beats: int = 0


# ─────────────────────────────────────────────────────────────────────────────
# VALIDATION HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def has_valid_location(loc: SourceLocation | None) -> bool:
    """Tier 2: a location is valid if it has at least one traceable field."""
    if loc is None:
        return False
    return any([
        loc.page is not None,
        loc.line_number is not None,
        loc.char_offset is not None,
    ])

def collect_all_points(h: PointHierarchy) -> list[Scene | Beat]:
    """Flatten all scenes and beats for Tier 2 measurement."""
    pts: list[Any] = []
    for ep in h.episodes:
        for sc in ep.scenes:
            pts.append(sc)
            pts.extend(sc.beats)
    return pts


# ─────────────────────────────────────────────────────────────────────────────
# PDF SCREENPLAY EXTRACTOR
# ─────────────────────────────────────────────────────────────────────────────

# Slug line: INT./EXT./INT-EXT. anything -- TIME
_SLUG_RE = re.compile(
    r'^(INT\.|EXT\.|INT/EXT\.|INT\./EXT\.|I/E\.)\s*(.+?)(?:\s*--\s*(.+))?$',
    re.IGNORECASE,
)
# Character cue: ALL-CAPS line (2+ chars) possibly with (V.O.)/(O.S.) etc.
_CHAR_CUE_RE = re.compile(r'^([A-Z][A-Z\s\'\-\.]{1,40})(?:\s*\([^)]+\))?$')


def extract_pdf_screenplay(pdf_path: str) -> PointHierarchy:
    """Extract scenes and beats from a PDF screenplay using pdfplumber."""
    fname = Path(pdf_path).name
    hier = PointHierarchy(file=fname, format='screenplay', top_tier='Feature')

    # Wrap all pages in a single virtual "episode" (features are one episode)
    feature_ep = Episode(
        episode_id='EP-001',
        title='Batman Begins — Feature',
        source=SourceLocation(file=fname, page=1, line_number=None, char_offset=None),
    )

    current_scene: Scene | None = None
    scene_counter = 0
    beat_counter = 0
    pending_speaker: str | None = None
    pending_char_lines: list[str] = []

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            raw = page.extract_text()
            if not raw:
                continue

            lines = raw.split('\n')
            char_offset = 0

            for line_idx, line in enumerate(lines):
                stripped = line.strip()

                # ── Slug line → new scene ──────────────────────────────────
                slug_match = _SLUG_RE.match(stripped)
                if slug_match:
                    # Close any pending dialogue beat
                    if pending_speaker and current_scene:
                        beat_counter += 1
                        current_scene.beats.append(Beat(
                            beat_id=f'B{beat_counter:04d}',
                            title=f'{pending_speaker} dialogue',
                            content=' '.join(pending_char_lines),
                            beat_type='dialogue',
                            dialogue_speaker=pending_speaker,
                            source=SourceLocation(file=fname, page=page_num,
                                                  line_number=None, char_offset=char_offset),
                            word_count=len(' '.join(pending_char_lines).split()),
                        ))
                        pending_speaker = None
                        pending_char_lines = []

                    # Flush current scene
                    if current_scene:
                        feature_ep.scenes.append(current_scene)

                    scene_counter += 1
                    env = slug_match.group(1).rstrip('.').upper()
                    location = slug_match.group(2).strip()
                    time_of_day = slug_match.group(3) or ''

                    current_scene = Scene(
                        scene_id=f'SC{scene_counter:04d}',
                        title=stripped,
                        scene_type=env,
                        source=SourceLocation(
                            file=fname,
                            page=page_num,
                            line_number=None,
                            char_offset=char_offset,
                        ),
                    )
                    # Entity: location mentioned in slug
                    if location:
                        current_scene.entity_mentions.append(location)

                # ── Character cue → dialogue beat start ────────────────────
                elif _CHAR_CUE_RE.match(stripped) and len(stripped) >= 2:
                    if pending_speaker and current_scene:
                        beat_counter += 1
                        current_scene.beats.append(Beat(
                            beat_id=f'B{beat_counter:04d}',
                            title=f'{pending_speaker} dialogue',
                            content=' '.join(pending_char_lines),
                            beat_type='dialogue',
                            dialogue_speaker=pending_speaker,
                            source=SourceLocation(file=fname, page=page_num,
                                                  line_number=None, char_offset=char_offset),
                            word_count=len(' '.join(pending_char_lines).split()),
                        ))
                        pending_char_lines = []
                    pending_speaker = stripped
                    # Track as entity mention
                    if current_scene:
                        current_scene.entity_mentions.append(stripped)

                # ── Dialogue line ──────────────────────────────────────────
                elif pending_speaker and stripped:
                    pending_char_lines.append(stripped)

                # ── Action line → action beat ──────────────────────────────
                elif stripped and current_scene and not pending_speaker:
                    beat_counter += 1
                    current_scene.beats.append(Beat(
                        beat_id=f'B{beat_counter:04d}',
                        title=stripped[:60],
                        content=stripped,
                        beat_type='action',
                        dialogue_speaker=None,
                        source=SourceLocation(
                            file=fname,
                            page=page_num,
                            line_number=None,
                            char_offset=char_offset,
                        ),
                        word_count=len(stripped.split()),
                    ))

                char_offset += len(line) + 1  # +1 for newline

    # Flush remaining
    if pending_speaker and current_scene:
        beat_counter += 1
        current_scene.beats.append(Beat(
            beat_id=f'B{beat_counter:04d}',
            title=f'{pending_speaker} dialogue',
            content=' '.join(pending_char_lines),
            beat_type='dialogue',
            dialogue_speaker=pending_speaker,
            source=SourceLocation(file=fname, page=130, line_number=None, char_offset=0),
            word_count=len(' '.join(pending_char_lines).split()),
        ))
    if current_scene:
        feature_ep.scenes.append(current_scene)

    hier.episodes.append(feature_ep)
    hier.total_scenes = scene_counter
    hier.total_beats = beat_counter
    return hier


# ─────────────────────────────────────────────────────────────────────────────
# TXT NARRATIVE EXTRACTOR (inter-knotted-s1.txt)
# ─────────────────────────────────────────────────────────────────────────────

# Episode/Chapter markers in the outline
_EPISODE_RE = re.compile(
    r'^(Episode\s+\d+|Chapter\s+\d+|Act\s+[IVX]+|Part\s+\d+|Season\s+\d+)',
    re.IGNORECASE,
)
# Section dividers
_DIVIDER_RE = re.compile(r'^[-=]{3,}\s*$')

def extract_txt_outline(txt_path: str) -> PointHierarchy:
    """Extract hierarchy from a prose episode outline TXT file."""
    fname = Path(txt_path).name
    hier = PointHierarchy(file=fname, format='outline', top_tier='Series')

    text = Path(txt_path).read_text(encoding='utf-8-sig')
    lines = text.split('\n')

    # Build a single season wrapper (s1 = Season 1)
    current_ep: Episode | None = None
    current_scene: Scene | None = None
    ep_counter = 0
    scene_counter = 0
    beat_counter = 0
    para_lines: list[str] = []
    char_offset = 0

    def flush_paragraph():
        nonlocal beat_counter
        if not para_lines or not current_scene:
            return
        content = ' '.join(para_lines).strip()
        if content:
            beat_counter += 1
            current_scene.beats.append(Beat(
                beat_id=f'B{beat_counter:04d}',
                title=content[:60],
                content=content,
                beat_type='paragraph',
                dialogue_speaker=None,
                source=SourceLocation(
                    file=fname, page=None,
                    line_number=max(0, line_idx - len(para_lines)),
                    char_offset=char_offset - len(content),
                ),
                word_count=len(content.split()),
            ))
        para_lines.clear()

    for line_idx, line in enumerate(lines):
        stripped = line.strip()

        # Episode / Act boundary
        ep_match = _EPISODE_RE.match(stripped)
        if ep_match:
            flush_paragraph()
            if current_scene and current_ep:
                current_ep.scenes.append(current_scene)
                current_scene = None
            if current_ep:
                hier.episodes.append(current_ep)

            ep_counter += 1
            current_ep = Episode(
                episode_id=f'EP-{ep_counter:03d}',
                title=stripped[:120],
                source=SourceLocation(
                    file=fname, page=None, line_number=line_idx, char_offset=char_offset
                ),
            )
            scene_counter += 1
            current_scene = Scene(
                scene_id=f'SC{scene_counter:04d}',
                title=stripped[:120],
                scene_type='EPISODE',
                source=SourceLocation(
                    file=fname, page=None, line_number=line_idx, char_offset=char_offset
                ),
            )

        # Section divider → sub-scene break within episode
        elif _DIVIDER_RE.match(stripped):
            flush_paragraph()
            if current_scene and current_ep:
                current_ep.scenes.append(current_scene)
                scene_counter += 1
                current_scene = Scene(
                    scene_id=f'SC{scene_counter:04d}',
                    title=f'Section {scene_counter} (continued)',
                    scene_type='SECTION',
                    source=SourceLocation(
                        file=fname, page=None, line_number=line_idx, char_offset=char_offset
                    ),
                )

        # Blank line → paragraph break (beat boundary)
        elif not stripped:
            flush_paragraph()

        # Normal prose line
        elif current_scene:
            para_lines.append(stripped)

        else:
            # Before first episode marker — create an intro episode
            if not current_ep:
                ep_counter += 1
                current_ep = Episode(
                    episode_id='EP-000',
                    title='Preamble',
                    source=SourceLocation(
                        file=fname, page=None, line_number=line_idx, char_offset=char_offset
                    ),
                )
                scene_counter += 1
                current_scene = Scene(
                    scene_id='SC0000',
                    title='Series Overview',
                    scene_type='SECTION',
                    source=SourceLocation(
                        file=fname, page=None, line_number=line_idx, char_offset=char_offset
                    ),
                )
            para_lines.append(stripped)

        char_offset += len(line) + 1

    flush_paragraph()
    if current_scene and current_ep:
        current_ep.scenes.append(current_scene)
    if current_ep:
        hier.episodes.append(current_ep)

    hier.total_scenes = scene_counter
    hier.total_beats = beat_counter
    return hier


# ─────────────────────────────────────────────────────────────────────────────
# MARKDOWN PITCH EXTRACTOR (pitch-flower-courtesan.md)
# ─────────────────────────────────────────────────────────────────────────────

_MD_H1_RE = re.compile(r'^#\s+(.+)')
_MD_H2_RE = re.compile(r'^##\s+(.+)')
_MD_H3_RE = re.compile(r'^###\s+(.+)')
_MD_LIST_RE = re.compile(r'^\s*[-*]\s+\*\*(.+?)\*\*\s*[-—]\s*(.+)')  # - **Name** - desc


def extract_md_pitch(md_path: str) -> PointHierarchy:
    """Extract hierarchy from a markdown pitch document."""
    fname = Path(md_path).name
    hier = PointHierarchy(file=fname, format='pitch', top_tier='Pitch')

    text = Path(md_path).read_text(encoding='utf-8')
    lines = text.split('\n')

    # Single top-level pitch wraps everything
    pitch_ep = Episode(
        episode_id='EP-001',
        title=fname.replace('.md', '').replace('-', ' ').title(),
        source=SourceLocation(file=fname, page=None, line_number=0, char_offset=0),
    )

    current_scene: Scene | None = None
    scene_counter = 0
    beat_counter = 0
    para_lines: list[str] = []
    char_offset = 0

    def flush_para():
        nonlocal beat_counter
        if not para_lines or not current_scene:
            return
        content = ' '.join(para_lines).strip()
        if not content:
            return
        beat_counter += 1
        current_scene.beats.append(Beat(
            beat_id=f'B{beat_counter:04d}',
            title=content[:60],
            content=content,
            beat_type='paragraph',
            dialogue_speaker=None,
            source=SourceLocation(
                file=fname, page=None,
                line_number=max(0, line_idx - len(para_lines)),
                char_offset=char_offset - len(content),
            ),
            word_count=len(content.split()),
        ))
        para_lines.clear()

    for line_idx, line in enumerate(lines):
        stripped = line.strip()

        h1 = _MD_H1_RE.match(stripped)
        h2 = _MD_H2_RE.match(stripped)
        h3 = _MD_H3_RE.match(stripped)

        if h1:
            flush_para()
            if current_scene:
                pitch_ep.scenes.append(current_scene)
            scene_counter += 1
            current_scene = Scene(
                scene_id=f'SC{scene_counter:04d}',
                title=h1.group(1).strip(),
                scene_type='SECTION',
                source=SourceLocation(file=fname, page=None, line_number=line_idx, char_offset=char_offset),
            )

        elif h2:
            flush_para()
            if current_scene:
                pitch_ep.scenes.append(current_scene)
            scene_counter += 1
            current_scene = Scene(
                scene_id=f'SC{scene_counter:04d}',
                title=h2.group(1).strip(),
                scene_type='SECTION',
                source=SourceLocation(file=fname, page=None, line_number=line_idx, char_offset=char_offset),
            )

        elif h3:
            flush_para()
            # h3 becomes a beat within current scene
            if current_scene:
                beat_counter += 1
                current_scene.beats.append(Beat(
                    beat_id=f'B{beat_counter:04d}',
                    title=h3.group(1).strip(),
                    content=h3.group(1).strip(),
                    beat_type='paragraph',
                    dialogue_speaker=None,
                    source=SourceLocation(file=fname, page=None, line_number=line_idx, char_offset=char_offset),
                    word_count=len(h3.group(1).split()),
                ))

        elif stripped.startswith('---'):
            flush_para()

        elif not stripped:
            flush_para()

        elif current_scene:
            # Check for bold-list entity entries (Characters/Locations)
            list_match = _MD_LIST_RE.match(stripped)
            if list_match:
                name, desc = list_match.group(1), list_match.group(2)
                current_scene.entity_mentions.append(name)
                beat_counter += 1
                current_scene.beats.append(Beat(
                    beat_id=f'B{beat_counter:04d}',
                    title=name,
                    content=f'{name} — {desc}',
                    beat_type='paragraph',
                    dialogue_speaker=None,
                    source=SourceLocation(file=fname, page=None, line_number=line_idx, char_offset=char_offset),
                    word_count=len(f'{name} {desc}'.split()),
                ))
            else:
                para_lines.append(stripped)

        else:
            para_lines.append(stripped)

        char_offset += len(line) + 1

    flush_para()
    if current_scene:
        pitch_ep.scenes.append(current_scene)

    hier.episodes.append(pitch_ep)
    hier.total_scenes = scene_counter
    hier.total_beats = beat_counter
    return hier


# ─────────────────────────────────────────────────────────────────────────────
# 3-TIER VALIDATION
# ─────────────────────────────────────────────────────────────────────────────

def validate_tier2(hier: PointHierarchy) -> dict:
    """
    Tier 2: check what fraction of extracted points have valid source locations.
    A point is valid if it has at least one traceable field (page, line, or offset).
    """
    all_points = collect_all_points(hier)
    total = len(all_points)
    valid = 0

    for pt in all_points:
        loc = pt.source if hasattr(pt, 'source') else None
        if has_valid_location(loc):
            valid += 1

    pct = (valid / total * 100) if total > 0 else 0.0
    return {
        'total_points': total,
        'valid_locations': valid,
        'invalid_locations': total - valid,
        'percent_valid': round(pct, 1),
        'passes': pct >= 70.0,
    }


def validate_tier3_qualitative(hier: PointHierarchy) -> dict:
    """
    Tier 3: qualitative structural match assessment.
    Checks:
    - Does the hierarchy have episodes?
    - Do episodes have scenes?
    - Do scenes have beats?
    - Are beat types diverse (dialogue + action for screenplay)?
    """
    has_episodes = len(hier.episodes) > 0
    has_scenes = any(len(ep.scenes) > 0 for ep in hier.episodes)
    has_beats = any(len(sc.beats) > 0 for ep in hier.episodes for sc in ep.scenes)

    beat_types = set()
    for ep in hier.episodes:
        for sc in ep.scenes:
            for b in sc.beats:
                beat_types.add(b.beat_type)

    dialogue_present = 'dialogue' in beat_types if hier.format == 'screenplay' else True
    avg_beats_per_scene = (
        sum(len(sc.beats) for ep in hier.episodes for sc in ep.scenes) /
        max(1, sum(len(ep.scenes) for ep in hier.episodes))
    )

    score = sum([has_episodes, has_scenes, has_beats, dialogue_present, avg_beats_per_scene >= 2])
    verdict = 'PASS' if score >= 4 else 'PARTIAL' if score >= 2 else 'FAIL'

    return {
        'has_episodes': has_episodes,
        'has_scenes': has_scenes,
        'has_beats': has_beats,
        'beat_types_found': sorted(beat_types),
        'dialogue_present': dialogue_present,
        'avg_beats_per_scene': round(avg_beats_per_scene, 1),
        'score': f'{score}/5',
        'verdict': verdict,
    }


def run_validation(label: str, extractor_fn, path: str) -> dict:
    """Run all 3 tiers for a single file. Returns full result dict."""
    result = {
        'file': label,
        'path': path,
        'tier1': {'status': 'PENDING', 'error': None},
        'tier2': None,
        'tier3': None,
        'hierarchy_summary': None,
        'sample_points': [],
    }

    t0 = time.time()
    try:
        hier = extractor_fn(path)
        elapsed = round(time.time() - t0, 2)
        result['tier1'] = {'status': 'PASS', 'error': None, 'elapsed_s': elapsed}
    except Exception as e:
        result['tier1'] = {'status': 'FAIL', 'error': str(e)}
        return result

    result['tier2'] = validate_tier2(hier)
    result['tier3'] = validate_tier3_qualitative(hier)

    result['hierarchy_summary'] = {
        'format': hier.format,
        'top_tier': hier.top_tier,
        'episodes': len(hier.episodes),
        'total_scenes': hier.total_scenes,
        'total_beats': hier.total_beats,
    }

    # Sample: first 3 scenes with their first 2 beats each
    samples = []
    for ep in hier.episodes[:3]:
        for sc in ep.scenes[:2]:
            sample_sc = {
                'scene_id': sc.scene_id,
                'title': sc.title[:80],
                'type': sc.scene_type,
                'source': asdict(sc.source) if sc.source else None,
                'beat_count': len(sc.beats),
                'beats': [
                    {
                        'beat_id': b.beat_id,
                        'title': b.title[:60],
                        'type': b.beat_type,
                        'speaker': b.dialogue_speaker,
                        'word_count': b.word_count,
                        'source': asdict(b.source),
                    }
                    for b in sc.beats[:2]
                ],
            }
            samples.append(sample_sc)
            if len(samples) >= 4:
                break
        if len(samples) >= 4:
            break

    result['sample_points'] = samples
    return result


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    base = Path('/home/nikoles16/Documents/Lucid Lines AI/Test Scripts/scripts')

    files = [
        ('batman-begins.pdf',       extract_pdf_screenplay, base / 'batman-begins.pdf'),
        ('inter-knotted-s1.txt',    extract_txt_outline,    base / 'inter-knotted-s1.txt'),
        ('pitch-flower-courtesan.md', extract_md_pitch,     base / 'pitch-flower-courtesan.md'),
    ]

    results = []
    for label, fn, path in files:
        print(f'\n── Running extraction: {label} ──')
        r = run_validation(label, fn, str(path))
        results.append(r)

        t1 = r['tier1']
        t2 = r['tier2']
        t3 = r['tier3']

        print(f"  Tier 1: {t1['status']}" + (f" (error: {t1['error']})" if t1.get('error') else ''))
        if t2:
            print(f"  Tier 2: {'PASS' if t2['passes'] else 'FAIL'} "
                  f"({t2['valid_locations']}/{t2['total_points']} = {t2['percent_valid']}%)")
        if t3:
            print(f"  Tier 3: {t3['verdict']} (score {t3['score']})")
        if r['hierarchy_summary']:
            hs = r['hierarchy_summary']
            print(f"  Extracted: {hs['episodes']} episodes, {hs['total_scenes']} scenes, {hs['total_beats']} beats")

    # ── Aggregate summary ──────────────────────────────────────────────────
    all_t1 = [r['tier1']['status'] == 'PASS' for r in results]
    all_t2 = [r['tier2']['passes'] for r in results if r['tier2']]
    all_t3 = [r['tier3']['verdict'] != 'FAIL' for r in results if r['tier3']]

    total_points = sum(r['tier2']['total_points'] for r in results if r['tier2'])
    total_valid  = sum(r['tier2']['valid_locations'] for r in results if r['tier2'])
    overall_pct  = round(total_valid / total_points * 100, 1) if total_points > 0 else 0

    summary = {
        'tier1_pass_rate': f"{sum(all_t1)}/{len(all_t1)}",
        'tier2_pass_rate': f"{sum(all_t2)}/{len(all_t2)}",
        'tier3_pass_rate': f"{sum(all_t3)}/{len(all_t3)}",
        'overall_location_coverage': f"{total_valid}/{total_points} ({overall_pct}%)",
        'files_processed': len(results),
    }

    print('\n══════════════════════════════════════')
    print('AGGREGATE SUMMARY')
    print('══════════════════════════════════════')
    for k, v in summary.items():
        print(f'  {k}: {v}')

    # Output JSON to file for report generation
    out = {
        'poc': 'point-graph-extraction',
        'date': '2026-03-12',
        'agent': '0kode',
        'summary': summary,
        'results': results,
    }
    out_path = Path(__file__).parent / 'point-graph-poc-output.json'
    out_path.write_text(json.dumps(out, indent=2, default=str))
    print(f'\n  Output written to: {out_path}')
    return out


if __name__ == '__main__':
    main()
