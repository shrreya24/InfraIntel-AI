"""Run the pinned all-MiniLM-L6-v2 export without importing PyTorch."""

from functools import lru_cache

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .deploy_assets import ONNX_PATH, TOKENIZER_PATH
from .settings import EMBEDDING_SIZE


MAX_SEQUENCE_LENGTH = 256
BATCH_SIZE = 4


@lru_cache
def components():
    tokenizer = Tokenizer.from_file(str(TOKENIZER_PATH))
    tokenizer.enable_truncation(max_length=MAX_SEQUENCE_LENGTH)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(ONNX_PATH), sess_options=options, providers=["CPUExecutionProvider"])
    return tokenizer, session


def encode(texts):
    tokenizer, session = components()
    result = []
    names = {item.name for item in session.get_inputs()}
    for index in range(0, len(texts), BATCH_SIZE):
        batch = tokenizer.encode_batch(texts[index:index + BATCH_SIZE])
        inputs = {
            "input_ids": np.asarray([item.ids for item in batch], dtype=np.int64),
            "attention_mask": np.asarray([item.attention_mask for item in batch], dtype=np.int64),
            "token_type_ids": np.asarray([item.type_ids for item in batch], dtype=np.int64),
        }
        tokens, *_ = session.run(None, {name: inputs[name] for name in names})
        mask = inputs["attention_mask"][..., None]
        pooled = (tokens * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1)
        normalized = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)
        if normalized.shape[1] != EMBEDDING_SIZE:
            raise RuntimeError("The embedding dimensions do not match pgvector.")
        result.extend(normalized.tolist())
    return result
