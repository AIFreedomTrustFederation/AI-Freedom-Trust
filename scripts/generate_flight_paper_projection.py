#!/usr/bin/env python3
"""Generate the deterministic Flight Paper projection used by the Living Genome.

The full Flight Paper manifest remains the source document. This projection
contains metadata and hashes needed by downstream integrators, so Genesis can
consume the claim/chapter structure without duplicating the full manuscript.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import jsonschema


ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "manifests" / "aetherion.flight-paper.json"
SCHEMA_PATH = ROOT / "schemas" / "flight-paper.v0.schema.json"
PROJECTION_PATH = ROOT / "manifests" / "aetherion.flight-paper.projection.json"


def fail(message: str) -> None:
    raise SystemExit(message)


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_text(value: str) -> str:
    return sha256_bytes(value.encode("utf-8"))


def git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()
    except subprocess.CalledProcessError as exc:
        fail(f"git {' '.join(args)} failed: {exc}")


def load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read {path}: {exc}")


def verify_source(manifest: dict[str, Any]) -> None:
    source = manifest.get("source")
    if not isinstance(source, dict):
        fail("Flight Paper source must be an object")
    commit = source.get("commit")
    path = source.get("path")
    blob = source.get("gitBlob")
    if not all(isinstance(value, str) and value for value in (commit, path, blob)):
        fail("Flight Paper source.commit/path/gitBlob must be non-empty strings")
    try:
        git("cat-file", "-e", f"{commit}^{{commit}}")
    except SystemExit:
        fail(f"Flight Paper source commit does not exist: {commit}")
    actual_blob = git("rev-parse", f"{commit}:{path}")
    if actual_blob != blob:
        fail(f"Flight Paper source blob mismatch: expected {blob}, got {actual_blob}")
    content = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{commit}:{path}"])
    if content.decode("utf-8") != manifest.get("sourceMarkdown"):
        fail("Flight Paper sourceMarkdown does not match the committed source document")


def build_projection(manifest: dict[str, Any]) -> dict[str, Any]:
    chapters = manifest.get("chapters")
    claims = manifest.get("claims")
    if not isinstance(chapters, list) or not chapters:
        fail("Flight Paper chapters must be a non-empty array")
    if not isinstance(claims, list) or not claims:
        fail("Flight Paper claims must be a non-empty array")
    chapter_ids = [chapter.get("id") for chapter in chapters]
    if len(set(chapter_ids)) != len(chapter_ids):
        fail("Flight Paper chapter ids must be unique")
    claim_ids = [claim.get("id") for claim in claims]
    if len(set(claim_ids)) != len(claim_ids):
        fail("Flight Paper claim ids must be unique")
    chapter_set = set(chapter_ids)
    for claim in claims:
        if claim.get("chapterId") not in chapter_set:
            fail(f"Flight Paper claim {claim.get('id')} references unknown chapter {claim.get('chapterId')}")

    manifest_bytes = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    return {
        "kind": "aift-flight-paper-projection",
        "schemaVersion": "0.1.0",
        "source": {
            "repository": manifest["source"]["repository"],
            "path": manifest["source"]["path"],
            "commit": manifest["source"]["commit"],
            "gitBlob": manifest["source"]["gitBlob"],
            "manifestSha256": sha256_bytes(manifest_bytes),
            "sourceMarkdownSha256": sha256_text(manifest["sourceMarkdown"]),
        },
        "coverage": {
            "chapterCount": len(chapters),
            "claimCount": len(claims),
            "claimIndex": manifest["coverage"]["claimIndex"],
            "fullText": "projection binds source hashes; full text remains in the source manifest",
        },
        "chapters": [
            {
                "id": chapter["id"],
                "number": chapter["number"],
                "title": chapter["title"],
                "markdownSha256": sha256_text(chapter["markdown"]),
            }
            for chapter in chapters
        ],
        "claims": [
            {
                "id": claim["id"],
                "chapterId": claim["chapterId"],
                "statement": claim["statement"],
                "kind": claim["kind"],
                "maturity": claim["maturity"],
                "ownerRepository": claim["ownerRepository"],
                "sourceReferences": claim["sourceReferences"],
                "acceptanceRequired": claim["acceptanceRequired"],
                "authority": claim["authority"],
            }
            for claim in claims
        ],
        "authority": manifest["authority"],
        "related": manifest["related"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--schema", type=Path, default=SCHEMA_PATH)
    parser.add_argument("--output", type=Path, default=PROJECTION_PATH)
    parser.add_argument("--check", action="store_true", help="fail if the checked-in projection is stale")
    args = parser.parse_args()

    manifest = load_json(args.manifest)
    schema = load_json(args.schema)
    try:
        jsonschema.validate(manifest, schema)
    except jsonschema.ValidationError as exc:
        fail(f"Flight Paper manifest/schema validation failed: {exc.message}")
    verify_source(manifest)
    projection = build_projection(manifest)
    serialized = json.dumps(projection, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.check:
        if not args.output.is_file():
            fail(f"projection is missing: {args.output}")
        if args.output.read_text(encoding="utf-8") != serialized:
            fail(f"projection is stale: {args.output}")
        print(f"Flight Paper projection is current ({len(projection['chapters'])} chapters, {len(projection['claims'])} claims)")
        return 0
    args.output.write_text(serialized, encoding="utf-8")
    print(f"Wrote {args.output} ({len(projection['chapters'])} chapters, {len(projection['claims'])} claims)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
