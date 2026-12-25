import json

import httpx

from .config import OLLAMA_URL


class LLMError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


DOWN = LLMError("ollama_down", "Ollama is not running. Start it, then try again.")


class Ollama:
    def __init__(self, url=OLLAMA_URL):
        self.url = url

    def _client(self, timeout=120):
        # trust_env=False: a system proxy must never see chat text
        return httpx.AsyncClient(base_url=self.url, timeout=timeout, trust_env=False)

    async def stream_chat(self, model, messages):
        """Yields (token, stats); stats is None until the last chunk."""
        body = {"model": model, "messages": messages, "stream": True, "think": False, "keep_alive": "30m",
                "options": {"num_ctx": 8192, "temperature": 1.0, "top_p": 0.95, "top_k": 64}}
        try:
            async with self._client() as client, client.stream("POST", "/api/chat", json=body) as response:
                if response.status_code == 404:
                    raise LLMError("model_missing", f"The model {model} is not downloaded. Run: ollama pull {model}")
                if response.status_code != 200:
                    await response.aread()
                    raise LLMError("ollama_down", f"Ollama returned an error: {response.text[:200]}")
                async for line in response.aiter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise LLMError("ollama_down", chunk["error"][:200])
                    stats = None
                    if chunk.get("done") and chunk.get("eval_duration"):
                        stats = {"tokens_per_s": round(chunk["eval_count"] / chunk["eval_duration"] * 1e9, 1)}
                    yield chunk.get("message", {}).get("content", ""), stats
        except httpx.HTTPError:
            raise DOWN from None

    async def structured(self, model, messages, schema) -> dict:
        body = {"model": model, "messages": messages, "stream": False, "think": False, "format": schema,
                "keep_alive": "30m", "options": {"num_ctx": 8192, "temperature": 0}}
        try:
            async with self._client() as client:
                response = await client.post("/api/chat", json=body)
                response.raise_for_status()
                return json.loads(response.json()["message"]["content"])
        except httpx.HTTPError:
            raise DOWN from None
        except (ValueError, KeyError, TypeError):
            raise LLMError("bad_reply", "The model's answer could not be read.") from None

    async def models(self) -> list[dict]:
        try:
            async with self._client(5) as client:
                data = (await client.get("/api/tags")).json()
            # cloud models would send chat text off this computer, so they are never listed
            return [{"name": m["name"], "size_bytes": m["size"]} for m in data["models"]
                    if not m.get("remote_host") and not m["name"].endswith((":cloud", "-cloud"))]
        except (httpx.HTTPError, ValueError, KeyError):
            raise DOWN from None

    async def health(self, model) -> dict:
        out = {"ok": False, "version": None, "model": model, "model_installed": False,
               "loaded": False, "gpu_percent": None, "vram_bytes": None}
        try:
            async with self._client(5) as client:
                out["version"] = (await client.get("/api/version")).json()["version"]
                names = [m["name"] for m in (await client.get("/api/tags")).json()["models"]]
                running = (await client.get("/api/ps")).json()["models"]
        except (httpx.HTTPError, ValueError, KeyError):
            return out
        out.update(ok=True, model_installed=model in names)
        for m in running:
            if m["name"] == model:
                out.update(loaded=True, vram_bytes=m.get("size_vram"),
                           gpu_percent=round(100 * m.get("size_vram", 0) / m["size"]) if m.get("size") else None)
        return out
