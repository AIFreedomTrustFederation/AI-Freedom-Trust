from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath

import jsonschema


ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "manifests" / "federation.manifest.json"
RESEARCH_SCRIPTS_PATH = ROOT / "research" / "aethercore-test-001" / "scripts"
REQUIRED_CANONICAL_DOCUMENTS = frozenset(
    {
        "readme",
        "agents",
        "holographicTrustArchitecture",
        "constitutionalHolographicTrustsChapter",
        "trustSeedTemplate",
    }
)


def fail(message: str) -> None:
    raise SystemExit(message)


def require_object(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        fail(f"{label} must be a JSON object")
    return value


def validate_declared_path(
    root: Path,
    raw_path: object,
    label: str,
    *,
    expect_directory: bool,
) -> None:
    if not isinstance(raw_path, str) or not raw_path:
        fail(f"{label} must be a non-empty string path")
    if "\\" in raw_path or ":" in raw_path:
        fail(f"{label} must use a relative POSIX path: {raw_path}")

    path = PurePosixPath(raw_path)
    if path.is_absolute() or ".." in path.parts or "." in path.parts or not path.parts:
        fail(f"{label} escapes the repository: {raw_path}")

    current = root.resolve()
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            fail(f"{label} uses a symlinked path: {raw_path}")
        if not current.exists():
            fail(f"{label} is missing: {raw_path}")

    resolved = current.resolve()
    if not resolved.is_relative_to(root.resolve()):
        fail(f"{label} escapes the repository: {raw_path}")
    if expect_directory and not resolved.is_dir():
        fail(f"{label} must be a directory: {raw_path}")
    if not expect_directory and not resolved.is_file():
        fail(f"{label} must be a file: {raw_path}")


def validate_manifest(
    root: Path = ROOT,
    manifest_path: Path = MANIFEST_PATH,
) -> int:
    if not manifest_path.is_file():
        fail(f"Manifest is missing: {manifest_path.relative_to(root)}")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"Manifest is not valid JSON: {exc}")

    manifest_object = require_object(manifest, "manifest")
    trust_seed_pattern = require_object(
        manifest_object.get("trustSeedPattern"),
        "trustSeedPattern",
    )
    canonical_documents = require_object(
        manifest_object.get("canonicalDocuments"),
        "canonicalDocuments",
    )

    missing_documents = REQUIRED_CANONICAL_DOCUMENTS - canonical_documents.keys()
    if missing_documents:
        fail(
            "canonicalDocuments is missing required entries: "
            + ", ".join(sorted(missing_documents))
        )

    if manifest_object.get("kind") != "federation-manifest":
        fail("Manifest kind must be federation-manifest")
    if trust_seed_pattern.get("localFirst") is not True:
        fail("trustSeedPattern.localFirst must be true")
    if trust_seed_pattern.get("federationOptional") is not True:
        fail("trustSeedPattern.federationOptional must be true")
    if trust_seed_pattern.get("privacyDefault") != "local-private":
        fail('trustSeedPattern.privacyDefault must be "local-private"')

    for label, raw_path in canonical_documents.items():
        validate_declared_path(root, raw_path, label, expect_directory=False)
    validate_declared_path(
        root,
        trust_seed_pattern.get("templatePath"),
        "trustSeedPattern.templatePath",
        expect_directory=True,
    )

    if "alohaSemanticGenome" in canonical_documents:
        semantic = require_object(
            json.loads((root / canonical_documents["alohaSemanticGenome"]).read_text(encoding="utf-8")),
            "ALOHA-SEM-001",
        )
        graph = semantic.get("@graph")
        if not isinstance(graph, list) or not graph:
            fail("ALOHA-SEM-001 requires a nonempty graph")
        nodes = [require_object(node, "semantic node") for node in graph]
        ids = [node.get("@id") for node in nodes]
        if any(not isinstance(i, str) or not i.startswith("aloha:") for i in ids):
            fail("ALOHA-SEM-001 requires canonical identifiers")
        if len(set(ids)) != len(ids):
            fail("ALOHA-SEM-001 duplicate identifiers")
        for node in nodes:
            validate_declared_path(root, node.get("source"), "semantic source", expect_directory=False)
            for ref in ([node["governedBy"]] if "governedBy" in node else []) + node.get("expressedThrough", []):
                if require_object(ref, "semantic reference").get("@id") not in ids:
                    fail("ALOHA-SEM-001 unresolved reference")
        ceremony = next((node for node in nodes if node["@id"] == "aloha:UniversalCeremony"), None)
        if ceremony is None or any(ceremony.get(key) is not False for key in (
            "requiresReligiousBelief", "createsAdditionalGate", "executionAuthorized"
        )):
            fail("ALOHA-SEM-001 ceremony must not grant authority or impose belief or gates")

    return len(canonical_documents) + 1


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return _sha256_bytes(value.encode("utf-8"))


