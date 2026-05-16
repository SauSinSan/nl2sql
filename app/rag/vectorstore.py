from langchain.vectorstores import FAISS

def build_vectorstore(chunks: list[str], embeddings):
    return FAISS.from_texts(chunks, embeddings)

def retrieve_context(vs, question: str, addl_parts: list[str] | None = None, k: int = 5) -> str:
    docs = vs.similarity_search(question, k=k)
    context_parts = [d.page_content for d in docs]
    if addl_parts:
        context_parts.extend(addl_parts)
    return "\n\n".join(context_parts)
