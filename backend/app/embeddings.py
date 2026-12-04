from functools import lru_cache
from threading import Lock

from .settings import EMBEDDING_MODEL, EMBEDDING_SIZE, ROOT, setting


model_lock = Lock()
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
MODEL_FILES = (
    "1_Pooling/config.json", "config.json", "config_sentence_transformers.json", "model.safetensors",
    "modules.json", "sentence_bert_config.json", "special_tokens_map.json", "tokenizer.json",
    "tokenizer_config.json", "vocab.txt",
)
MODEL_DIRECTORY = ROOT / ".tools" / "models" / "all-MiniLM-L6-v2" / MODEL_REVISION


@lru_cache
def get_model():
    from sentence_transformers import SentenceTransformer

    if not all((MODEL_DIRECTORY / file).is_file() for file in MODEL_FILES):
        from huggingface_hub import snapshot_download

        snapshot_download(EMBEDDING_MODEL, revision=MODEL_REVISION, allow_patterns=list(MODEL_FILES),
                          local_dir=MODEL_DIRECTORY, token=False)
    model = SentenceTransformer(str(MODEL_DIRECTORY), device="cpu", trust_remote_code=False, local_files_only=True)
    if model.get_embedding_dimension() != EMBEDDING_SIZE:
        raise RuntimeError("The embedding dimensions do not match the database schema.")
    model.max_seq_length = 256
    return model


def embed(texts):
    with model_lock:
        if setting("EMBEDDING_BACKEND") == "onnx":
            from .onnx_embed import encode

            return encode(texts)
        return get_model().encode(
            texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        ).tolist()

