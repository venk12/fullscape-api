"""A small RAG pipeline: load -> chunk -> embed -> store -> retrieve -> answer."""
from .pipeline import RAGPipeline

__all__ = ["RAGPipeline"]
