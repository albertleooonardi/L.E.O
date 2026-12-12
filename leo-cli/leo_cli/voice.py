"""Voice input: record from the microphone, then turn the speech into text with NVIDIA NeMo (a Parakeet ASR
model, run locally). An OpenAI-compatible `/audio/transcriptions` server (including a NeMo one) is used instead when
LEO_VOICE_URL is set. The recorder and NeMo are optional extras: `pip install "leo-cli[voice]"`."""
import asyncio
import io
import os
import tempfile
import wave

import httpx

RATE = 16000
MAX_SECONDS = 120
DEFAULT_NEMO_MODEL = "nvidia/parakeet-tdt-0.6b-v2"
_models = {}


class VoiceError(Exception):
    pass


def settings(env=None):
    """Where speech is transcribed: ("nemo", model_name) by default, or ("http", url, key, model) when LEO_VOICE_URL is set."""
    env = os.environ if env is None else env
    url = (env.get("LEO_VOICE_URL") or "").rstrip("/")
    if url:
        return "http", url, env.get("LEO_VOICE_API_KEY"), env.get("LEO_VOICE_MODEL") or "parakeet-tdt-0.6b-v2"
    try:
        import nemo.collections.asr  # noqa: F401  Only checked here, so /voice fails before recording.
    except ImportError as exc:
        raise VoiceError('NVIDIA NeMo is not installed: pip install "leo-cli[voice]" (or set LEO_VOICE_URL to a '
                         "transcription server).") from exc
    return "nemo", env.get("LEO_VOICE_MODEL") or DEFAULT_NEMO_MODEL


def wav_bytes(pcm, rate=RATE):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return buffer.getvalue()


class Recorder:
    """Collects 16-bit mono microphone audio until stop()."""

    def __init__(self):
        try:
            import sounddevice
        except (ImportError, OSError) as exc:  # OSError: PortAudio itself is missing.
            raise VoiceError('Recording needs the microphone library: pip install "leo-cli[voice]"') from exc
        self.chunks, self.limit = [], RATE * 2 * MAX_SECONDS
        self.size = 0
        try:
            self.stream = sounddevice.RawInputStream(samplerate=RATE, channels=1, dtype="int16", callback=self.collect)
            self.stream.start()
        except Exception as exc:  # No input device, or the terminal app has no microphone permission.
            raise VoiceError(f"Cannot open the microphone: {exc}. Check the input device and that your terminal may use the microphone.") from exc

    def collect(self, data, frames, time, status):
        if self.size < self.limit:
            self.chunks.append(bytes(data))
            self.size += len(data)

    def stop(self):
        self.stream.stop()
        self.stream.close()
        return b"".join(self.chunks)


def nemo_text(model_name, pcm):
    """Blocking: transcribe with a NeMo ASR model (loaded once per process)."""
    import nemo.collections.asr as nemo_asr

    if model_name not in _models:
        _models[model_name] = nemo_asr.models.ASRModel.from_pretrained(model_name=model_name)
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "voice.wav")
        with open(path, "wb") as out:
            out.write(wav_bytes(pcm))
        results = _models[model_name].transcribe([path])
    if isinstance(results, tuple):  # Older NeMo returns (best, all_hypotheses).
        results = results[0]
    first = results[0] if results else ""
    return (getattr(first, "text", first) or "").strip()


async def transcribe(pcm, env=None, client=None):
    config = settings(env)
    if len(pcm) < RATE // 4 * 2:
        raise VoiceError("That recording was too short to hear anything.")
    if config[0] == "nemo":
        try:
            text = await asyncio.to_thread(nemo_text, config[1], pcm)
        except VoiceError:
            raise
        except Exception as exc:  # Model download or inference failure.
            raise VoiceError(f"NeMo could not transcribe that: {exc}") from exc
        if not text:
            raise VoiceError("No speech was recognised.")
        return text
    _, url, key, model = config
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    files = {"file": ("voice.wav", wav_bytes(pcm), "audio/wav")}
    own = client is None
    client = client or httpx.AsyncClient(timeout=60)
    try:
        response = await client.post(f"{url}/audio/transcriptions", headers=headers, data={"model": model}, files=files)
    except httpx.HTTPError as exc:
        raise VoiceError(f"Could not reach the transcription server: {exc}") from exc
    finally:
        if own:
            await client.aclose()
    if response.status_code != 200:
        raise VoiceError(f"Transcription failed ({response.status_code}): {response.text[:200]}")
    text = (response.json().get("text") or "").strip()
    if not text:
        raise VoiceError("No speech was recognised.")
    return text
