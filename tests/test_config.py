import os
import tempfile
import unittest
from unittest.mock import patch

from music_discovery.config import load_project_env


class ProjectEnvTests(unittest.TestCase):
    def test_loads_only_supported_settings_without_overriding_process_values(self):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8") as env_file:
            env_file.write(
                "OLLAMA_BASE_URL='http://ollama-host:11434'\n"
                "OLLAMA_MODEL=local-model\n"
                "UNRELATED_SECRET=should-not-load\n"
            )
            env_file.flush()
            with patch.dict(os.environ, {"OLLAMA_MODEL": "process-model"}, clear=True):
                self.assertTrue(load_project_env(env_file.name))
                self.assertEqual(os.environ["OLLAMA_BASE_URL"], "http://ollama-host:11434")
                self.assertEqual(os.environ["OLLAMA_MODEL"], "process-model")
                self.assertNotIn("UNRELATED_SECRET", os.environ)


if __name__ == "__main__":
    unittest.main()
