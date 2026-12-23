#!/usr/bin/env bash
# Make the vectors for every demo document and question on Colab, then save them for the bot.
# Run it again after changing a document, a question or a suggested question.
set -euo pipefail
cd "$(dirname "$0")/../api"
mkdir -p ../demo/saved-vectors data
uv run python ../demo/vectors.py export
session="citedbot-$(date +%H%M%S)"
trap 'colab stop -s "$session" || echo "COULD NOT STOP $session: run colab stop -s $session"' EXIT
colab new -s "$session" --gpu T4
colab upload -s "$session" ../demo/saved-vectors/texts.json /content/texts.json
colab exec -s "$session" -f ../demo/colab_embed.py --timeout 900
colab download -s "$session" /content/vectors.npz ../demo/saved-vectors/vectors.npz
uv run python ../demo/vectors.py import
