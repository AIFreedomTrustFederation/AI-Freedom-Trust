import json
import tempfile
import unittest
from pathlib import Path

from scripts.validate_doctrine import validate_flight_paper

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "manifests" / "federation.manifest.json"


class FlightPaperIntegrationTests(unittest.TestCase):
    def _federation_with(self, flight_paper: dict) -> dict:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["flightPaper"] = flight_paper
        return manifest

    def test_real_flight_paper_and_projection_validate(self) -> None:
        result = validate_flight_paper(ROOT, MANIFEST_PATH)
        self.assertEqual(result["chapters"], 24)
        self.assertEqual(result["claims"], 10)
        self.assertEqual(result["projectionPaths"], 3)

    def test_missing_flight_paper_is_rejected(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest.pop("flightPaper", None)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "federation.manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(SystemExit):
                validate_flight_paper(ROOT, path)

    def test_source_commit_mismatch_is_rejected(self) -> None:
        flight = json.loads((ROOT / "manifests" / "aetherion.flight-paper.json").read_text(encoding="utf-8"))
        flight["source"]["commit"] = "0" * 40
        flight_paper = {
            "manifest": "manifests/aetherion.flight-paper.json",
            "schema": "schemas/flight-paper.v0.schema.json",
            "projection": "manifests/aetherion.flight-paper.projection.json",
            "documentId": flight["documentId"],
            "edition": flight["edition"],
            "status": flight["status"],
            "commit": flight["source"]["commit"],
            "gitBlob": flight["source"]["gitBlob"],
            "chapterCount": len(flight["chapters"]),
            "claimCount": len(flight["claims"]),
            "projectionSha256": __import__("hashlib").sha256(
                (ROOT / "manifests" / "aetherion.flight-paper.projection.json").read_bytes()
            ).hexdigest(),
            "authority": flight["authority"],
            "evidenceStatus": "living-research-manuscript",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "federation.manifest.json"
            path.write_text(json.dumps(self._federation_with(flight_paper)), encoding="utf-8")
            with self.assertRaises(SystemExit):
                validate_flight_paper(ROOT, path)

    def test_source_blob_mismatch_is_rejected(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["flightPaper"]["gitBlob"] = "0" * 40
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "federation.manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(SystemExit):
                validate_flight_paper(ROOT, path)

    def test_projection_digest_mismatch_is_rejected(self) -> None:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["flightPaper"]["projectionSha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "federation.manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(SystemExit):
                validate_flight_paper(ROOT, path)


if __name__ == "__main__":
    unittest.main()

class FlightPaperDeterminismTests(unittest.TestCase):
    def test_generator_check_is_current(self) -> None:
        import subprocess
        import sys

        result = subprocess.run(
            [sys.executable, "scripts/generate_flight_paper_projection.py", "--check"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_regenerated_projection_is_byte_identical(self) -> None:
        import subprocess
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "projection.json"
            subprocess.run(
                [
                    sys.executable,
                    "scripts/generate_flight_paper_projection.py",
                    "--output",
                    str(output),
                ],
                cwd=ROOT,
                check=True,
                text=True,
                capture_output=True,
            )
            self.assertEqual(
                output.read_bytes(),
                (ROOT / "manifests" / "aetherion.flight-paper.projection.json").read_bytes(),
            )
