"""
Standalone Validation Tests for Morpheus Scripts
Tests that verify code structure without heavy dependencies.
"""
import unittest
import os
import ast
import json
import re


class TestFileStructure(unittest.TestCase):
    """Test that all required files exist."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def test_core_modules_exist(self):
        """Test that core modules exist."""
        core_files = [
            "core/__init__.py",
            "core/agents.py",
            "core/colors.py",
            "core/config.py",
            "core/context.py",
            "core/llm.py",
            "core/models.py",
            "core/supabase.py",
            "core/auth.py"
        ]
        for f in core_files:
            path = os.path.join(self.backend_path, f)
            self.assertTrue(os.path.exists(path), f"Missing: {f}")

    def test_api_modules_exist(self):
        """Test that API modules exist."""
        api_files = [
            "api/stories.py",
            "api/acts.py",
            "api/scenes.py",
            "api/conflicts.py",
            "api/tasks.py",
            "api/verbose_events.py",
            "api/emotional_library.py",
            "api/chronograph.py",
            "api/projects.py"
        ]
        for f in api_files:
            path = os.path.join(self.backend_path, f)
            self.assertTrue(os.path.exists(path), f"Missing: {f}")

    def test_main_exists(self):
        """Test that main.py exists."""
        main_path = os.path.join(self.backend_path, "main.py")
        self.assertTrue(os.path.exists(main_path))


class TestCodeSyntax(unittest.TestCase):
    """Test that all Python files have valid syntax."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def get_python_files(self):
        """Get all Python files in backend."""
        python_files = []
        for root, dirs, files in os.walk(self.backend_path):
            # Skip __pycache__
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.endswith(".py"):
                    python_files.append(os.path.join(root, f))
        return python_files

    def test_all_files_parse(self):
        """Test that all Python files have valid syntax."""
        errors = []
        for filepath in self.get_python_files():
            try:
                with open(filepath, "r") as f:
                    ast.parse(f.read())
            except SyntaxError as e:
                errors.append(f"{filepath}: {e}")

        if errors:
            self.fail("Syntax errors found:\n" + "\n".join(errors))


class TestColorsModule(unittest.TestCase):
    """Test colors module structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        colors_path = os.path.join(self.backend_path, "core/colors.py")
        with open(colors_path) as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_has_valence_arousal_to_hex(self):
        """Test that valence_arousal_to_hex function exists."""
        func_names = [node.name for node in ast.walk(self.tree)
                      if isinstance(node, ast.FunctionDef)]
        self.assertIn("valence_arousal_to_hex", func_names)

    def test_has_valence_to_hue(self):
        """Test that valence_to_hue function exists."""
        func_names = [node.name for node in ast.walk(self.tree)
                      if isinstance(node, ast.FunctionDef)]
        self.assertIn("valence_to_hue", func_names)

    def test_function_has_docstring(self):
        """Test that main functions have docstrings."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("_"):
                    continue  # Skip private functions
                docstring = ast.get_docstring(node)
                self.assertIsNotNone(
                    docstring,
                    f"Function {node.name} should have a docstring"
                )


