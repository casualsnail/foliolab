#!/usr/bin/env bash
# Run inference locally on a standard ephemeral GitHub runner. No API keys or paid service.
set -euo pipefail
work="$RUNNER_TEMP/foliolab-llm"
mkdir -p "$work"
cd "$work"
get() {
  local url="$1" sha="$2" dst="$3"
  curl -fsSL --proto '=https' --proto-redir '=https' --max-time 360 --retry 3 --retry-all-errors "$url" -o "$dst"
  printf '%s  %s\n' "$sha" "$dst" | sha256sum -c -
}
get "https://github.com/ggml-org/llama.cpp/releases/download/b13304/llama-b13304-bin-ubuntu-x64.tar.gz" \
    d7de277f65d7238fd8751d9e784e20a87e6db1b2c89204f0d042378ad310c805 llama.tar.gz
tar -xzf llama.tar.gz --no-same-owner
server=$(find "$work" -type f -name llama-server -print -quit)
test -x "$server"
export LD_LIBRARY_PATH="$(dirname "$server")"
"$server" --version
get "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/a06e946bb6b655725eafa393f4a9745d460374c9/Qwen3-4B-Instruct-2507-Q4_K_M.gguf" \
    3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597 model.gguf
"$server" --model "$work/model.gguf" --host 127.0.0.1 --port 18089 --parallel 2 -c 12288 \
    --threads 4 --threads-batch 4 --no-webui > "$work/inference.log" 2>&1 &
pid=$!
for i in $(seq 1 90); do
  if curl -fs http://127.0.0.1:18089/health >/dev/null; then
    echo "Editorial model ready."
    exit 0
  fi
  kill -0 "$pid" 2>/dev/null || break
  sleep 1
done
tail -20 "$work/inference.log"
exit 1
