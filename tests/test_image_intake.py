"""PNG/JPG intake: which agent gets the pixels, and whether anyone read them.

The design is that a picture is read **once**, by world and story, written into
fields, and delivered downstream as text. Three things have to hold for that to
be true rather than merely intended:

- the agent that reads an image can tell *which* image it is looking at, because
  it is asked to name one in `references[].asset`;
- a name it returns is checked against the files that were actually supplied;
- an image nobody described is reported, because a picture the world phase
  passed over is a picture the whole run never sees.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from storyatom.graph.references import normalize_references, unread_assets
from storyatom.ingest.image import (
    ImageAttachment,
    as_attachment,
    attachment_manifest,
)

MEI = ImageAttachment(
    path=Path("/sb/source_assets/asset_001.png"),
    mime="image/png",
    asset_id="asset_001",
    filename="mei.png",
)
SHOP = ImageAttachment(
    path=Path("/sb/source_assets/asset_002.jpg"),
    mime="image/jpeg",
    asset_id="asset_002",
    filename="shopfront.jpg",
)


class AttachmentIdentityTests(unittest.TestCase):
    def test_an_attachment_is_announced_by_id_and_filename(self) -> None:
        self.assertEqual(MEI.label, "asset_001 (mei.png)")

    def test_either_spelling_is_a_legal_name_for_it(self) -> None:
        """The grid shows the agent both; neither is the more obvious answer."""
        self.assertIn("asset_001", MEI.names)
        self.assertIn("mei.png", MEI.names)

    def test_an_unnamed_image_falls_back_to_its_path(self) -> None:
        bare = ImageAttachment(path=Path("/tmp/a.png"), mime="image/png")
        self.assertEqual(bare.label, "a.png")

    def test_the_bare_path_mime_pair_still_works(self) -> None:
        """How every caller passed an image before there was a name to carry."""
        got = as_attachment((Path("/tmp/a.png"), "image/png"))
        self.assertEqual(got.mime, "image/png")
        self.assertEqual(got.asset_id, "")
        self.assertIs(as_attachment(MEI), MEI)

    def test_the_manifest_lists_them_in_attachment_order(self) -> None:
        text = attachment_manifest([MEI, SHOP])
        self.assertLess(text.index("asset_001"), text.index("asset_002"))
        self.assertIn("mei.png", text)
        self.assertIn("use one of the names above exactly", text)

    def test_no_images_produces_no_manifest(self) -> None:
        self.assertEqual(attachment_manifest([]), "")


class AttachmentsAreLabelledInTheRequestTests(unittest.TestCase):
    """Two unlabelled attachments give the model no way to tell them apart.

    It is still asked which picture each reference describes, so what it returns
    in `asset` is a guess — and a guess routes an observation to the wrong file
    or to none.
    """

    def _parts(self, images):
        """The user message the client would actually put on the wire."""
        import httpx

        from storyatom.llm.xai_client import OpenAICompatClient

        captured: dict = {}

        class FakeResponse:
            status_code = 200

            @staticmethod
            def json():
                return {"choices": [{"message": {"content": "{}"}}], "usage": {}}

        async def fake_post(self, url, **kwargs):
            captured["body"] = kwargs["json"]
            return FakeResponse()

        client = OpenAICompatClient(
            api_key="t", base_url="https://x/v1", model="m", provider="xai"
        )
        original = httpx.AsyncClient.post
        httpx.AsyncClient.post = fake_post
        try:
            asyncio.run(client.chat_json("sys", "user", images=images))
        finally:
            httpx.AsyncClient.post = original
        return captured["body"]["messages"][-1]["content"]

    def _on_disk(self, td, attachments):
        out = []
        for i, img in enumerate(attachments, start=1):
            path = Path(td) / f"{i}.png"
            path.write_bytes(b"\x89PNG fake bytes")
            out.append(
                ImageAttachment(
                    path=path,
                    mime=img.mime,
                    asset_id=img.asset_id,
                    filename=img.filename,
                )
            )
        return out

    def test_each_image_is_named_immediately_before_its_payload(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            parts = self._parts(self._on_disk(td, [MEI, SHOP]))
        self.assertEqual(
            [p["type"] for p in parts],
            ["text", "text", "image_url", "text", "image_url"],
        )
        self.assertIn("asset_001 (mei.png)", parts[1]["text"])
        self.assertIn("asset_002 (shopfront.jpg)", parts[3]["text"])

    def test_an_unlabelled_image_is_attached_exactly_as_before(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.png"
            path.write_bytes(b"\x89PNG")
            parts = self._parts([(path, "image/png")])
        self.assertEqual([p["type"] for p in parts], ["text", "image_url"])

    def test_no_images_leaves_the_message_a_plain_string(self) -> None:
        self.assertEqual(self._parts(None), "user")


class AssetNamesAreCheckedTests(unittest.TestCase):
    def test_a_filename_resolves_to_the_canonical_label(self) -> None:
        nodes, remarks = normalize_references(
            [{"asset": "mei.png", "depicts": ["cast_mei"], "description": "red qipao"}],
            {"cast_mei"},
            [MEI, SHOP],
        )
        self.assertEqual(nodes[0]["asset"], "asset_001 (mei.png)")
        self.assertEqual(remarks, [])

    def test_the_minted_id_resolves_too(self) -> None:
        nodes, _ = normalize_references(
            [{"asset": "ASSET_002", "depicts": [], "kind": "style", "description": "night"}],
            set(),
            [MEI, SHOP],
        )
        self.assertEqual(nodes[0]["asset"], "asset_002 (shopfront.jpg)")

    def test_an_asset_nobody_supplied_is_flagged_and_kept(self) -> None:
        """The observation may still be true; it just belongs to no file here."""
        nodes, remarks = normalize_references(
            [{"asset": "ghost.png", "depicts": ["cast_mei"], "description": "a woman"}],
            {"cast_mei"},
            [MEI],
        )
        self.assertEqual(nodes[0]["description"], "a woman")
        self.assertIn("reference_unknown_asset", [r["code"] for r in remarks])

    def test_assets_are_not_checked_when_none_were_supplied(self) -> None:
        """A hand-written world graph is not accused of naming the wrong file."""
        nodes, remarks = normalize_references(
            [{"asset": "whatever.png", "depicts": ["cast_mei"], "description": "a woman"}],
            {"cast_mei"},
        )
        self.assertEqual(nodes[0]["asset"], "whatever.png")
        self.assertEqual(remarks, [])


class AnUnreadImageIsReportedTests(unittest.TestCase):
    """The failure the whole design is exposed to.

    The picture is read once, so a picture the world phase passed over reaches
    nothing downstream — every later phase is reading text that does not mention
    it, and no check downstream can notice, because there is nothing to notice.
    """

    def test_an_image_no_reference_names_is_reported(self) -> None:
        nodes = [{"asset": "asset_001 (mei.png)", "description": "red qipao"}]
        remarks = unread_assets(nodes, [MEI, SHOP])
        self.assertEqual([r["code"] for r in remarks], ["reference_unread_asset"])
        self.assertIn("asset_002", remarks[0]["path"])

    def test_every_image_described_is_silent(self) -> None:
        nodes = [
            {"asset": "asset_001 (mei.png)", "description": "a"},
            {"asset": "asset_002 (shopfront.jpg)", "description": "b"},
        ]
        self.assertEqual(unread_assets(nodes, [MEI, SHOP]), [])

    def test_no_references_at_all_reports_every_image(self) -> None:
        self.assertEqual(len(unread_assets([], [MEI, SHOP])), 2)

    def test_unnamed_references_fall_back_to_arithmetic(self) -> None:
        """One description for two pictures: something was passed over."""
        remarks = unread_assets([{"description": "a"}], [MEI, SHOP])
        self.assertEqual(len(remarks), 2)

    def test_unnamed_references_that_cover_the_count_are_not_accused(self) -> None:
        """Two descriptions, two pictures, no `asset` — nothing provable is wrong."""
        nodes = [{"description": "a"}, {"description": "b"}]
        self.assertEqual(unread_assets(nodes, [MEI, SHOP]), [])

    def test_a_run_with_no_images_is_silent(self) -> None:
        self.assertEqual(unread_assets([], []), [])
        self.assertEqual(unread_assets([], None), [])


class OnlyWorldAndStoryReceivePixelsTests(unittest.TestCase):
    """`references` exist so no other call has to carry an image payload.

    Pages attached the file as well — a second payload for an observation it was
    already being handed as text, on the phase that has the reference block for
    every node in the graph. Scenes and cut took the images and never sent them.
    """

    def test_only_the_two_reading_phases_take_images(self) -> None:
        import inspect

        from storyatom.pipeline import PipelineOrchestrator

        for phase in ("world", "story"):
            with self.subTest(phase=phase):
                sig = inspect.signature(getattr(PipelineOrchestrator, f"phase_{phase}"))
                self.assertIn("images", sig.parameters)
        for phase in ("scenes", "cut", "pages", "beats", "frames", "enrich"):
            with self.subTest(phase=phase):
                sig = inspect.signature(getattr(PipelineOrchestrator, f"phase_{phase}"))
                self.assertNotIn("images", sig.parameters)

    def test_no_phase_after_story_passes_images_to_a_call(self) -> None:
        source = (ROOT / "storyatom" / "pipeline.py").read_text(encoding="utf-8")
        # world and story, and nothing else.
        self.assertEqual(source.count("images=images or None"), 2)
        self.assertNotIn("images=(images", source)


class IntakeCapsAreStatedNotSilentTests(unittest.TestCase):
    """Eight images was the only cap, and it counts files rather than payload.

    Eight phone photographs are tens of megabytes of base64 sent to world and
    again to story. Whatever a cap drops has to be named, because an image left
    out of the run looks exactly like one the agent ignored.
    """

    def _orchestrator(self, root: Path):
        from storyatom.config import Config
        from storyatom.pipeline import PipelineOrchestrator
        from storyatom.sandbox.project import SandboxProject

        project = SandboxProject.create(root / "sb", "img", project_id="img")
        cfg = Config(
            xai_api_key="t", xai_base_url="https://x/v1", xai_model="g",
            xai_service_tier="standard", deepseek_api="", deepseek_base_url="https://d",
            deepseek_model="d", host="h", port=1, sandbox_root=root / "sb",
            creative_freedom="balanced", scope="comic", max_concurrency=1,
            max_upload_mb=25, prompts_dir=(ROOT / "agent_prompts").resolve(),
            workspace_root=ROOT,
        )
        return PipelineOrchestrator(cfg, project), project

    def _grid(self, project, sizes: list[int]):
        from storyatom.ingest.grid import AssetRef, SourceGrid

        grid = SourceGrid()
        for i, size in enumerate(sizes, start=1):
            rel = f"source/assets/asset_{i:03d}.png"
            project.write_bytes(rel, b"\x00" * size)
            grid.add_asset(
                AssetRef(
                    id=f"asset_{i:03d}",
                    kind="image",
                    path=rel,
                    mime="image/png",
                    source_file=f"photo_{i}.png",
                )
            )
        return grid

    def test_every_attachment_carries_the_name_it_can_be_called_by(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            images = orch._images(self._grid(project, [10, 10]))
            self.assertEqual([a.asset_id for a in images], ["asset_001", "asset_002"])
            self.assertEqual(images[0].filename, "photo_1.png")

    def test_the_payload_cap_binds_before_the_file_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            orch.MAX_IMAGE_BYTES = 100
            images = orch._images(self._grid(project, [60, 60, 10]))
            # The 60 fits, the second 60 does not, and the 10 still does — a cap
            # on the total, not a stop at the first file that does not fit.
            self.assertEqual([a.asset_id for a in images], ["asset_001", "asset_003"])

    def test_the_file_count_cap_still_binds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            orch.MAX_IMAGES = 2
            self.assertEqual(len(orch._images(self._grid(project, [1] * 5))), 2)

    def test_what_was_dropped_is_logged(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            orch, project = self._orchestrator(Path(td))
            orch.MAX_IMAGES = 1
            with self.assertLogs("storyatom.pipeline", level="WARNING") as caught:
                orch._images(self._grid(project, [1, 1]))
            self.assertIn("asset_002", "\n".join(caught.output))

    def test_a_missing_file_is_named_rather_than_skipped(self) -> None:
        from storyatom.ingest.grid import AssetRef, SourceGrid

        with tempfile.TemporaryDirectory() as td:
            orch, _ = self._orchestrator(Path(td))
            grid = SourceGrid()
            grid.add_asset(
                AssetRef(id="asset_001", kind="image", path="source/assets/gone.png",
                         mime="image/png", source_file="gone.png")
            )
            with self.assertLogs("storyatom.pipeline", level="WARNING") as caught:
                self.assertEqual(orch._images(grid), [])
            self.assertIn("gone.png", "\n".join(caught.output))


class TheWorldDirectiveNamesTheImagesTests(unittest.TestCase):
    def test_the_directive_is_conditional_and_names_each_attachment(self) -> None:
        text = attachment_manifest([MEI, SHOP])
        self.assertIn("ATTACHED IMAGES", text)
        self.assertIn("asset_001 (mei.png)", text)

    def test_the_prompt_asks_for_one_entry_per_image(self) -> None:
        source = (ROOT / "storyatom" / "pipeline.py").read_text(encoding="utf-8")
        self.assertIn("one entry per ", source)
        self.assertIn("attached image, every one of them", source)
        self.assertIn("an image no entry names is reported as ", source)


if __name__ == "__main__":
    unittest.main()
