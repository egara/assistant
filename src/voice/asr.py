"""Automatic Speech Recognition (ASR) client with streaming SSE and Whisper fallback."""

import json
import logging
import math
import os
import re
import struct
import subprocess
import urllib.error
import urllib.request
import uuid
import wave
from typing import Any, Callable, Dict, Optional, Tuple


DEFAULT_LOGGER = logging.getLogger("Assistant")


def validate_wav_audio(
    wav_file: str,
    min_duration: float = 0.4,
    min_rms: float = 120.0,
    logger: Optional[logging.Logger] = None,
) -> Tuple[bool, float, float]:
    """Validate that a WAV recording exists, is long enough, and is not pure silence."""
    log = logger or DEFAULT_LOGGER
    if not os.path.exists(wav_file):
        return False, 0.0, 0.0

    try:
        with wave.open(wav_file, "rb") as wf:
            n_frames = wf.getnframes()
            rate = wf.getframerate()
            duration = n_frames / float(rate) if rate > 0 else 0.0
            raw_data = wf.readframes(n_frames)

        if duration < min_duration or len(raw_data) < 4:
            log.info(f"[ASR] Audio too short ({duration:.2f}s), skipping ASR.")
            return False, duration, 0.0

        shorts = struct.unpack("<" + "h" * (len(raw_data) // 2), raw_data)
        rms = math.sqrt(sum(s * s for s in shorts) / len(shorts))
        log.info(f"[ASR] Recorded audio: {duration:.2f}s, RMS volume: {rms:.1f}")

        if rms < min_rms:
            log.info(f"[ASR] Audio energy too low ({rms:.1f} < {min_rms}), ignoring silence.")
            return False, duration, rms

        return True, duration, rms
    except (wave.Error, EOFError, OSError, struct.error, ZeroDivisionError) as e:
        log.warning(f"[ASR] Error checking audio energy: {e}")
        return True, 0.0, 0.0


def _build_multipart_body(
    fields: Dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    boundary: str,
) -> bytes:
    """Build a multipart/form-data HTTP request body."""
    parts = []
    for key, value in fields.items():
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                f"{value}\r\n"
            ).encode("utf-8")
        )

    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: audio/wav\r\n\r\n"
        ).encode("utf-8")
    )
    parts.append(file_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts)


def _consume_sse_stream(
    resp: Any,
    on_partial: Optional[Callable[[str], None]] = None,
) -> str:
    """Consume an SSE stream (e.g. FastFlowLM R2T2 transcript.text.delta) in a loop."""
    accumulated = ""
    final_done_text = ""
    event_type = ""

    for raw_line in resp:
        line = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
        if not line:
            event_type = ""
            continue
        if line.startswith(":"):
            continue
        if line.startswith("event:"):
            event_type = line[6:].strip()
            continue
        if not line.startswith("data:"):
            continue

        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            break

        try:
            payload = json.loads(data_str)
        except json.JSONDecodeError:
            continue

        if not isinstance(payload, dict):
            continue

        payload_type = payload.get("type") or event_type
        if payload_type == "transcript.text.delta" or "delta" in payload:
            delta = payload.get("delta", "")
            if delta:
                accumulated += delta
                if on_partial:
                    on_partial(accumulated)
        elif payload_type == "transcript.text.done":
            done_text = payload.get("text", "")
            if done_text:
                final_done_text = done_text
        elif "text" in payload and not accumulated:
            final_done_text = payload.get("text", "")

    return (accumulated or final_done_text).strip()


