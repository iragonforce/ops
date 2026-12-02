#!/usr/bin/env python3
"""Generate VoxCPM2 narration to non-overwriting WAV files. See tts(1)."""
import argparse
import os
from pathlib import Path
import re
import tempfile
import textwrap
from datetime import datetime

BASE = Path.home() / ".local/share/voxcpm2"
VOICE = BASE / "voices/female-01"
EXTENSIONS = {".txt", ".md", ".markdown", ".pdf"}

def source_text(path):
    if path.suffix.lower() == ".pdf":
        import pymupdf
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                raise ValueError(f"Password-protected PDF: {path}")
            text = "\n\n".join(
                page.get_text("text", sort=True) for page in doc
            )
    else:
        text = path.read_text(encoding="utf-8-sig")
        if path.suffix.lower() in {".md", ".markdown"}:
            text = re.sub(
                r"\A---\s*\n.*?\n---\s*\n", "",
                text, flags=re.S
            )
            text = re.sub(
                r"(?ms)^\s*```[^\n]*\n.*?^\s*```[^\n]*$",
                " ", text
            )
            text = re.sub(r"!\[[^]]*\]\([^)]*\)", "", text)
            text = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", text)
            text = re.sub(
                r"^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+|\d+[.)]\s+)",
                "", text, flags=re.M
            )
            text = re.sub(
                r"(?m)^\s*(?:-{3,}|\*{3,}|_{3,})\s*$",
                "", text
            )
            text = re.sub(r"<[^>]*>", " ", text)
            text = re.sub(
                r"(?<!\w)(?:\*{1,2}|_{1,2}|~~|`)|"
                r"(?:\*{1,2}|_{1,2}|~~|`)(?!\w)",
                "", text
            )

    if not text.strip():
        raise ValueError(f"No extractable text: {path}")
    return text

def chunks(text, limit=420):
    text = re.sub(r"(?<=\w)-\n(?=\w)", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise ValueError("Empty narration text")

    result = []
    current = ""

    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for piece in textwrap.wrap(
            sentence, width=limit,
            break_long_words=False,
            break_on_hyphens=False
        ):
            if current and len(current) + len(piece) + 1 > limit:
                result.append(current)
                current = ""
            current = f"{current} {piece}".strip()

    if current:
        result.append(current)
    return result

def unique_output(wanted, reserved):
    candidate = wanted
    i = 2
    while candidate.exists() or candidate in reserved:
        candidate = wanted.with_name(
            f"{wanted.stem}-{i}{wanted.suffix}"
        )
        i += 1
    reserved.add(candidate)
    return candidate

def parse_jobs(args):
    paths = [Path(s).expanduser() for s in args.inputs]
    exists = [p.is_file() for p in paths]
    pathlike = [
        p.suffix.lower() in EXTENSIONS or "/" in s
        for p, s in zip(paths, args.inputs)
    ]

    if args.text or (not any(exists) and not any(pathlike)):
        tasks = [(None, " ".join(args.inputs))]
    else:
        if not all(exists):
            raise ValueError(
                "Every file argument must be an existing file"
            )
        tasks = []
        for path in paths:
            if path.suffix.lower() not in EXTENSIONS:
                raise ValueError(f"Unsupported file type: {path}")
            tasks.append((path.resolve(), source_text(path)))

    reserved = set()
    jobs = []

    for path, text in tasks:
        if path is None:
            outdir = Path.home() / "tts"
            name = (
                datetime.now().strftime("tts-%Y%m%d-%H%M%S")
                + f"-{os.getpid()}.wav"
            )
            desired = outdir / name
        else:
            desired = path.with_suffix(".wav")

        jobs.append((
            unique_output(desired, reserved),
            chunks(text)
        ))

    return jobs

def generate_jobs(jobs):
    import numpy as np
    import soundfile as sf
    from voxcpm import VoxCPM

    print("=== LOAD VOXCPM2 ===", flush=True)
    model = VoxCPM.from_pretrained(
        "openbmb/VoxCPM2",
        load_denoiser=False,
        optimize=False,
        device="cuda"
    )

    transcript = (
        VOICE / "transcript.txt"
    ).read_text(encoding="utf-8").strip()
    reference = str(VOICE / "reference.wav")
    rate = model.tts_model.sample_rate

    for wanted, parts in jobs:
        wanted.parent.mkdir(parents=True, exist_ok=True)
        fd, tmpname = tempfile.mkstemp(
            prefix=".tts-", suffix=".wav", dir=wanted.parent
        )
        os.close(fd)

        try:
            with sf.SoundFile(
                tmpname, mode="w", samplerate=rate,
                channels=1, subtype="PCM_16"
            ) as output:
                for n, text in enumerate(parts, 1):
                    print(
                        f"{wanted.name}: {n}/{len(parts)}",
                        flush=True
                    )
                    audio = model.generate(
                        text=text,
                        prompt_wav_path=reference,
                        prompt_text=transcript,
                        reference_wav_path=reference,
                        cfg_value=2.0,
                        inference_timesteps=20,
                        seed=42
                    )
                    output.write(
                        np.asarray(audio).reshape(-1)
                    )
                    if n < len(parts):
                        output.write(np.zeros(
                            int(rate * 0.3), dtype=np.float32
                        ))

            if wanted.exists():
                raise FileExistsError(
                    f"Output appeared during generation: {wanted}"
                )
            os.link(tmpname, wanted)
            print(f"SAVED: {wanted}", flush=True)
        finally:
            Path(tmpname).unlink(missing_ok=True)

def main():
    parser = argparse.ArgumentParser(
        prog="tts",
        description="VoxCPM2 Female 01 narration"
    )
    parser.add_argument("--text", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("inputs", nargs="+")
    args = parser.parse_args()

    jobs = parse_jobs(args)

    for output, parts in jobs:
        print(f"{output} ({len(parts)} segments)")

    if args.dry_run:
        return

    if not (
        (VOICE / "reference.wav").is_file()
        and (VOICE / "transcript.txt").is_file()
    ):
        raise FileNotFoundError(
            "Female 01 voice reference is missing"
        )

    generate_jobs(jobs)

if __name__ == "__main__":
    main()
