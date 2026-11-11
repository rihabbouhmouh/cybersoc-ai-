"""Version-specific FastEmbed adapter loading only verified local artifacts."""
from rag.model_lock import load_lock, verify_environment, verify_files, lock_digest, CACHE_DIR


def create_model():
    lock = load_lock()
    verify_environment(lock)
    path = verify_files(lock)
    # Optional dependency: No-RAG and graph-only paths do not import FastEmbed.
    from fastembed import TextEmbedding
    from fastembed.text.onnx_embedding import OnnxTextEmbedding

    class PinnedOnnx(OnnxTextEmbedding):
        @classmethod
        def download_model(cls, model, cache_dir, **kwargs):
            if model["model"] != lock.model_name or model["dim"] != lock.dimensions or model["model_file"] != "model_optimized.onnx":
                raise ValueError("FastEmbed model registry does not match the pinned adapter")
            return path

        @classmethod
        def _get_worker_class(cls):
            raise ValueError("Parallel embedding workers are disabled for this pinned adapter")

    class PinnedTextEmbedding(TextEmbedding):
        # Local subclass only: do not mutate FastEmbed's global registry.
        EMBEDDINGS_REGISTRY = [PinnedOnnx]

    model = PinnedTextEmbedding(model_name=lock.model_name, cache_dir=str(CACHE_DIR), threads=2,
                                providers=["CPUExecutionProvider"], local_files_only=True)
    return model, lock_digest(lock)
