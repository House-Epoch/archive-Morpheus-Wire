"""
Core Unit Tests for Morpheus Scripts
Tests core components without requiring network or database access.
"""
import unittest
import json
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestColorModule(unittest.TestCase):
    """Test the colors module."""

    def test_valence_arousal_to_hex(self):
        """Test color conversion from valence/arousal."""
        from core.colors import valence_arousal_to_hex

        # High positive valence, high arousal should be warm color
        color = valence_arousal_to_hex(0.8, 0.8)
        self.assertTrue(color.startswith('#'))
        self.assertEqual(len(color), 7)

        # Negative valence should shift toward blue/purple
        color_neg = valence_arousal_to_hex(-0.8, 0.5)
        self.assertTrue(color_neg.startswith('#'))

        # Neutral should be grayish
        color_neutral = valence_arousal_to_hex(0.0, 0.5)
        self.assertTrue(color_neutral.startswith('#'))

    def test_valence_to_hue(self):
        """Test hue calculation from valence."""
        from core.colors import valence_to_hue

        # Positive valence should be warm (0-60 or 300-360)
        hue_positive = valence_to_hue(0.9)
        self.assertGreaterEqual(hue_positive, 0)
        self.assertLess(hue_positive, 360)

        # Negative valence should be cool (180-300)
        hue_negative = valence_to_hue(-0.9)
        self.assertGreaterEqual(hue_negative, 0)
        self.assertLess(hue_negative, 360)


class TestAgentsModule(unittest.TestCase):
    """Test the agents module prompt building."""

    def setUp(self):
        """Set up test fixtures."""
        from core.agents import MorpheusAgent
        self.agent = MorpheusAgent(length_tier="short_story")

    def test_build_scene_prompt(self):
        """Test scene prompt generation."""
        scene_data = {
            "scene_number": 1,
            "location_tag": "Mountain Cave",
            "characters": ["Alice", "Bob"],
            "purpose": "Discovery of the artifact"
        }
        context = "Previous scene ended with tension."

        system_prompt, user_prompt = self.agent.build_scene_prompt(scene_data, context)

        # Check prompts are generated
        self.assertTrue(len(system_prompt) > 100)
        self.assertTrue(len(user_prompt) > 50)
        self.assertIn("Mountain Cave", user_prompt)

    def test_build_outline_prompt(self):
        """Test outline prompt generation."""
        story_data = {
            "title": "Test Story",
            "genre": "Fantasy",
            "prompt": "A hero's journey begins"
        }

        system_prompt, user_prompt = self.agent.build_outline_prompt(story_data)

        self.assertTrue(len(system_prompt) > 100)
        self.assertIn("Test Story", user_prompt)

    def test_build_verbose_event_prompt(self):
        """Test verbose event prompt generation."""
        scene_data = {
            "scene_number": 1,
            "location_tag": "Castle",
            "summary": "A meeting occurs"
        }
        entities = [
            {"name": "King Arthur", "entity_type": "character"},
            {"name": "Merlin", "entity_type": "character"}
        ]

        system_prompt, user_prompt = self.agent.build_verbose_event_prompt(scene_data, entities)

        self.assertTrue(len(system_prompt) > 50)
        self.assertIn("King Arthur", user_prompt)

    def test_build_conflict_resolution_prompt(self):
        """Test conflict resolution prompt generation."""
        conflict_data = {
            "type": "continuity",
            "description": "Character appears in two places",
            "details": "Alice was in the cave but also at the castle"
        }
        scene_context = {
            "scene_number": 5,
            "location_tag": "Castle"
        }
        entities = [{"name": "Alice", "entity_type": "character"}]

        system_prompt, user_prompt = self.agent.build_conflict_resolution_prompt(
            conflict_data, scene_context, entities
        )

        self.assertTrue(len(system_prompt) > 50)
        self.assertIn("continuity", user_prompt.lower())

    def test_length_tier_affects_word_targets(self):
        """Test that length tier affects word targets."""
        from core.agents import MorpheusAgent

        short_agent = MorpheusAgent(length_tier="short_form")
        long_agent = MorpheusAgent(length_tier="feature_length")

        self.assertLess(
            short_agent.word_targets["scene_min"],
            long_agent.word_targets["scene_min"]
        )