def _git(root: Path, *args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    except subprocess.CalledProcessError as exc:
        fail(f"git {' '.join(args)} failed: {exc}")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def validate_flight_paper(
    root: Path = ROOT,
    federation_manifest_path: Path = MANIFEST_PATH,
) -> dict[str, int]:
    """Validate the merged Flight Paper manifest, schema, projection and source commit."""
    if not federation_manifest_path.is_file():
        fail(f"Federation manifest is missing: {federation_manifest_path.relative_to(root)}")
    federation = json.loads(federation_manifest_path.read_text(encoding="utf-8"))
    flight_paper = require_object(federation.get("flightPaper"), "flightPaper")
    required = {"manifest", "schema", "projection", "documentId", "edition", "status", "commit", "gitBlob", "chapterCount", "claimCount", "projectionSha256", "authority", "evidenceStatus"}
    missing = required - set(flight_paper)
    if missing:
        fail("flightPaper missing required fields: " + ", ".join(sorted(missing)))

    manifest_path = root / flight_paper["manifest"]
    schema_path = root / flight_paper["schema"]
    projection_path = root / flight_paper["projection"]
    for label, path in (("manifest", manifest_path), ("schema", schema_path), ("projection", projection_path)):
        validate_declared_path(root, str(path.relative_to(root)), label, expect_directory=False)

    flight = json.loads(manifest_path.read_text(encoding="utf-8"))
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    projection = json.loads(projection_path.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(flight, schema)
    except jsonschema.ValidationError as exc:
        fail(f"Flight Paper manifest/schema validation failed: {exc.message}")

    if flight_paper["documentId"] != flight["documentId"]:
        fail("flightPaper.documentId does not match the Flight Paper manifest")
    if flight_paper["edition"] != flight["edition"]:
        fail("flightPaper.edition does not match the Flight Paper manifest")
    if flight_paper["status"] != flight["status"]:
        fail("flightPaper.status does not match the Flight Paper manifest")
    if flight_paper["commit"] != flight["source"]["commit"]:
        fail("flightPaper.commit does not match the Flight Paper source commit")
    if flight_paper["gitBlob"] != flight["source"]["gitBlob"]:
        fail("flightPaper.gitBlob does not match the Flight Paper source blob")
    if flight_paper["chapterCount"] != len(flight["chapters"]):
        fail("flightPaper.chapterCount does not match the Flight Paper chapters")
    if flight_paper["claimCount"] != len(flight["claims"]):
        fail("flightPaper.claimCount does not match the Flight Paper claims")
    if flight_paper["authority"] != flight["authority"]:
        fail("flightPaper.authority does not match the Flight Paper authority")
    if any(flight_paper["authority"].values()):
        fail("Flight Paper authority flags must remain false")

    source = flight["source"]
    commit = source["commit"]
    source_path = source["path"]
    try:
        _git(root, "cat-file", "-e", f"{commit}^{{commit}}")
    except SystemExit:
        fail(f"Flight Paper source commit does not exist: {commit}")
    actual_blob = _git(root, "rev-parse", f"{commit}:{source_path}")
    if actual_blob != source["gitBlob"]:
        fail(f"Flight Paper source blob mismatch: expected {source['gitBlob']}, got {actual_blob}")
    source_content = subprocess.check_output(["git", "-C", str(root), "show", f"{commit}:{source_path}"])
    if source_content.decode("utf-8") != flight["sourceMarkdown"]:
        fail("Flight Paper sourceMarkdown does not match the committed source document")

    chapter_ids = [chapter["id"] for chapter in flight["chapters"]]
    claim_ids = [claim["id"] for claim in flight["claims"]]
    if len(set(chapter_ids)) != len(chapter_ids):
        fail("Flight Paper chapter ids must be unique")
    if len(set(claim_ids)) != len(claim_ids):
        fail("Flight Paper claim ids must be unique")
    chapter_set = set(chapter_ids)
    for claim in flight["claims"]:
        if claim["chapterId"] not in chapter_set:
            fail(f"Flight Paper claim {claim['id']} references unknown chapter {claim['chapterId']}")
        if not isinstance(claim["acceptanceRequired"], list) or not claim["acceptanceRequired"]:
            fail(f"Flight Paper claim {claim['id']} must include acceptanceRequired")
        if not isinstance(claim["sourceReferences"], list) or not claim["sourceReferences"]:
            fail(f"Flight Paper claim {claim['id']} must include sourceReferences")

    projection_source = require_object(projection.get("source"), "projection.source")
    if projection_source.get("commit") != flight["source"]["commit"]:
        fail("Flight Paper projection source commit mismatch")
    if projection_source.get("gitBlob") != flight["source"]["gitBlob"]:
        fail("Flight Paper projection source blob mismatch")
    if projection_source.get("manifestSha256") != _sha256_bytes(_canonical_json_bytes(flight)):
        fail("Flight Paper projection manifest digest mismatch")
    if projection_source.get("sourceMarkdownSha256") != _sha256_text(flight["sourceMarkdown"]):
        fail("Flight Paper projection sourceMarkdown digest mismatch")
    if projection.get("coverage", {}).get("chapterCount") != len(flight["chapters"]):
        fail("Flight Paper projection chapterCount mismatch")
    if projection.get("coverage", {}).get("claimCount") != len(flight["claims"]):
        fail("Flight Paper projection claimCount mismatch")
    if projection.get("authority") != flight["authority"]:
        fail("Flight Paper projection authority mismatch")
    if projection.get("related") != flight["related"]:
        fail("Flight Paper projection related links mismatch")
    projection_chapters = projection.get("chapters", [])
    projection_claims = projection.get("claims", [])
    if len(projection_chapters) != len(flight["chapters"]) or len(projection_claims) != len(flight["claims"]):
        fail("Flight Paper projection chapter/claim count mismatch")
    if [item.get("id") for item in projection_chapters] != chapter_ids:
        fail("Flight Paper projection chapter order/ids mismatch")
    if [item.get("id") for item in projection_claims] != claim_ids:
        fail("Flight Paper projection claim order/ids mismatch")
    for chapter, projected in zip(flight["chapters"], projection_chapters):
        if projected.get("markdownSha256") != _sha256_text(chapter["markdown"]):
            fail(f"Flight Paper projection chapter digest mismatch: {chapter['id']}")
    for claim, projected in zip(flight["claims"], projection_claims):
        for field in ("statement", "kind", "maturity", "ownerRepository", "sourceReferences", "acceptanceRequired", "authority"):
            if projected.get(field) != claim.get(field):
                fail(f"Flight Paper projection claim field mismatch: {claim['id']}.{field}")

    if _sha256_bytes(projection_path.read_bytes()) != flight_paper["projectionSha256"]:
        fail("flightPaper.projectionSha256 does not match the projection file")

    # Related local documents must exist; remote ledger links are intentionally not fetched.
    related = flight["related"]
    for label in ("federationManifest", "ontology", "api", "historicalEdition"):
        raw = related.get(label)
        if not isinstance(raw, str) or not raw:
            fail(f"Flight Paper related.{label} must be a non-empty string")
        if "://" not in raw:
            validate_declared_path(root, raw, f"related.{label}", expect_directory=False)

    return {
        "chapters": len(flight["chapters"]),
        "claims": len(flight["claims"]),
        "projectionPaths": 3,
    }


def iter_research_script_files(scripts_path: Path) -> list[Path]:
    discovered: list[Path] = []
    pending = [scripts_path]

    while pending:
        current = pending.pop()
        for child in sorted(current.iterdir()):
            if child.is_symlink():
                fail(f"Research scripts path contains a symlink: {child}")
            if child.is_dir():
                pending.append(child)
                continue
            if child.is_file() and child.suffix == ".py":
                discovered.append(child)

    return discovered


def validate_research_scripts(
    root: Path = ROOT,
    scripts_path: Path = RESEARCH_SCRIPTS_PATH,
) -> int:
    if not scripts_path.is_dir():
        fail(f"Research scripts directory is missing: {scripts_path.relative_to(root)}")

    python_files = iter_research_script_files(scripts_path)
    if not python_files:
        fail(f"No research scripts found in {scripts_path.relative_to(root)}")

    for script_path in python_files:
        relative_path = script_path.relative_to(root)
        try:
            source = script_path.read_text(encoding="utf-8")
            compile(source, str(relative_path), "exec")
        except SyntaxError as exc:
            fail(
                f"Research script compilation failed for {relative_path}: "
                f"{exc.msg} (line {exc.lineno})"
            )

    return len(python_files)


def main() -> None:
    validated_paths = validate_manifest()
    print(f"Validated {validated_paths} declared doctrine paths")
    flight_counts = validate_flight_paper()
    print(
        "Validated Flight Paper "
        f"{flight_counts['chapters']} chapters / {flight_counts['claims']} claims / "
        f"{flight_counts['projectionPaths']} linked artifacts"
    )
    compiled_scripts = validate_research_scripts()
    print(
        "Compiled "
        f"{compiled_scripts} research scripts in {RESEARCH_SCRIPTS_PATH.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