class TestAgentsModule(unittest.TestCase):
    """Test agents module structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        agents_path = os.path.join(self.backend_path, "core/agents.py")
        with open(agents_path) as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_has_generation_agent_class(self):
        """Test that GenerationAgent class exists."""
        class_names = [node.name for node in ast.walk(self.tree)
                       if isinstance(node, ast.ClassDef)]
        self.assertIn("GenerationAgent", class_names)

    def test_has_build_scene_prompt(self):
        """Test that build_scene_prompt method exists."""
        self.assertIn("build_scene_prompt", self.source)

    def test_has_build_outline_prompt(self):
        """Test that build_outline_prompt method exists."""
        self.assertIn("build_outline_prompt", self.source)

    def test_has_build_verbose_event_prompt(self):
        """Test that build_verbose_event_prompt method exists."""
        self.assertIn("build_verbose_event_prompt", self.source)

    def test_has_build_conflict_resolution_prompt(self):
        """Test that build_conflict_resolution_prompt method exists."""
        self.assertIn("build_conflict_resolution_prompt", self.source)

    def test_has_creative_lens_enum(self):
        """Test that CreativeLens enum exists."""
        self.assertIn("CreativeLens", self.source)


class TestLLMModule(unittest.TestCase):
    """Test LLM module structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        llm_path = os.path.join(self.backend_path, "core/llm.py")
        with open(llm_path) as f:
            self.source = f.read()
        self.tree = ast.parse(self.source)

    def test_has_generate_outline(self):
        """Test that generate_story_outline function exists."""
        self.assertIn("async def generate_story_outline", self.source)

    def test_has_write_scene(self):
        """Test that write_scene function exists."""
        self.assertIn("async def write_scene", self.source)

    def test_has_generate_verbose_events(self):
        """Test that generate_verbose_events function exists."""
        self.assertIn("async def generate_verbose_events", self.source)

    def test_has_resolve_conflict(self):
        """Test that resolve_conflict function exists."""
        self.assertIn("async def resolve_conflict", self.source)

    def test_uses_grok_api(self):
        """Test that Grok API is used."""
        self.assertIn("x.ai", self.source.lower())


class TestAPIEndpoints(unittest.TestCase):
    """Test API endpoint structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def check_router_defined(self, module_path):
        """Check that a router is defined in the module."""
        with open(module_path) as f:
            source = f.read()
        self.assertIn("router = APIRouter()", source)

    def test_stories_has_router(self):
        """Test stories module has router."""
        path = os.path.join(self.backend_path, "api/stories.py")
        self.check_router_defined(path)

    def test_acts_has_router(self):
        """Test acts module has router."""
        path = os.path.join(self.backend_path, "api/acts.py")
        self.check_router_defined(path)

    def test_scenes_has_router(self):
        """Test scenes module has router."""
        path = os.path.join(self.backend_path, "api/scenes.py")
        self.check_router_defined(path)

    def test_tasks_has_router(self):
        """Test tasks module has router."""
        path = os.path.join(self.backend_path, "api/tasks.py")
        self.check_router_defined(path)

    def test_conflicts_has_router(self):
        """Test conflicts module has router."""
        path = os.path.join(self.backend_path, "api/conflicts.py")
        self.check_router_defined(path)


class TestEmotionalLibrary(unittest.TestCase):
    """Test emotional library structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        el_path = os.path.join(self.backend_path, "api/emotional_library.py")
        with open(el_path) as f:
            self.source = f.read()

    def test_has_emotion_data(self):
        """Test that EMOTION_DATA is defined."""
        self.assertIn("EMOTION_DATA", self.source)

    def test_has_quadrants(self):
        """Test that all quadrants are represented."""
        # Uses Q1_POSITIVE_HIGH, Q2_NEGATIVE_HIGH, etc. format
        self.assertIn("Q1_POSITIVE_HIGH", self.source)
        self.assertIn("Q2_NEGATIVE_HIGH", self.source)
        self.assertIn("Q3_NEGATIVE_LOW", self.source)
        self.assertIn("Q4_POSITIVE_LOW", self.source)

    def test_has_core_emotions(self):
        """Test that core emotions are defined."""
        # Emotions are lowercase in the data structure
        core_emotions = ["ecstatic", "angry", "terrified", "sad", "peaceful", "calm"]
        for emotion in core_emotions:
            self.assertIn(emotion, self.source, f"Missing emotion: {emotion}")