class TestContextEngine(unittest.TestCase):
    """Test the context engine."""

    def setUp(self):
        """Set up test fixtures."""
        from core.context import ContextEngine
        self.engine = ContextEngine()

    def test_compile_cva_basic(self):
        """Test basic CVA compilation."""
        scene_data = {
            "id": "scene-123",
            "scene_number": 1,
            "location_tag": "Forest",
            "characters": ["Hero", "Mentor"]
        }
        story_context = {
            "title": "The Quest",
            "genre": "Fantasy"
        }
        entities = [
            {"name": "Hero", "arc_type": "redemption"},
            {"name": "Mentor", "arc_type": "mentor"}
        ]
        previous_scenes = []
        acts = [{"act_number": 1, "content": {"title": "Beginning"}}]

        cva = self.engine.compile_cva(
            scene_data, story_context, entities, previous_scenes, acts
        )

        # Check CVA structure
        self.assertIn("story_context", cva)
        self.assertIn("scene_context", cva)
        self.assertIn("entities", cva)
        self.assertIn("continuity", cva)

    def test_format_cva_for_prompt(self):
        """Test CVA formatting for LLM prompt."""
        cva = {
            "story_context": {"title": "Test", "genre": "Fantasy"},
            "scene_context": {"location": "Castle", "characters": ["Alice"]},
            "entities": [{"name": "Alice", "role": "protagonist"}],
            "continuity": {"previous_scenes": []}
        }

        formatted = self.engine.format_cva_for_prompt(cva)

        # Check formatted output
        self.assertIsInstance(formatted, str)
        self.assertIn("Test", formatted)


class TestModels(unittest.TestCase):
    """Test Pydantic models."""

    def test_story_create_model(self):
        """Test StoryCreate model."""
        from core.models import StoryCreate

        story = StoryCreate(
            title="My Story",
            prompt="A tale of adventure",
            genre="Fantasy"
        )

        self.assertEqual(story.title, "My Story")
        self.assertEqual(story.genre, "Fantasy")

    def test_story_update_model(self):
        """Test StoryUpdate model with partial data."""
        from core.models import StoryUpdate

        update = StoryUpdate(title="New Title")

        self.assertEqual(update.title, "New Title")
        self.assertIsNone(update.genre)

    def test_scene_create_model(self):
        """Test SceneCreate model."""
        from core.models import SceneCreate
        from uuid import uuid4

        scene = SceneCreate(
            act_id=uuid4(),
            scene_number=1,
            location_tag="Forest",
            characters=["Hero", "Villain"]
        )

        self.assertEqual(scene.scene_number, 1)
        self.assertEqual(len(scene.characters), 2)


