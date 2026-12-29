"""Writes the smallest AI llama.cpp opens: random weights, 370 "words", half a MB. It answers nonsense, but the real program loads it, so the
tests of brain.py go through everything a real one goes through. Standard library only.     python3 -m tests.tiny_ai FILE"""
import random
import struct
import sys
from pathlib import Path

WORDS = ["▁the", "▁sea", "▁is", "▁blue", "▁and", "▁wide", "▁today", "▁we", "▁go", "▁home", "▁it", "▁rains", "▁soft", "ly", ".", ",", "▁a", "▁red", "▁boat", "▁sails"]
CHAT = "{% for m in messages %}{{ m['role'] }}: {{ m['content'] }}\n{% endfor %}assistant:"


def write(f, seed=7, dim=64, layers=2, heads=4, ctx=8192):
    R = random.Random(seed)
    tokens = ["<unk>", "<s>", "</s>"] + [f"<0x{i:02X}>" for i in range(256)] + WORDS + [chr(i) for i in range(33, 127) if chr(i) not in WORDS]
    kinds = [2, 3, 3] + [6] * 256 + [1] * (len(tokens) - 259)
    s = lambda t: struct.pack("<Q", len(t.encode())) + t.encode()                                # noqa: E731
    U32, F32, STR, ARR, I32 = 4, 6, 8, 9, 5
    meta = [("general.architecture", STR, "llama"), ("general.name", STR, "tiny"), ("llama.context_length", U32, ctx), ("llama.embedding_length", U32, dim), ("llama.block_count", U32, layers),
            ("llama.feed_forward_length", U32, dim * 2), ("llama.attention.head_count", U32, heads), ("llama.attention.head_count_kv", U32, heads), ("llama.rope.dimension_count", U32, dim // heads),
            ("llama.attention.layer_norm_rms_epsilon", F32, 1e-5), ("tokenizer.ggml.model", STR, "llama"), ("tokenizer.ggml.tokens", ARR, (STR, tokens)),
            ("tokenizer.ggml.scores", ARR, (F32, [-float(i) for i in range(len(tokens))])), ("tokenizer.ggml.token_type", ARR, (I32, kinds)), ("tokenizer.ggml.bos_token_id", U32, 1),
            ("tokenizer.ggml.eos_token_id", U32, 2), ("tokenizer.ggml.unknown_token_id", U32, 0), ("tokenizer.chat_template", STR, CHAT)]
    n = len(tokens)
    T = [("token_embd.weight", (dim, n)), ("output_norm.weight", (dim,)), ("output.weight", (dim, n))]
    for b in range(layers):
        T += [(f"blk.{b}.{k}.weight", d) for k, d in (("attn_norm", (dim,)), ("attn_q", (dim, dim)), ("attn_k", (dim, dim)), ("attn_v", (dim, dim)), ("attn_output", (dim, dim)),
                                                     ("ffn_norm", (dim,)), ("ffn_gate", (dim, dim * 2)), ("ffn_down", (dim * 2, dim)), ("ffn_up", (dim, dim * 2)))]

    def value(t, v):
        if t == ARR:
            return struct.pack("<IQ", v[0], len(v[1])) + b"".join(value(v[0], x) for x in v[1])
        return s(v) if t == STR else struct.pack({U32: "<I", F32: "<f", I32: "<i"}[t], v)
    head = b"GGUF" + struct.pack("<IQQ", 3, len(T), len(meta)) + b"".join(s(k) + struct.pack("<I", t) + value(t, v) for k, t, v in meta)
    body = b""
    for name, d in T:
        size = 1
        for x in d:
            size *= x
        head += s(name) + struct.pack("<I", len(d)) + b"".join(struct.pack("<Q", x) for x in d) + struct.pack("<IQ", 0, len(body))
        w = [1.0] * size if "norm" in name else [R.gauss(0, .3) for _ in range(size)]
        if name == "output.weight":                              # it only ever wants to say whole words
            w = [x * 3 if 259 <= i // dim < 259 + len(WORDS) else x * .01 for i, x in enumerate(w)]
        b = struct.pack(f"<{size}f", *w)
        body += b + b"\0" * (-len(b) % 32)
    Path(f).write_bytes(head + b"\0" * (-len(head) % 32) + body)
    return Path(f)


if __name__ == "__main__":
    print(write(sys.argv[1]))
