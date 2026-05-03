#!/usr/bin/env python3
"""
Walk --input for *.txt files and write MP3s under --output mirroring subfolders.

Line format:
  - No "|": entire line is spoken with the English voice.
  - "native | English": left part uses --native-voice, right part uses --english-voice.
    Either side may be empty (e.g. "|Hello" or "Hallo|").

Output layout: for input/foo/bar.txt → output/foo/bar/<slug>.mp3
File stems come from the English phrase (full line if no "|", or text after "|").
If a line is native-only (text before "|" only), the stem is derived from that text.
Duplicate stems in the same lesson get _2, _3, … appended.
Skips when the target MP3 already exists and is non-empty (use --force to rebuild).
"""
from __future__ import annotations

import argparse
import asyncio
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import edge_tts

DEFAULT_NATIVE_VOICE = "de-DE-KatjaNeural"
DEFAULT_ENGLISH_VOICE = "en-GB-RyanNeural"


async def synthesize(text: str, voice: str, out: Path) -> None:
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out))


def concat_mp3_segments(segment_paths: list[Path], work_dir: Path, dest: Path) -> None:
    list_path = work_dir / "_concat_list.txt"
    lines = [f"file '{p.name}'" for p in segment_paths]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c",
            "copy",
            str(dest.resolve()),
        ],
        check=True,
        cwd=str(work_dir),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _which_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


async def line_to_mp3(
    line: str,
    dest: Path,
    *,
    native_voice: str,
    english_voice: str,
    force: bool,
    dry_run: bool,
) -> str:
    raw = line.strip()
    if not raw or raw.startswith("#"):
        return "skip-empty"
    if dest.exists() and dest.stat().st_size > 0 and not force:
        return "skip-exists"

    if dry_run:
        return "dry-run"

    if "|" not in raw:
        await synthesize(raw, english_voice, dest)
        return "ok-english-only"

    left, right = raw.split("|", 1)
    left, right = left.strip(), right.strip()

    if not left and not right:
        return "skip-empty"

    if left and not right:
        await synthesize(left, native_voice, dest)
        return "ok-native-only"

    if not left and right:
        await synthesize(right, english_voice, dest)
        return "ok-english-only"

    with tempfile.TemporaryDirectory(prefix="ew_mp3_") as tmp:
        tdir = Path(tmp)
        p0 = tdir / "seg0.mp3"
        p1 = tdir / "seg1.mp3"
        await asyncio.gather(
            synthesize(left, native_voice, p0),
            synthesize(right, english_voice, p1),
        )
        concat_mp3_segments([p0, p1], tdir, dest)

    return "ok-bilingual"


def iter_txt_files(root: Path) -> list[Path]:
    files = sorted(root.rglob("*.txt"))
    return [p for p in files if p.is_file() and not _is_hidden_path(p.relative_to(root))]


def _is_hidden_path(rel: Path) -> bool:
    return any(part.startswith(".") for part in rel.parts)


def basis_text_for_filename(line: str) -> str | None:
    """Text used to build the file stem: English side after '|', else whole line."""
    raw = line.strip()
    if not raw or raw.startswith("#"):
        return None
    if "|" not in raw:
        return raw
    left, right = raw.split("|", 1)
    left, right = left.strip(), right.strip()
    if right:
        return right
    if left:
        return left
    return None


def slugify_filename(text: str, max_len: int = 120) -> str:
    """Lowercase filesystem-safe stem (ASCII letters, digits, underscores)."""
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    if len(s) > max_len:
        s = s[:max_len].rstrip("_")
    return s


def unique_stem(base: str, used: set[str]) -> str:
    if base not in used:
        used.add(base)
        return base
    n = 2
    while True:
        candidate = f"{base}_{n}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        n += 1


def stem_for_output_line(line: str, line_no: int, used: set[str]) -> str | None:
    basis = basis_text_for_filename(line)
    if basis is None:
        return None
    slug = slugify_filename(basis)
    if not slug:
        slug = f"line_{line_no:03d}"
    return unique_stem(slug, used)


def needs_bilingual_concat(text: str) -> bool:
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "|" in s:
            left, right = s.split("|", 1)
            if left.strip() and right.strip():
                return True
    return False


async def run(args: argparse.Namespace) -> int:
    input_root: Path = args.input.resolve()
    output_root: Path = args.output.resolve()

    if not input_root.is_dir():
        print(f"Input folder not found: {input_root}", file=sys.stderr)
        return 1

    txt_files = iter_txt_files(input_root)
    if not txt_files:
        print(f"No .txt files under {input_root}", file=sys.stderr)
        return 1

    if not args.dry_run:
        bilingual_concat = False
        for path in txt_files:
            if needs_bilingual_concat(path.read_text(encoding="utf-8")):
                bilingual_concat = True
                break
        if bilingual_concat and not _which_ffmpeg():
            print(
                "ffmpeg is required for lines with 'native | English' (both sides non-empty). "
                "Install ffmpeg or use single-voice lines only.",
                file=sys.stderr,
            )
            return 1

    counts: dict[str, int] = {}
    for path in txt_files:
        rel = path.relative_to(input_root)
        out_dir = output_root / rel.parent / rel.stem
        out_dir.mkdir(parents=True, exist_ok=True)
        lines = path.read_text(encoding="utf-8").splitlines()
        used_stems: set[str] = set()
        logical_index = 0
        for line in lines:
            logical_index += 1
            stem = stem_for_output_line(line, logical_index, used_stems)
            if stem is None:
                counts["skip-empty"] = counts.get("skip-empty", 0) + 1
                continue
            dest = out_dir / f"{stem}.mp3"
            status = await line_to_mp3(
                line,
                dest,
                native_voice=args.native_voice,
                english_voice=args.english_voice,
                force=args.force,
                dry_run=args.dry_run,
            )
            counts[status] = counts.get(status, 0) + 1
            if args.verbose and status not in ("skip-empty", "skip-exists"):
                print(f"{rel} line {logical_index}: {status} -> {dest.name}")

    if args.verbose or args.dry_run:
        print("Summary:", dict(sorted(counts.items())))
    elif not args.dry_run:
        created = sum(
            counts.get(k, 0)
            for k in ("ok-english-only", "ok-native-only", "ok-bilingual")
        )
        skipped = counts.get("skip-exists", 0)
        print(f"MP3s written: {created}; skipped (already exists): {skipped}")

    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--input",
        type=Path,
        default=Path("input"),
        help="Root folder containing .txt lesson files (default: ./input)",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("output"),
        help="Root folder for generated MP3 trees (default: ./output)",
    )
    p.add_argument(
        "--native-voice",
        default=DEFAULT_NATIVE_VOICE,
        help=f"Edge TTS voice for text before '|' (default: {DEFAULT_NATIVE_VOICE})",
    )
    p.add_argument(
        "--english-voice",
        default=DEFAULT_ENGLISH_VOICE,
        help=f"Edge TTS voice for English text (default: {DEFAULT_ENGLISH_VOICE})",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Regenerate MP3s even when the file already exists",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be processed without calling TTS or ffmpeg",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