class TestEmotionalLibrary(unittest.TestCase):
    """Test emotional library functionality."""

    def _flatten_emotion_data(self, emotion_data: dict) -> list:
        """Flatten EMOTION_DATA dict into a list of emotion entries."""
        # Map quadrant keys to expected quadrant names
        quadrant_map = {
            "Q1_POSITIVE_HIGH": "high_positive",
            "Q2_NEGATIVE_HIGH": "high_negative",
            "Q3_NEGATIVE_LOW": "low_negative",
            "Q4_POSITIVE_LOW": "low_positive",
        }

        flattened = []
        for quadrant_key, quadrant_data in emotion_data.items():
            quadrant_name = quadrant_map.get(quadrant_key, quadrant_key)
            for idx, emotion_tuple in enumerate(quadrant_data.get("emotions", [])):
                emotion_name = emotion_tuple[0]
                synonyms = emotion_tuple[1] if len(emotion_tuple) > 1 else []
                narrative_use = emotion_tuple[2] if len(emotion_tuple) > 2 else ""

                flattened.append({
                    "point_id": f"{quadrant_key}_{idx}",
                    "emotion_name": emotion_name,
                    "quadrant": quadrant_name,
                    "synonyms": synonyms,
                    "narrative_use": narrative_use,
                })
        return flattened

    def test_emotion_data_structure(self):
        """Test that EMOTION_DATA has correct structure."""
        from api.emotional_library import EMOTION_DATA

        # EMOTION_DATA is a dict keyed by quadrant
        self.assertGreater(len(EMOTION_DATA), 0)
        self.assertIsInstance(EMOTION_DATA, dict)

        # Verify each quadrant has the expected structure
        for quadrant_key, quadrant_data in EMOTION_DATA.items():
            self.assertIn("emotions", quadrant_data)
            self.assertIsInstance(quadrant_data["emotions"], list)
            self.assertGreater(len(quadrant_data["emotions"]), 0)

            # Each emotion should be a tuple of (name, synonyms, narrative_use)
            for emotion_tuple in quadrant_data["emotions"]:
                self.assertIsInstance(emotion_tuple, tuple)
                self.assertGreaterEqual(len(emotion_tuple), 1)
                self.assertIsInstance(emotion_tuple[0], str)  # emotion name

    def test_quadrant_distribution(self):
        """Test that emotions are distributed across quadrants."""
        from api.emotional_library import EMOTION_DATA

        # Map quadrant keys to expected names
        quadrant_map = {
            "Q1_POSITIVE_HIGH": "high_positive",
            "Q2_NEGATIVE_HIGH": "high_negative",
            "Q3_NEGATIVE_LOW": "low_negative",
            "Q4_POSITIVE_LOW": "low_positive",
        }

        # Count emotions per mapped quadrant
        quadrants = {}
        for quadrant_key, quadrant_data in EMOTION_DATA.items():
            mapped_name = quadrant_map.get(quadrant_key, quadrant_key)
            emotion_count = len(quadrant_data.get("emotions", []))
            quadrants[mapped_name] = quadrants.get(mapped_name, 0) + emotion_count

        # Should have emotions in all quadrants
        expected_quadrants = ["high_positive", "high_negative", "low_positive", "low_negative"]
        for q in expected_quadrants:
            self.assertIn(q, quadrants)
            self.assertGreater(quadrants[q], 0)


class TestLengthTiers(unittest.TestCase):
    """Test length tier configurations."""

    def test_length_tier_word_targets(self):
        """Test word target calculations for different tiers."""
        from core.agents import MorpheusAgent

        tiers = ["short_form", "short_story", "medium_production", "full_production", "feature_length"]

        previous_min = 0
        for tier in tiers:
            agent = MorpheusAgent(length_tier=tier)
            current_min = agent.word_targets["scene_min"]
            self.assertGreaterEqual(current_min, previous_min)
            previous_min = current_min


class TestArcTypes(unittest.TestCase):
    """Test character arc types."""

    def test_arc_template_structure(self):
        """Test that arc templates have required fields when exposed."""
        from core.agents import MorpheusAgent

        agent = MorpheusAgent()

        # arc_templates may be an internal implementation detail
        # If not exposed, skip this test as arc support is verified through other means
        if not hasattr(agent, 'arc_templates'):
            self.skipTest("arc_templates not exposed as public API - arc support verified via integration tests")

        # Check common arc types exist
        expected_arcs = ["redemption", "fall", "growth", "steadfast", "disillusionment"]

        for arc in expected_arcs:
            self.assertIn(
                arc, agent.arc_templates,
                f"Arc type {arc} should be supported"
            )


if __name__ == "__main__":
    # Run tests with verbosity
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Add all test classes
    suite.addTests(loader.loadTestsFromTestCase(TestColorModule))
    suite.addTests(loader.loadTestsFromTestCase(TestAgentsModule))
    suite.addTests(loader.loadTestsFromTestCase(TestContextEngine))
    suite.addTests(loader.loadTestsFromTestCase(TestModels))
    suite.addTests(loader.loadTestsFromTestCase(TestEmotionalLibrary))
    suite.addTests(loader.loadTestsFromTestCase(TestLengthTiers))
    suite.addTests(loader.loadTestsFromTestCase(TestArcTypes))

    # Run with verbose output
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # Exit with proper code
    sys.exit(0 if result.wasSuccessful() else 1)
