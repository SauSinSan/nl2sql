from langchain.embeddings import SentenceTransformerEmbeddings
from ..config import settings

def get_embeddings():
    return SentenceTransformerEmbeddings(model_name=settings.embed_model)