class TestDatabaseMigrations(unittest.TestCase):
    """Test database migration files."""

    def setUp(self):
        self.project_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.migrations_path = os.path.join(self.project_path, "supabase/migrations")

    def test_migrations_directory_exists(self):
        """Test that migrations directory exists."""
        self.assertTrue(os.path.exists(self.migrations_path))

    def test_initial_schema_exists(self):
        """Test that initial schema migration exists."""
        files = os.listdir(self.migrations_path)
        schema_files = [f for f in files if "initial_schema" in f]
        self.assertGreater(len(schema_files), 0)

    def test_indexes_migration_exists(self):
        """Test that indexes migration exists."""
        files = os.listdir(self.migrations_path)
        index_files = [f for f in files if "indexes" in f]
        self.assertGreater(len(index_files), 0)

    def test_rls_policies_exists(self):
        """Test that RLS policies migration exists."""
        files = os.listdir(self.migrations_path)
        rls_files = [f for f in files if "rls" in f.lower()]
        self.assertGreater(len(rls_files), 0)

    def test_sql_syntax(self):
        """Test that SQL files are valid (basic check)."""
        for f in os.listdir(self.migrations_path):
            if f.endswith(".sql"):
                path = os.path.join(self.migrations_path, f)
                with open(path) as file:
                    content = file.read()
                    # Check for basic SQL keywords
                    self.assertTrue(
                        "CREATE" in content or "INSERT" in content or "ALTER" in content,
                        f"{f} doesn't contain valid SQL statements"
                    )


class TestFrontendStructure(unittest.TestCase):
    """Test frontend file structure."""

    def setUp(self):
        self.project_path = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.frontend_path = os.path.join(self.project_path, "frontend")

    def test_frontend_exists(self):
        """Test frontend directory exists."""
        self.assertTrue(os.path.exists(self.frontend_path))

    def test_package_json_exists(self):
        """Test package.json exists."""
        path = os.path.join(self.frontend_path, "package.json")
        self.assertTrue(os.path.exists(path))

    def test_api_client_exists(self):
        """Test API client exists."""
        path = os.path.join(self.frontend_path, "src/lib/api.ts")
        self.assertTrue(os.path.exists(path))

    def test_chronograph_exists(self):
        """Test Chronograph component exists."""
        path = os.path.join(self.frontend_path, "src/components/chronograph/Chronograph.tsx")
        self.assertTrue(os.path.exists(path))


class TestMainApp(unittest.TestCase):
    """Test main application structure."""

    def setUp(self):
        self.backend_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        main_path = os.path.join(self.backend_path, "main.py")
        with open(main_path) as f:
            self.source = f.read()

    def test_has_fastapi_app(self):
        """Test that FastAPI app is created."""
        self.assertIn("FastAPI(", self.source)

    def test_includes_routers(self):
        """Test that routers are included."""
        self.assertIn("include_router", self.source)

    def test_has_cors(self):
        """Test that CORS is configured."""
        self.assertIn("CORSMiddleware", self.source)

    def test_has_health_check(self):
        """Test that health check endpoint exists."""
        self.assertIn("/health", self.source)


if __name__ == "__main__":
    # Run tests with verbosity
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    # Add all test classes
    suite.addTests(loader.loadTestsFromTestCase(TestFileStructure))
    suite.addTests(loader.loadTestsFromTestCase(TestCodeSyntax))
    suite.addTests(loader.loadTestsFromTestCase(TestColorsModule))
    suite.addTests(loader.loadTestsFromTestCase(TestAgentsModule))
    suite.addTests(loader.loadTestsFromTestCase(TestLLMModule))
    suite.addTests(loader.loadTestsFromTestCase(TestAPIEndpoints))
    suite.addTests(loader.loadTestsFromTestCase(TestEmotionalLibrary))
    suite.addTests(loader.loadTestsFromTestCase(TestDatabaseMigrations))
    suite.addTests(loader.loadTestsFromTestCase(TestFrontendStructure))
    suite.addTests(loader.loadTestsFromTestCase(TestMainApp))

    # Run with verbose output
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    # Print summary
    print("\n" + "=" * 70)
    if result.wasSuccessful():
        print("ALL TESTS PASSED!")
    else:
        print(f"Tests Run: {result.testsRun}")
        print(f"Failures: {len(result.failures)}")
        print(f"Errors: {len(result.errors)}")
    print("=" * 70)
