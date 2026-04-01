import json
import os

import fitz
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from config import FAISS_INDEX_DIR
from utils import chunk_text, normalize_plain

try:
    from rouge_score import rouge_scorer
    ROUGE_AVAILABLE = True
except ImportError:
    ROUGE_AVAILABLE = False

try:
    from ragas import evaluate as ragas_evaluate
    from ragas.metrics import faithfulness, answer_relevancy
    from datasets import Dataset as HFDataset
    RAGAS_AVAILABLE = True
except ImportError:
    RAGAS_AVAILABLE = False

try:
    from langchain_community.vectorstores import FAISS as LCFAISS
except (ModuleNotFoundError, ImportError):
    try:
        from langchain.vectorstores import FAISS as LCFAISS
    except ImportError:
        from langchain_community.vectorstores.faiss import FAISS as LCFAISS


os.makedirs(FAISS_INDEX_DIR, exist_ok=True)


def parse_pdf_bytes(pdf_bytes: bytes) -> list:
    pages = []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        for page_num, page in enumerate(doc, start=1):
            raw_text = page.get_text("text")
            text = normalize_plain(raw_text)
            pages.append((page_num, text))
    finally:
        doc.close()
    return pages


def calculate_rouge_scores(reference_text: str, generated_answer: str) -> dict:
    if not ROUGE_AVAILABLE:
        return {"error": "ROUGE library not available"}
    try:
        scorer = rouge_scorer.RougeScorer(["rougeL"], use_stemmer=True)
        scores = scorer.score(reference_text, generated_answer)
        return {"ROUGE-L-Precision": round(scores["rougeL"].precision, 4)}
    except Exception as e:
        return {"error": str(e)}


def evaluate_with_ragas(question: str, answer: str, contexts: list) -> dict:
    if not RAGAS_AVAILABLE:
        return {}
    try:
        dataset = HFDataset.from_dict(
            {"question": [question], "answer": [answer], "contexts": [contexts]}
        )
        result = ragas_evaluate(dataset, metrics=[faithfulness, answer_relevancy])
        scores = result.to_pandas().iloc[0]
        return {
            "faithfulness": round(float(scores.get("faithfulness", 0)), 4),
            "answer_relevancy": round(float(scores.get("answer_relevancy", 0)), 4),
        }
    except Exception as e:
        return {"error": str(e)}


def classify_query_by_rules(query: str, has_contract: bool = False) -> dict | None:
    query_lower = query.lower()
    rule_sets = [
        ("rent_reminder", ["remind", "reminder", "rent due", "payment alert", "到期", "提醒", "租金"]),
        ("maintenance", ["maintenance", "repair", "broken", "leaking", "漏水", "坏了", "维修"]),
        ("property_search", ["find", "search", "listing", "property", "room", "附近", "找房", "房源"]),
        ("contract_qa", ["contract", "clause", "deposit", "lease", "term", "押金", "租期", "条款"]),
    ]
    for intent, keywords in rule_sets:
        if any(keyword in query_lower for keyword in keywords):
            if intent == "contract_qa" and not has_contract:
                continue
            return {"type": intent, "confidence": 0.9, "reasoning": f"Matched rule-based keywords for {intent}"}
    return None


def classify_query(client, model_chat: str, query: str, has_contract: bool = False) -> dict:
    rule_result = classify_query_by_rules(query, has_contract)
    if rule_result:
        return rule_result

    prompt = f"""
You are an intent classifier for a tenancy assistant chatbot. Classify the user query into exactly ONE category.

CATEGORIES AND DECISION RULES:
1. contract_qa
2. property_search
3. maintenance
4. rent_reminder
5. general

User Query: "{query}"

Return JSON ONLY: {{"type": "contract_qa|property_search|maintenance|rent_reminder|general", "confidence": 0.0-1.0, "reasoning": "brief explanation"}}
"""
    try:
        response = client.chat.completions.create(
            model=model_chat,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            response_format={"type": "json_object"},
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        return {"type": "general", "confidence": 0.5, "reasoning": f"LLM classification fallback error: {str(e)}"}


def faiss_index_path(username: str, pdf_hash: str) -> str:
    return os.path.join(FAISS_INDEX_DIR, f"{username}_{pdf_hash}")


def build_qa_chain(vectorstore, model_chat: str, temperature: float, top_k: int):
    llm = ChatOpenAI(model=model_chat, temperature=temperature)
    prompt_template = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                """You are a helpful assistant. Answer based on the context provided.
If the information is not in the context, say so clearly.

Context:
{context}""",
            ),
            ("human", "{question}"),
        ]
    )
    return {
        "vectorstore": vectorstore,
        "llm": llm,
        "prompt": prompt_template,
        "top_k": top_k,
    }


def build_rag_system(pages: list, model_embed: str, model_chat: str, temperature: float, top_k: int, save_path: str | None = None):
    documents = []
    all_chunks = []

    for page_num, page_text in pages:
        if not page_text.strip():
            continue
        chunks = chunk_text(page_text, max_chunk_size=800, overlap=100)
        for chunk in chunks:
            if len(chunk.strip()) > 50:
                documents.append(Document(page_content=chunk, metadata={"page": page_num}))
                all_chunks.append(chunk)

    embeddings = OpenAIEmbeddings(model=model_embed)
    vectorstore = LCFAISS.from_documents(documents, embeddings)
    if save_path:
        vectorstore.save_local(save_path)

    qa_chain = build_qa_chain(vectorstore, model_chat=model_chat, temperature=temperature, top_k=top_k)
    return vectorstore, qa_chain, all_chunks


def load_cached_vectorstore(save_path: str, model_embed: str):
    embeddings = OpenAIEmbeddings(model=model_embed)
    return LCFAISS.load_local(save_path, embeddings, allow_dangerous_deserialization=True)


def reconstruct_doc_chunks(vectorstore) -> list:
    return [doc.page_content for doc in vectorstore.docstore._dict.values()]


def answer_contract_question(qa_chain, question: str, include_debug_metrics: bool = False):
    vectorstore = qa_chain["vectorstore"]
    llm = qa_chain["llm"]
    prompt = qa_chain["prompt"]
    docs = vectorstore.similarity_search(question, k=qa_chain["top_k"])
    context_str = "\n\n".join([d.page_content for d in docs])
    response = llm.invoke(prompt.format_messages(context=context_str, question=question))
    answer = response.content

    rouge_scores = calculate_rouge_scores(context_str, answer) if include_debug_metrics else {}
    ragas_scores = evaluate_with_ragas(question, answer, [d.page_content for d in docs]) if include_debug_metrics else {}

    citations = []
    for doc in docs:
        preview = doc.page_content[:150] + "..." if len(doc.page_content) > 150 else doc.page_content
        citations.append(
            {
                "page": doc.metadata.get("page", "Unknown"),
                "preview": preview,
                "full_text": doc.page_content,
            }
        )

    return {
        "answer": answer,
        "citations": citations,
        "rouge_scores": rouge_scores,
        "ragas_scores": ragas_scores,
        "source_docs": docs,
    }
