import os
import subprocess
import json
import unittest

class TestHROS(unittest.TestCase):
    def setUp(self):
        self.root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.compiler_path = os.path.join(self.root_dir, "resume_compiler.py")
        self.skill_opt_path = os.path.join(self.root_dir, "skill_optimizer.py")
        self.crawler_path = os.path.join(self.root_dir, "career_crawler.py")
        
    def test_skill_optimizer(self):
        """Integration: Test skill reordering logic with mock JD."""
        mock_input = {
            "jd_text": "We need a Software Engineer with Python, AWS, and Kubernetes experience.",
            "master_skills": {
                "Languages": "Java, Python, C++",
                "Cloud": "GCP, AWS, Azure"
            }
        }
        process = subprocess.run(
            ["python3", self.skill_opt_path],
            input=json.dumps(mock_input),
            capture_output=True, text=True
        )
        result = json.loads(process.stdout)
        self.assertTrue(result['coverage'] > 0)
        self.assertTrue(result['optimized_skills']['Languages'].startswith("Python"))

    def test_compiler_unit(self):
        """Unit: Test if pdflatex is accessible and compiles basic string."""
        mock_input = {
            "latex_content": r"\documentclass{article}\begin{document}Test\end{document}",
            "track": "test",
            "company": "TestCorp"
        }
        process = subprocess.run(
            ["python3", self.compiler_path],
            input=json.dumps(mock_input),
            capture_output=True, text=True
        )
        result = json.loads(process.stdout)
        # Note: This will fail if pdflatex is not installed locally
        if "pdflatex" in str(process.stderr):
            self.skipTest("pdflatex not installed locally")
        else:
            self.assertEqual(result.get('status'), 'success')

    def test_crawler_discovery(self):
        """E2E: Test job discovery via Google Dorking."""
        # Using a well-known tech company for discovery test
        mock_input = {"company": "Linear"} 
        process = subprocess.run(
            ["python3", self.crawler_path],
            input=json.dumps(mock_input),
            capture_output=True, text=True
        )
        result = json.loads(process.stdout)
        self.assertIsInstance(result, list)

if __name__ == "__main__":
    unittest.main()