def _transcribe_remote(
    wav_file: str,
    asr_conf: Dict[str, Any],
    on_partial: Optional[Callable[[str], None]] = None,
    logger: Optional[logging.Logger] = None,
) -> str:
    """Send audio to an OpenAI-compatible or FastFlowLM streaming ASR endpoint."""
    log = logger or DEFAULT_LOGGER
    asr_endpoint = asr_conf.get("endpoint")
    if not asr_endpoint or not os.path.exists(wav_file):
        return ""

    boundary = uuid.uuid4().hex
    model_name = str(asr_conf.get("model", "whisper"))
    timeout_val = float(asr_conf.get("timeout", 10.0))
    stream = bool(asr_conf.get("stream", False))

    fields: Dict[str, str] = {"model": model_name}
    if asr_conf.get("language"):
        fields["language"] = str(asr_conf["language"])
    if asr_conf.get("prompt"):
        fields["prompt"] = str(asr_conf["prompt"])
    if stream:
        fields["stream"] = "true"
    if asr_conf.get("chunk_size_ms") is not None:
        fields["chunk_size_ms"] = str(int(asr_conf["chunk_size_ms"]))
    if asr_conf.get("unfixed_token_num") is not None:
        fields["unfixed_token_num"] = str(int(asr_conf["unfixed_token_num"]))
    if asr_conf.get("response_format") and not stream:
        fields["response_format"] = str(asr_conf["response_format"])

    with open(wav_file, "rb") as f:
        wav_bytes = f.read()

    body = _build_multipart_body(fields, "file", "audio.wav", wav_bytes, boundary)
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if stream:
        headers["Accept"] = "text/event-stream"
    api_key = asr_conf.get("api_key")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(asr_endpoint, data=body, headers=headers)
    log.info(
        f"[ASR] Sending audio ({len(wav_bytes)} bytes, model={model_name}, stream={stream}) "
        f"to ASR endpoint: {asr_endpoint}"
    )

    with urllib.request.urlopen(req, timeout=timeout_val) as resp:
        content_type = resp.headers.get("Content-Type", "").lower()
        if stream or "text/event-stream" in content_type:
            transcript = _consume_sse_stream(resp, on_partial=on_partial)
            log.info(f"[ASR] Streaming transcription successful: '{transcript}'")
            return transcript

        raw_body = resp.read().decode("utf-8", errors="replace").strip()
        if asr_conf.get("response_format") == "text":
            log.info(f"[ASR] Remote text transcription successful: '{raw_body}'")
            return raw_body

        resp_json = json.loads(raw_body)
        transcript = resp_json.get("text", "").strip()
        log.info(f"[ASR] Remote transcription successful: '{transcript}'")
        return transcript


def _transcribe_local_whisper(
    wav_file: str,
    voice_conf: Dict[str, Any],
    logger: Optional[logging.Logger] = None,
) -> str:
    """Fallback to local whisper-cli transcription."""
    log = logger or DEFAULT_LOGGER
    if not os.path.exists(wav_file):
        return ""

    whisper_model = os.path.expanduser(
        voice_conf.get("whisper_model")
        or "~/.local/share/assistant/models/ggml-small.bin"
    )
    if not os.path.exists(whisper_model):
        log.warning(f"[ASR] Local whisper model not found: {whisper_model}")
        return ""

    log.info(f"[ASR] Running local whisper-cli with model: {whisper_model}")
    res = subprocess.run(
        [
            "whisper-cli",
            "-m",
            whisper_model,
            "-f",
            wav_file,
            "-nt",
            "-l",
            "auto",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return re.sub(r"\[.*?\]", "", res.stdout).strip()


def transcribe_audio_file(
    wav_file: str,
    voice_conf: Dict[str, Any],
    on_partial: Optional[Callable[[str], None]] = None,
    logger: Optional[logging.Logger] = None,
) -> str:
    """Transcribe a WAV file using configured remote ASR (streaming or batch) with whisper-cli fallback."""
    log = logger or DEFAULT_LOGGER
    asr_conf = voice_conf.get("asr", {})
    asr_enabled = asr_conf.get("enabled", True) if isinstance(asr_conf, dict) else False
    asr_endpoint = asr_conf.get("endpoint") if isinstance(asr_conf, dict) else None

    transcript = ""
    if asr_enabled and asr_endpoint and os.path.exists(wav_file):
        try:
            transcript = _transcribe_remote(
                wav_file,
                asr_conf,
                on_partial=on_partial,
                logger=log,
            )
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValueError,
        ) as e:
            log.warning(
                f"[ASR] Remote transcription failed, falling back to local whisper-cli: {e}"
            )
            transcript = ""

    if not transcript and os.path.exists(wav_file):
        try:
            transcript = _transcribe_local_whisper(wav_file, voice_conf, logger=log)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning(f"[ASR] Local whisper-cli failed: {e}")
            transcript = ""

    return re.sub(r"\[.*?\]", "", transcript).strip()
